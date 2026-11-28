"""Kategorisasi berita berbasis aturan (heuristik transparan) dan skor relevansi."""
from __future__ import annotations

import datetime as dt
import re

from ierp import config

# Aturan kata kunci: bobot menandakan seberapa khas istilah tersebut bagi kategori.
RULES: dict[str, list[tuple[str, int]]] = {
    "Monetary Policy": [
        ("federal reserve", 5), ("central bank", 5), ("monetary policy", 5),
        ("policy rate", 5), ("interest rate", 4), ("rate cut", 4), ("rate hike", 4),
        ("ecb", 4), ("bank of england", 3), ("bank japan", 3), ("boj", 2),
        ("quantitative easing", 4), ("tightening", 3), ("easing", 2), ("fomc", 5),
        ("bank indonesia", 3), ("bi rate", 4), ("suku bunga", 4), ("moneter", 4),
    ],
    "Inflation": [
        ("inflation", 5), ("cpi", 5), ("consumer price", 5), ("core inflation", 5),
        ("deflation", 4), ("price growth", 3), ("producer price", 4), ("ppi", 3),
        ("inflasi", 5), ("harga konsumen", 4), ("disinflation", 3),
    ],
    "Labor Market": [
        ("unemployment", 5), ("payroll", 5), ("jobs report", 5), ("labor market", 5),
        ("wage", 3), ("employment", 4), ("jobless", 4), ("hiring", 3),
        ("tenaga kerja", 5), ("pengangguran", 5), ("upah", 3),
    ],
    "GDP and Growth": [
        ("gdp", 5), ("economic growth", 5), ("recession", 4), ("expansion", 3),
        ("output gap", 3), ("growth forecast", 4), ("pdb", 5), ("pertumbuhan ekonomi", 5),
        ("resesi", 4), ("purchasing managers", 3), ("pmi", 3),
    ],
    "Fiscal Policy": [
        ("fiscal", 5), ("budget deficit", 5), ("government spending", 4),
        ("treasury", 4), ("stimulus", 3), ("tax", 3), ("debt ceiling", 4),
        ("apbn", 5), ("defisit anggaran", 5), ("fiskal", 5), ("subsidi", 3),
    ],
    "Trade": [
        ("trade", 4), ("tariff", 5), ("export", 4), ("import", 4), ("trade war", 5),
        ("current account", 4), ("supply chain", 3), ("wto", 4), ("ekspor", 4),
        ("impor", 4), ("neraca dagang", 5),
    ],
    "Foreign Exchange": [
        ("exchange rate", 5), ("currency", 4), ("dollar", 4), ("rupiah", 5),
        ("devaluation", 4), ("forex", 4), ("fx reserves", 4), ("nilai tukar", 5),
        ("kurs", 4), ("cadangan devisa", 4),
    ],
    "Banking": [
        ("bank", 3), ("banking", 5), ("credit", 3), ("loan", 3), ("lender", 4),
        ("financial stability", 4), ("capital requirement", 4), ("deposit", 3),
        ("perbankan", 5), ("kredit", 3), ("likuiditas", 4),
    ],
    "Financial Markets": [
        ("stock market", 5), ("bond yield", 5), ("equities", 4), ("s&p", 4),
        ("market rally", 3), ("volatility", 3), ("investor", 3), ("yield", 3),
        ("ihsg", 4), ("pasar saham", 4), ("obligasi", 4), ("saham", 3),
    ],
    "Commodities": [
        ("oil price", 5), ("crude", 4), ("commodity", 5), ("gold", 3), ("copper", 3),
        ("coal", 3), ("palm oil", 4), ("nickel", 3), ("opec", 4), ("gas price", 4),
        ("komoditas", 5), ("batu bara", 4), ("minyak sawit", 4),
    ],
    "Geopolitics and Economic Risk": [
        ("geopolitical", 5), ("sanction", 4), ("war", 3), ("conflict", 3),
        ("election", 2), ("political risk", 5), ("escalation", 3), ("embargo", 4),
        ("geopolitik", 5), ("konflik", 3), ("sanksi", 4), ("pemilu", 2),
    ],
    "Indonesia": [
        ("indonesia", 6), ("jakarta", 4), ("bank indonesia", 4), ("bps", 3),
        ("pemerintah indonesia", 5), ("rupiah", 3), ("jokowi", 4), ("prabowo", 4),
    ],
    "Southeast Asia": [
        ("asean", 6), ("southeast asia", 5), ("asia tenggara", 5), ("vietnam", 3),
        ("thailand", 3), ("malaysia", 3), ("philippines", 3), ("singapore", 3),
    ],
}

