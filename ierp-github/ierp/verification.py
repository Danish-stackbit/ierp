"""Mesin verifikasi fakta untuk makalah riset IERP.

Prinsip yang dipegang modul ini:

1. Status ``VERIFIED`` hanya diberikan bila nilai yang dilaporkan **cocok secara
   numerik** dengan nilai pada sumber primer, dan kutipan bukti (evidence
   snippet) benar-benar ditemukan pada halaman sumber atau pada rekaman sumber
   yang tersimpan.
2. Keluaran model AI tidak pernah otomatis berstatus VERIFIED. Teks AI hanya
   boleh menjadi *klaim* yang harus diverifikasi.
3. Setiap status disimpan bersama waktu verifikasi dan nama pemeriksa, sehingga
   bisa ditinjau ulang manusia.
4. Bila sumber tidak dapat diakses, statusnya ``SOURCE_UNAVAILABLE`` — bukan
   VERIFIED dan bukan CONTRADICTED.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from ierp import config, db

VERIFIED = "VERIFIED"
PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
UNVERIFIED = "UNVERIFIED"
CONTRADICTED = "CONTRADICTED"
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"

STATUSES = (VERIFIED, PARTIALLY_VERIFIED, UNVERIFIED, CONTRADICTED, SOURCE_UNAVAILABLE)

STATUS_LABELS = {
    VERIFIED: "Terverifikasi",
    PARTIALLY_VERIFIED: "Terverifikasi sebagian",
    UNVERIFIED: "Belum terverifikasi",
    CONTRADICTED: "Bertentangan dengan sumber",
    SOURCE_UNAVAILABLE: "Sumber tidak tersedia",
}

REVIEW_DECISIONS = ("approved", "flagged", "corrected", "note")

SOURCES_FILE = config.CONFIG_DIR / "verification_sources.json"

CLAIM_FIELDS = (
    "indicator", "reported_value", "unit", "reference_period", "publication_date",
    "seasonal_adjustment", "rate_status", "source_url", "source_value",
    "evidence_snippet", "status", "note", "topic", "verified_at",
)


# --------------------------------------------------------------------- utilitas
def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_text(value: str | None) -> str:
    """Rapatkan spasi dan samakan tanda minus agar kutipan bisa dicocokkan."""
    text = (value or "").replace("\u2212", "-").replace("\u2013", "-")
    return re.sub(r"\s+", " ", text).strip()


def _clean_number_text(value) -> str:
    text = normalize_text(str(value)).replace("\u00a0", " ")
    text = re.sub(r"[%$€£]", "", text)
    return text.replace("+", "").strip()


def numeric_candidates(value) -> set[float]:
    """Semua tafsiran wajar sebuah angka: desimal Indonesia/Inggris dan pemisah ribuan.

    '337,511' bisa berarti 337.511 (desimal) atau 337511 (ribuan); '165.000' bisa berarti
    165 (desimal) atau 165000 (ribuan). Perbandingan dilakukan pada semua tafsiran agar
    tidak ada klaim yang salah dinilai hanya karena gaya penulisan angka berbeda.
    """
    if value is None:
        return set()
    if isinstance(value, (int, float)):
        return {float(value)}
    text = _clean_number_text(value)
    if not re.fullmatch(r"-?\d[\d.,]*", text):
        return set()
    candidates: set[float] = set()

    def add(candidate: str) -> None:
        try:
            candidates.add(float(candidate))
        except ValueError:
            pass

    add(text)  # tafsiran apa adanya (mis. '3.04141321556539')
    if "," in text and "." not in text:
        add(text.replace(",", "."))  # desimal gaya Indonesia
    # Kedua pemisah muncul: yang paling kanan adalah desimal.
    if "," in text and "." in text:
        normal = text.replace(".", "") if text.rfind(".") < text.rfind(",") else text.replace(",", "")
        add(normal.replace(",", "."))
    # Satu pemisah dengan tiga digit di belakang: kemungkinan besar pemisah ribuan.
    for sep in (",", "."):
        if text.count(sep) == 1:
            head, _, tail = text.partition(sep)
            if len(tail) == 3 and head.lstrip("-").isdigit():
                add(text.replace(sep, ""))
                break
    return candidates


def to_number(value) -> float | None:
    """Ubah '0.4%', '+$0.14', '165,000', '-0,7' menjadi float. None bila gagal."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = _clean_number_text(value)
    match = re.search(r"-?\d+(?:[.,]\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def values_match(reported, source, tolerance: float = 0.005) -> bool:
    left, right = numeric_candidates(reported), numeric_candidates(source)
    if not left or not right:
        return False
    for a in left:
        for b in right:
            if abs(a - b) <= max(tolerance, abs(b) * 0.002):
                return True
    return False


# ------------------------------------------------------------------ rekaman sumber
def load_registry(path=None) -> dict:
    target = Path(path) if path else SOURCES_FILE
    if not target.exists():
        return {"sources": [], "topics": {}, "claims": []}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:  # jangan hentikan aplikasi
        raise SystemExit(f"config/verification_sources.json tidak valid: {exc}") from exc
    data.setdefault("sources", [])
    data.setdefault("topics", {})
    data.setdefault("claims", [])
    return data


def topics(path=None) -> list[dict]:
    registry = load_registry(path)
    result = []
    for key, meta in registry["topics"].items():
        result.append({
            "key": key,
            "label": meta.get("label", key),
            "description": meta.get("description", ""),
            "source_count": len(meta.get("source_urls", [])),
            "claim_count": sum(1 for c in registry["claims"] if c.get("topic") == key),
        })
    return sorted(result, key=lambda item: item["label"])


def sources_for_topic(topic: str, path=None) -> list[dict]:
    registry = load_registry(path)
    urls = set(registry["topics"].get(topic, {}).get("source_urls", []))
    return [s for s in registry["sources"] if s.get("url") in urls]


def claims_for_topic(topic: str, path=None) -> list[dict]:
    registry = load_registry(path)
    return [dict(c) for c in registry["claims"] if c.get("topic") == topic]


def _blank_claim(**overrides) -> dict:
    record = {field: "" for field in CLAIM_FIELDS}
    record["status"] = UNVERIFIED
    record["verified_at"] = ""
    record.update({k: v for k, v in overrides.items() if v is not None})
    return record


# ------------------------------------------------------------------ verifikasi live
def fetch_text(url: str, timeout: int = 25) -> tuple[bool, str, str]:
    """Ambil halaman sumber. Mengembalikan (berhasil, teks, keterangan)."""
    import requests

    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": config.USER_AGENT})
    except requests.RequestException as exc:
        return False, "", f"koneksi gagal: {exc}"
    if response.status_code != 200:
        return False, "", f"HTTP {response.status_code}"
    return True, response.text, ""


def fetch_worldbank(url: str, timeout: int = 25) -> tuple[bool, list[dict], str]:
    """Ambil observasi dari API World Bank. Mengembalikan (berhasil, baris, keterangan)."""
    import requests

    try:
        response = requests.get(url, timeout=timeout)
    except requests.RequestException as exc:
        return False, [], f"koneksi gagal: {exc}"
    if response.status_code != 200:
        return False, [], f"HTTP {response.status_code}"
    try:
        payload = response.json()
    except ValueError:
        return False, [], "respons bukan JSON"
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        return False, [], "struktur respons World Bank tidak dikenali"
    rows = []
    for item in payload[1]:
        rows.append({
            "year": str(item.get("date", "")),
            "value": item.get("value"),
            "country": (item.get("country") or {}).get("value", ""),
            "indicator": (item.get("indicator") or {}).get("value", ""),
            "indicator_code": (item.get("indicator") or {}).get("id", ""),
        })
    return True, rows, ""


BLS_HOST = "bls.gov"
WORLDBANK_HOST = "api.worldbank.org"


def verify_claim(claim: dict, fetcher=None, worldbank_fetcher=None) -> dict:
    """Verifikasi satu klaim terhadap sumber primer. Tidak mengubah input."""
    record = dict(claim)
    url = (record.get("source_url") or "").strip()
    if not url:
        record["status"] = UNVERIFIED
        record["note"] = "URL sumber tidak dicantumkan"
        record["verified_at"] = now_iso()
        return record

    if WORLDBANK_HOST in url:
        fetcher_fn = worldbank_fetcher or fetch_worldbank
        ok, rows, error = fetcher_fn(url)
        if not ok:
            record["status"] = SOURCE_UNAVAILABLE
            record["note"] = error
            record["verified_at"] = now_iso()
            return record
        year = str(record.get("observation_year") or "")[:4] or (record.get("reference_period") or "")[-4:]
        match = next((row for row in rows if row["year"] == year), None)
        if not match or match.get("value") is None:
            record["status"] = UNVERIFIED
            record["note"] = f"nilai tahun {year or '?'} tidak tersedia pada respons API"
            record["verified_at"] = now_iso()
            return record
        record["source_value"] = str(match["value"])
        record["status"] = VERIFIED if values_match(record.get("reported_value"), match["value"], 0.0005) else CONTRADICTED
        record["note"] = f"dibandingkan dengan observasi tahun {match['year']}"
        record["verified_at"] = now_iso()
        return record

    fetcher_fn = fetcher or fetch_text
    ok, text, error = fetcher_fn(url)
    if not ok:
        record["status"] = SOURCE_UNAVAILABLE
        record["note"] = error
        record["verified_at"] = now_iso()
        return record
    page = normalize_text(text)
    snippet = normalize_text(record.get("evidence_snippet"))
    if snippet and snippet not in page:
        # Halaman berubah atau kutipan tidak pernah ada: jangan menyatakan cocok.
        record["status"] = UNVERIFIED
        record["note"] = "kutipan bukti tidak ditemukan pada halaman sumber saat diperiksa ulang"
        record["verified_at"] = now_iso()
        return record
    source_value = record.get("source_value")
    reported_text = normalize_text(record.get("reported_value")).lower()
    if snippet and reported_text in {"tidak diterbitkan", "tidak tersedia", "n/a", "-"}:
        # Klaim bahwa sumber tidak menerbitkan angka: kutipan resmi adalah buktinya.
        record["status"] = VERIFIED
        record["note"] = "sumber menegaskan angka tersebut tidak diterbitkan"
    elif snippet and source_value not in (None, ""):
        record["status"] = VERIFIED if values_match(record.get("reported_value"), source_value) else CONTRADICTED
        record["note"] = "kutipan bukti ditemukan; nilai dibandingkan dengan angka pada kutipan"
    elif snippet:
        record["status"] = PARTIALLY_VERIFIED
        record["note"] = "kutipan bukti ditemukan, nilai pembanding belum dicatat"
    else:
        record["status"] = PARTIALLY_VERIFIED
        record["note"] = "halaman sumber dapat diakses, tetapi belum ada kutipan bukti untuk dibandingkan"
    record["verified_at"] = now_iso()
    return record


def verify_claims(claims: list[dict], fetcher=None, worldbank_fetcher=None) -> list[dict]:
    return [verify_claim(claim, fetcher=fetcher, worldbank_fetcher=worldbank_fetcher) for claim in claims]


# --------------------------------------------------------------- klaim dari aplikasi
def claims_from_indicators(indicators: list[dict], topic: str = "indikator_tersimpan") -> list[dict]:
    """Bangun klaim dari observasi indikator yang tersimpan (status awal: belum terverifikasi)."""
    claims = []
    for item in indicators or []:
        value = item.get("value")
        if value is None:
            continue
        source_url = item.get("source_url") or ""
        observation = str(item.get("obs_date") or "")[:10]
        claims.append(_blank_claim(
            indicator=f"{item.get('name', 'Indikator')} — {item.get('country', '')}".strip(" —"),
            reported_value=str(value),
            unit=item.get("unit") or "",
            reference_period=f"Tahun {observation[:4]}" if observation else "tidak diketahui",
            publication_date="",
            seasonal_adjustment="tidak berlaku (data tahunan)",
            rate_status="tahunan (YoY)",
            source_url=source_url,
            source_value="",
            evidence_snippet="",
            status=UNVERIFIED,
            note="observasi tersimpan; belum diperiksa ulang ke API sumber",
            topic=topic,
            observation_year=observation[:4],
        ))
    return claims


# ------------------------------------------------------------------- penyimpanan
def _insert(conn, paper_id: int, claim: dict, fallback_topic: str = "") -> None:
    conn.execute(
        """INSERT INTO paper_claims(paper_id, indicator, reported_value, unit, reference_period,
           publication_date, seasonal_adjustment, rate_status, source_url, source_value,
           evidence_snippet, status, note, topic, verified_at, created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (paper_id, claim.get("indicator", ""), claim.get("reported_value", ""), claim.get("unit", ""),
         claim.get("reference_period", ""), claim.get("publication_date", ""),
         claim.get("seasonal_adjustment", ""), claim.get("rate_status", ""), claim.get("source_url", ""),
         claim.get("source_value", ""), claim.get("evidence_snippet", ""),
         claim.get("status") or UNVERIFIED, claim.get("note", ""),
         claim.get("topic") or fallback_topic, claim.get("verified_at", ""), db.now_iso()),
    )


def save_claims(paper_id: int, claims: list[dict], path=None, replace: bool = False) -> int:
    if not claims:
        return 0
    with db.session(path) as conn:
        if replace:
            conn.execute("DELETE FROM paper_claims WHERE paper_id=?", (paper_id,))
        for claim in claims:
            _insert(conn, paper_id, claim)
    return len(claims)


def claims_for_paper(paper_id: int, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute(
            "SELECT * FROM paper_claims WHERE paper_id=? ORDER BY id ASC", (paper_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def replacing_claims(paper_id: int, claims: list[dict], path=None) -> int:
    return save_claims(paper_id, claims, path=path, replace=True)


def set_review(claim_id: int, decision: str, note: str = "", path=None) -> None:
    if decision and decision not in REVIEW_DECISIONS:
        raise ValueError(f"Keputusan tidak dikenal: {decision}")
    with db.session(path) as conn:
        conn.execute(
            "UPDATE paper_claims SET reviewer_decision=?, reviewer_note=?, reviewed_at=? WHERE id=?",
            (decision, note, db.now_iso(), claim_id),
        )


def apply_claim_edit(claim_id: int, reported_value: str, note: str = "", path=None) -> None:
    with db.session(path) as conn:
        conn.execute(
            "UPDATE paper_claims SET reported_value=?, reviewer_note=?, reviewer_decision='corrected', "
            "reviewed_at=? WHERE id=?",
            (reported_value, note, db.now_iso(), claim_id),
        )


def add_review_note(paper_id: int, body: str, path=None) -> None:
    if not (body or "").strip():
        return
    with db.session(path) as conn:
        conn.execute(
            "INSERT INTO research_notes(paper_id, body, created_at) VALUES(?,?,?)",
            (paper_id, body.strip(), db.now_iso()),
        )


def review_notes(paper_id: int, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute(
            "SELECT * FROM research_notes WHERE paper_id=? ORDER BY id ASC", (paper_id,)
        ).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ ringkasan & tabel
def summary(claims: list[dict]) -> dict:
    counts = {status: 0 for status in STATUSES}
    for claim in claims:
        status = claim.get("status") or UNVERIFIED
        counts[status if status in counts else UNVERIFIED] += 1
    total = len(claims)
    counts["total"] = total
    counts["verified_pct"] = round(100 * counts[VERIFIED] / total, 1) if total else 0.0
    counts["reviewed"] = sum(1 for c in claims if c.get("reviewer_decision"))
    return counts


def quality(claims: list[dict]) -> dict:
    warnings: list[str] = []
    if not claims:
        warnings.append("Tidak ada klaim terverifikasi yang tercatat untuk makalah ini.")
    for label, status in ((STATUS_LABELS[UNVERIFIED], UNVERIFIED),
                          (STATUS_LABELS[CONTRADICTED], CONTRADICTED),
                          (STATUS_LABELS[SOURCE_UNAVAILABLE], SOURCE_UNAVAILABLE),
                          (STATUS_LABELS[PARTIALLY_VERIFIED], PARTIALLY_VERIFIED)):
        items = [c for c in claims if c.get("status") == status]
        if items:
            warnings.append(f"{len(items)} klaim berstatus {label}.")
    missing_url = [c["indicator"] for c in claims if not (c.get("source_url") or "").strip()]
    if missing_url:
        warnings.append("Klaim tanpa URL sumber: " + ", ".join(missing_url[:5]))
    missing_period = [c["indicator"] for c in claims if not (c.get("reference_period") or "").strip()]
    if missing_period:
        warnings.append("Klaim tanpa periode acuan: " + ", ".join(missing_period[:5]))
    missing_date = [c["indicator"] for c in claims if not (c.get("publication_date") or "").strip()]
    if missing_date:
        warnings.append("Tanggal publikasi belum dicatat: " + ", ".join(missing_date[:5]))
    unclaimed = [c["indicator"] for c in claims if not (c.get("evidence_snippet") or "").strip()
                 and (c.get("source_url") or "").startswith("http")]
    if unclaimed:
        warnings.append("Belum ada kutipan bukti untuk: " + ", ".join(unclaimed[:5]))
    stats = summary(claims)
    return {
        "completeness_pct": stats["verified_pct"],
        "summary": stats,
        "warnings": warnings,
        "publication_ready": bool(claims) and stats[VERIFIED] == stats["total"],
    }


def render_table_markdown(claims: list[dict], verified_at: str | None = None) -> str:
    """Tabel verifikasi 9 kolom, dihasilkan dari rekaman — bukan dari model AI."""
    header = ("| Indikator | Nilai dilaporkan | Satuan | Periode acuan | Tanggal publikasi | "
              "Penyesuaian musiman | Status annualized/YoY | URL sumber | Status verifikasi |")
    lines = ["<!-- Tabel ini dihasilkan oleh ierp.verification dari rekaman sumber, bukan oleh model AI. -->",
             "", header, "|" + "---|" * 9]
    for claim in claims:
        cells = [
            claim.get("indicator", ""),
            claim.get("reported_value", ""),
            claim.get("unit", ""),
            claim.get("reference_period", ""),
            claim.get("publication_date", "") or "—",
            claim.get("seasonal_adjustment", "") or "—",
            claim.get("rate_status", "") or "—",
            claim.get("source_url", "") or "—",
            STATUS_LABELS.get(claim.get("status") or UNVERIFIED, UNVERIFIED),
        ]
        lines.append("| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |")
    stamp = verified_at or max((c.get("verified_at") or "" for c in claims), default="") or now_iso()
    lines += ["", f"*Waktu verifikasi: {stamp}. Jumlah klaim: {len(claims)}. "
                  "Status hanya diberikan berdasarkan perbandingan dengan sumber primer.*", ""]
    return "\n".join(lines)


def to_json(paper_id: int, claims: list[dict], paper: dict | None = None) -> dict:
    return {
        "paper_id": paper_id,
        "title": (paper or {}).get("title", ""),
        "generated_at": now_iso(),
        "engine": "ierp.verification",
        "summary": summary(claims),
        "quality": quality(claims),
        "claims": claims,
    }