# Bobot kredibilitas sumber (transparan, bukan ukuran objektif kebenaran).
SOURCE_WEIGHTS = {
    "federal reserve": 12, "bls": 12, "bureau of labor statistics": 12,
    "bea": 12, "bureau of economic analysis": 12, "ecb": 12,
    "european central bank": 12, "eurostat": 11, "imf": 12, "world bank": 12,
    "oecd": 12, "bank indonesia": 12, "bps": 12, "statistics indonesia": 12,
    "reuters": 9, "bloomberg": 9, "financial times": 9, "nikkei": 8,
    "the economist": 9, "wsj": 8, "wall street journal": 8, "cnbc": 7,
    "yahoo finance": 6, "bis": 11, "adb": 10,
}

IMPACT_TERMS = [
    "rate cut", "rate hike", "policy rate", "inflation", "recession", "tariff",
    "sanction", "default", "bailout", "stimulus", "crisis", "slowdown",
    "suku bunga", "resesi", "inflasi", "krisis", "kebijakan",
]


def _text(*parts: str | None) -> str:
    return " ".join(p for p in parts if p).lower()


def classify(title: str, description: str | None = None) -> tuple[str, dict[str, int]]:
    """Kembalikan kategori terbaik dan skor mentah per kategori."""
    text = _text(title, description)
    scores: dict[str, int] = {}
    for category, rules in RULES.items():
        total = 0
        for keyword, weight in rules:
            if re.search(rf"\b{re.escape(keyword)}\b", text):
                total += weight
        scores[category] = total
    best = max(scores, key=lambda c: scores[c])
    if scores[best] == 0:
        return "Other", scores
    return best, scores


def source_weight(source: str | None) -> int:
    text = (source or "").lower()
    for key, weight in SOURCE_WEIGHTS.items():
        if key in text:
            return weight
    return 4


def recency_points(published_at: str | None, now: dt.datetime | None = None) -> int:
    if not published_at:
        return 2
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        published = dt.datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return 2
    if published.tzinfo is None:
        published = published.replace(tzinfo=dt.timezone.utc)
    hours = (now - published).total_seconds() / 3600
    if hours < 0:
        return 10
    if hours <= 6:
        return 15
    if hours <= 24:
        return 12
    if hours <= 72:
        return 7
    if hours <= 24 * 7:
        return 3
    return 0


def score(
    title: str,
    description: str | None,
    source: str | None,
    published_at: str | None,
    category: str,
    region: str | None = None,
    category_raw_score: int | None = None,
) -> tuple[int, str]:
    """Skor 0-100 dengan alasan yang dapat dibaca pengguna."""
    text = _text(title, description)
    if category_raw_score is None:
        _, scores = classify(title, description)
        category_raw_score = scores.get(category, 0)
    keyword_pts = min(category_raw_score * 2, 40)
    source_pts = source_weight(source)
    rec_pts = recency_points(published_at)
    impact_hits = [t for t in IMPACT_TERMS if t in text]
    impact_pts = min(len(impact_hits) * 3, 12)
    region_pts = 0
    region_text = (region or "").lower()
    if category in ("Indonesia", "Southeast Asia") or "indonesia" in region_text or "asean" in region_text:
        region_pts = 5
    raw = keyword_pts + source_pts + rec_pts + impact_pts + region_pts
    total = max(0, min(100, raw))
    reason = (
        f"kata kunci {keyword_pts}/40; kredibilitas sumber {source_pts}/12; "
        f"kebaruan {rec_pts}/15; istilah berdampak {impact_pts}/12; "
        f"relevansi regional {region_pts}/5"
    )
    if impact_hits:
        reason += f"; istilah: {', '.join(impact_hits[:4])}"
    return total, reason


def importance_label(value: int) -> str:
    if value >= 70:
        return "Sangat tinggi"
    if value >= 55:
        return "Tinggi"
    if value >= 40:
        return "Sedang"
    if value >= 25:
        return "Rendah"
    return "Sangat rendah"


def category_label(category: str | None) -> str:
    return config.CATEGORY_ID.get(category or "Other", category or "Lainnya")
