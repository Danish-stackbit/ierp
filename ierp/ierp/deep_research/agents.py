"""Tujuh agen Deep Research Intelligence Engine.

Setiap agen memisahkan dua hal dengan tegas: apa yang benar-benar tersedia sebagai
bukti (data basis data, rilis primer, registry verifikasi) dan apa yang merupakan
penalaran (interpretasi, hipotesis, proyeksi). Bila bukti tidak ada, agen menyatakan
keterbatasan itu alih-alih mengarang.

Semua agen memiliki jalur non-AI sehingga riset tetap berjalan tanpa kunci API.
"""
from __future__ import annotations

import json

from ierp import db, verification
from ierp.ai import providers

PORTALS = [
    {"name": "Federal Reserve", "url": "https://www.federalreserve.gov/", "type": "bank sentral"},
    {"name": "Bureau of Labor Statistics", "url": "https://www.bls.gov/", "type": "statistik resmi"},
    {"name": "Bureau of Economic Analysis", "url": "https://www.bea.gov/", "type": "statistik resmi"},
    {"name": "IMF", "url": "https://www.imf.org/", "type": "institusi multilateral"},
    {"name": "World Bank", "url": "https://www.worldbank.org/", "type": "institusi multilateral"},
    {"name": "OECD", "url": "https://www.oecd.org/", "type": "institusi multilateral"},
    {"name": "BIS", "url": "https://www.bis.org/", "type": "bank sentral internasional"},
    {"name": "NBER", "url": "https://www.nber.org/", "type": "lembaga riset akademik"},
]

# Taksonomi saluran transmisi yang diperiksa secara sistematis pada setiap topik.
TRANSMISSION_CHANNELS = [
    ("suku bunga dan biaya pinjaman", "kebijakan moneter -> biaya kredit rumah tangga dan korporasi"),
    ("kondisi kredit", "standar penyaluran kredit -> volume kredit -> konsumsi dan investasi"),
    ("permintaan tenaga kerja", "permintaan agregat -> lowongan kerja -> pertumbuhan upah"),
    ("upah dan biaya per unit", "upah nominal -> unit labor costs -> margin dan harga jual"),
    ("harga komoditas dan impor", "harga global -> harga impor -> harga produsen -> harga konsumen"),
    ("ekspektasi inflasi", "ekspektasi -> penetapan harga dan upah -> inflasi aktual"),
    ("nilai tukar", "selisih suku bunga -> arus modal -> kurs -> harga barang impor"),
    ("kebijakan fiskal", "belanja dan transfer -> permintaan agregat -> tekanan harga"),
]

CLAIM_TYPES = ("verified_fact", "data_finding", "interpretation", "hypothesis", "forecast",
               "unverified")


def _json_block(text: str) -> dict | None:
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _ask(system: str, user: str, profile: str = "DEEP_RESEARCH", path=None) -> tuple[dict | None, dict]:
    result = providers.chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        profile=profile, path=path, category="deep_research",
    )
    meta = {"used_ai": result.ok, "provider": result.provider, "model": result.model,
            "status": result.status, "error": result.error}
    if not result.ok:
        return None, meta
    return _json_block(result.text), meta


def _system(role: str) -> str:
    return (
        f"Anda {role} dalam sistem riset ekonomi IERP. Bahasa Indonesia akademik. "
        "Jangan mengarang angka, kutipan, nama penulis, DOI, jurnal, atau URL. "
        "Bedakan [FAKTA], [DATA], [INTERPRETASI], [HIPOTESIS], dan [PROYEKSI]. "
        "Jika bukti tidak cukup, tulis eksplisit bahwa bukti tidak memadai. Balas hanya JSON."
    )


# ------------------------------------------------------- 1. Research Question Architect
def research_question_architect(ctx: dict, use_ai: bool = True, path=None) -> dict:
    topic = ctx["topic"]
    question = (ctx.get("question") or "").strip()
    geography = ctx.get("geography") or "global"
    period = ctx.get("period") or "periode terbaru yang tersedia"
    payload, meta = (None, {})
    if use_ai:
        payload, meta = _ask(
            _system("arsitek pertanyaan riset"),
            ("Rumuskan masalah riset yang spesifik dan dapat diuji untuk topik berikut.\n"
             f"TOPIK: {topic}\nPERTANYAAN AWAL: {question or '(belum ada)'}\n"
             f"GEOGRAFI: {geography}\nPERIODE: {period}\n"
             "Balas JSON: {\"problem\": str, \"questions\": [str], \"hypotheses\": "
             "[{\"statement\": str, \"support\": str, \"reject\": str}], "
             "\"variables\": [str], \"what_would_be_needed\": [str]}. "
             "Maksimal 3 pertanyaan dan 3 hipotesis. Jangan menyebut angka yang tidak diberikan."),
            path=path,
        )
    if payload:
        questions = [str(q) for q in payload.get("questions", []) if str(q).strip()][:3]
        hypotheses = []
        for idx, item in enumerate(payload.get("hypotheses", [])[:3], start=1):
            if isinstance(item, dict) and item.get("statement"):
                hypotheses.append({
                    "id": f"H{idx}", "statement": str(item["statement"]),
                    "support": str(item.get("support", "")), "reject": str(item.get("reject", "")),
                })
        result = {
            "problem": str(payload.get("problem") or f"Masalah riset: {topic}"),
            "questions": questions or [question or f"Bagaimana {topic} dapat dijelaskan secara empiris?"],
            "hypotheses": hypotheses,
            "variables": [str(v) for v in payload.get("variables", [])][:8],
            "what_would_be_needed": [str(v) for v in payload.get("what_would_be_needed", [])][:6],
            "method": f"AI ({meta.get('provider')}/{meta.get('model')}) dengan validasi struktur",
            **meta,
        }
        return result
    questions = [question] if question else [
        f"Sejauh mana {topic} tercermin pada indikator yang tersedia untuk {geography}?",
        f"Perubahan struktural apa yang dapat diidentifikasi pada {period}?",
    ]
    return {
        "problem": (f"Riset ini meneliti {topic} untuk wilayah {geography}. "
                    "Fokus diberikan pada hubungan antarvariabel yang dapat diperiksa dengan data tersimpan, "
                    "bukan pada ringkasan berita."),
        "questions": questions[:3],
        "hypotheses": [
            {"id": "H1", "statement": f"Perkembangan {topic} tercermin pada pergerakan indikator utama yang tersedia.",
             "support": "Indikator terkait bergerak searah dan besarannya konsisten dengan mekanisme yang dijelaskan.",
             "reject": "Indikator tidak bergerak sesuai mekanisme, atau arahnya berlawanan."},
        ],
        "variables": [],
        "what_would_be_needed": ["Data frekuensi lebih tinggi", "Identifikasi kausal (bukan korelasi)"],
        "method": "template deterministik (AI tidak aktif)",
        "used_ai": False, "provider": "", "model": "", "status": "FALLBACK", "error": "",
    }


# ---------------------------------------------------------- 2. Research Literature Analyst
def literature_analyst(ctx: dict, use_ai: bool = True, path=None) -> dict:
    # Registry sumber adalah berkas konfigurasi, bukan basis data: path argumen di sini
    # adalah path database, jadi registry selalu dibaca dari lokasi bakunya.
    registry = verification.topics()
    sources = []
    for topic in registry:
        for source in verification.sources_for_topic(topic["key"]):
            sources.append({"topic": topic["label"], "name": source.get("name"),
                            "publisher": source.get("publisher"), "url": source.get("url"),
                            "publication_date": source.get("publication_date")})
    payload, meta = (None, {})
    if use_ai:
        payload, meta = _ask(
            _system("analis literatur ekonomi"),
            ("Susun kerangka literatur untuk topik berikut TANPA menyebut judul paper, penulis, DOI, "
             "atau tahun publikasi yang tidak diberikan kepada Anda. Sebutkan aliran pemikiran dan "
             "mekanisme yang diperdebatkan saja.\n"
             f"TOPIK: {ctx['topic']}\nPERTANYAAN: {ctx.get('question') or '-'}\n"
             f"SUMBER PRIMER YANG TERSEDIA DI SISTEM: {json.dumps([s['name'] for s in sources][:10], ensure_ascii=False)}\n"
             "Balas JSON: {\"schools\": [{\"name\": str, \"core_argument\": str, \"implication\": str}], "
             "\"debates\": [str], \"gaps\": [str], \"disclosure\": str}."),
            path=path,
        )
    schools = []
    debates, gaps = [], []
    if payload:
        for item in payload.get("schools", [])[:5]:
            if isinstance(item, dict) and item.get("name"):
                schools.append({"name": str(item["name"]),
                                "core_argument": str(item.get("core_argument", "")),
                                "implication": str(item.get("implication", ""))})
        debates = [str(d) for d in payload.get("debates", [])][:5]
        gaps = [str(g) for g in payload.get("gaps", [])][:5]
    disclosure = (
        "Sistem tidak mengunduh teks paper akademik pada langkah ini. Karena itu tidak ada judul, "
        "penulis, DOI, atau kutipan literatur yang diklaim; yang tersedia hanya daftar portal institusi "
        "otoritatif dan sumber primer pada registry verifikasi IERP."
    )
    return {
        "portals": PORTALS,
        "primary_sources_available": sources,
        "schools": schools,
        "debates": debates,
        "gaps": gaps,
        "disclosure": disclosure,
        "method": "daftar portal + registry sumber; narasi literatur tidak dikarang",
        **meta,
    }


# --------------------------------------------------------- 3. Economic Data Investigator
def data_investigator(ctx: dict, path=None) -> dict:
    codes = ctx.get("indicator_codes") or []
    dataset = []
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM economic_indicators ORDER BY country, code").fetchall()
        for row in rows:
            indicator = dict(row)
            if codes and indicator["code"] not in codes:
                continue
            obs = conn.execute(
                "SELECT obs_date, value, retrieved_at, source_url FROM indicator_observations "
                "WHERE indicator_id=? ORDER BY obs_date", (indicator["id"],)).fetchall()
            values = [dict(o) for o in obs if o["value"] is not None]
            dataset.append({
                "code": indicator["code"], "name": indicator["name"],
                "country": indicator["country"], "unit": indicator["unit"],
                "frequency": indicator["frequency"], "provider": indicator["provider"],
                "source_url": indicator["source_url"],
                "observations": len(values),
                "first_period": values[0]["obs_date"] if values else "",
                "last_period": values[-1]["obs_date"] if values else "",
                "missing_observations": len(obs) - len(values),
                "retrieved_at": values[-1]["retrieved_at"] if values else "",
                "series": [{"obs_date": v["obs_date"], "value": v["value"]} for v in values],
            })
    gaps = [d["name"] for d in dataset if d["observations"] < 5]
    frequencies = sorted({d["frequency"] or "tidak diketahui" for d in dataset})
    return {
        "dataset": dataset,
        "indicator_count": len(dataset),
        "total_observations": sum(d["observations"] for d in dataset),
        "frequencies": frequencies,
        "gaps": gaps,
        "notes": [
            "Nilai diambil dari tabel indicator_observations tanpa interpolasi.",
            "Frekuensi dan satuan berbeda antarindikator; perbandingan hanya dilakukan pada satuan dan periode yang sebanding.",
            "Angka dapat direvisi oleh penerbit data; tanggal pengambilan dicatat per seri.",
        ],
        "method": "kueri SQLite langsung (non-AI)",
        "used_ai": False, "provider": "", "model": "", "status": "OK", "error": "",
    }


# ----------------------------------------------------------- 4. Economic Mechanism Analyst
def mechanism_analyst(ctx: dict, use_ai: bool = True, path=None) -> dict:
    findings = ctx.get("quant", {}).get("results", [])
    evidence_lines = []
    for item in findings[:6]:
        summary = item.get("summary", {})
        if summary.get("count"):
            evidence_lines.append(
                f"{item['name']} ({item['country']}, {item['unit']}): {summary['count']} observasi, "
                f"{summary['first_period']}–{summary['last_period']}, nilai terakhir {summary['last']}."
            )
    payload, meta = (None, {})
    if use_ai:
        payload, meta = _ask(
            _system("analis mekanisme ekonomi"),
            ("Jelaskan mekanisme transmisi yang masuk akal untuk topik ini, dengan memisahkan klaim "
             "yang didukung data tersedia dan yang masih hipotesis.\n"
             f"TOPIK: {ctx['topic']}\nDATA TERSEDIA:\n" + "\n".join(evidence_lines) +
             "\nBalas JSON: {\"channels\": [{\"channel\": str, \"mechanism\": str, \"lag\": str, "
             "\"evidence\": str, \"confidence\": \"rendah|sedang|tinggi\"}], \"not_supported\": [str]}."),
            path=path,
        )
    channels = []
    if payload:
        for item in payload.get("channels", [])[:8]:
            if isinstance(item, dict) and item.get("channel"):
                channels.append({
                    "channel": str(item["channel"]), "mechanism": str(item.get("mechanism", "")),
                    "lag": str(item.get("lag", "tidak ditentukan")),
                    "evidence": str(item.get("evidence", "")),
                    "confidence": str(item.get("confidence", "rendah")),
                    "label": "[HIPOTESIS]",
                })
    if not channels:
        for name, mechanism in TRANSMISSION_CHANNELS:
            channels.append({
                "channel": name,
                "mechanism": mechanism,
                "lag": "bervariasi (1–6 kuartal)",
                "evidence": "kerangka teoretis; belum diuji dengan data pada proyek ini",
                "confidence": "rendah",
                "label": "[HIPOTESIS]",
            })
    return {
        "channels": channels,
        "not_supported": [str(x) for x in (payload or {}).get("not_supported", [])][:5],
        "data_basis": evidence_lines,
        "method": "kerangka transmisi + penilaian bukti data tersimpan",
        **meta,
    }


# --------------------------------------------------------- 5. Quantitative Research Analyst
def quantitative_analyst(ctx: dict, path=None) -> dict:
    from ierp.deep_research import quant

    dataset = ctx.get("data", {}).get("dataset", [])
    results = []
    for indicator in dataset:
        rows = indicator.get("series", [])
        if len(rows) < 3:
            continue
        results.append(quant.analyse_indicator(indicator, rows))
    relations = []
    usable = [i for i in dataset if len(i.get("series", [])) >= 4]
    for left_idx in range(min(len(usable), 4)):
        for right_idx in range(left_idx + 1, min(len(usable), 4)):
            left, right = usable[left_idx], usable[right_idx]
            if left["country"] != right["country"] and {left["country"], right["country"]} != {"Dunia", "Indonesia"}:
                continue
            corr = quant.correlation(left["series"], right["series"])
            if corr.get("r") is None:
                continue
            relations.append({
                "left": left["name"], "right": right["name"], "country": left["country"],
                "unit_left": left["unit"], "unit_right": right["unit"],
                "correlation": corr,
                "regression": quant.ols(right["series"], left["series"]),
            })
    return {
        "results": results,
        "relations": relations[:6],
        "methods": sorted({"statistik deskriptif", "laju perubahan", "rata-rata bergerak",
                          "korelasi Pearson", "OLS dua variabel"}),
        "caveats": [
            "Korelasi dan regresi dua variabel tidak mengidentifikasi kausalitas.",
            "Frekuensi tahunan mengurangi jumlah observasi dan kekuatan uji statistik.",
            "Perbandingan lintas negara mengabaikan perbedaan definisi dan metodologi statistik.",
        ],
        "method": "perhitungan deterministik Python (bukan model bahasa)",
        "used_ai": False, "provider": "", "model": "", "status": "OK", "error": "",
    }


# ------------------------------------------------ 6. Counterargument & Critical Thinking
def critical_analyst(ctx: dict, use_ai: bool = True, path=None) -> dict:
    hypotheses = ctx.get("questions", {}).get("hypotheses", [])
    quant_ctx = ctx.get("quant", {})
    payload, meta = (None, {})
    if use_ai:
        payload, meta = _ask(
            _system("analis kritis yang bertugas menyangkal argumen utama"),
            ("Cari kelemahan dan penjelasan alternatif. Jangan menambah data baru.\n"
             f"TOPIK: {ctx['topic']}\nHIPOTESIS: {json.dumps(hypotheses, ensure_ascii=False)}\n"
             f"TEMUAN KUANTITATIF: {json.dumps([r['summary'] for r in quant_ctx.get('results', [])][:5], ensure_ascii=False, default=str)}\n"
             "Balas JSON: {\"challenges\": [str], \"alternative_explanations\": [str], "
             "\"omitted_variables\": [str], \"design_weaknesses\": [str], "
             "\"what_would_change_conclusion\": [str]}."),
            path=path,
        )
    fallback_challenges = [
        "Arah sebab-akibat tidak diidentifikasi; variabel X dan Y dapat dipengaruhi faktor ketiga.",
        "Periode pengamatan pendek sehingga siklus ekonomi panjang tidak tercakup.",
        "Data tahunan menyembunyikan dinamika kuartalan yang relevan bagi kebijakan.",
    ]
    alternatives = [
        "Perubahan dapat berasal dari guncangan penawaran global, bukan permintaan domestik.",
        "Perubahan komposisi (bauran) industri dapat menggeser rata-rata tanpa perubahan perilaku.",
        "Revisi data resmi berikutnya dapat mengubah besaran, meski arah umumnya bertahan.",
    ]
    return {
        "challenges": [str(x) for x in (payload or {}).get("challenges", [])][:6] or fallback_challenges,
        "alternative_explanations": ([str(x) for x in (payload or {}).get("alternative_explanations", [])][:6]
                                     or alternatives),
        "omitted_variables": [str(x) for x in (payload or {}).get("omitted_variables", [])][:6]
        or ["ekspektasi inflasi", "kebijakan fiskal", "harga komoditas global"],
        "design_weaknesses": [str(x) for x in (payload or {}).get("design_weaknesses", [])][:6]
        or ["tidak ada strategi identifikasi kausal", "jumlah observasi terbatas"],
        "what_would_change_conclusion": ([str(x) for x in (payload or {}).get("what_would_change_conclusion", [])][:6]
                                         or ["data frekuensi lebih tinggi dengan variasi eksogen",
                                             "bukti bahwa mekanisme yang diklaim tidak beroperasi pada periode lain"]),
        "method": "analisis kontra-argumen (AI)" if payload else "daftar periksa kritis deterministik",
        **meta,
    }


# ------------------------------------------------------------ 7. Research Synthesis Writer
def synthesis_writer(ctx: dict, use_ai: bool = True, path=None) -> dict:
    quant_ctx = ctx.get("quant", {})
    results = quant_ctx.get("results", [])
    facts = []
    for item in results[:6]:
        summary = item.get("summary", {})
        if not summary.get("count"):
            continue
        facts.append(
            f"{item['name']} ({item['country']}): {summary['first_period']} {summary['first']} → "
            f"{summary['last_period']} {summary['last']} {item['unit']}; "
            f"rata-rata {summary['mean']}, rentang {summary['min']['value']}–{summary['max']['value']}."
        )
    payload, meta = (None, {})
    if use_ai:
        payload, meta = _ask(
            _system("penulis sintesis riset ekonomi"),
            ("Tulis diskusi yang menghubungkan bukti berikut dengan hipotesis. Jangan menambah angka "
             "baru di luar yang diberikan.\n"
             f"TOPIK: {ctx['topic']}\nPERTANYAAN: {json.dumps(ctx.get('questions', {}).get('questions', []), ensure_ascii=False)}\n"
             f"HIPOTESIS: {json.dumps(ctx.get('questions', {}).get('hypotheses', []), ensure_ascii=False)}\n"
             f"FAKTA DATA: {json.dumps(facts, ensure_ascii=False)}\n"
             f"KRITIK: {json.dumps(ctx.get('critical', {}).get('challenges', [])[:4], ensure_ascii=False)}\n"
             "Balas JSON: {\"abstract\": str, \"discussion\": [str], \"implications\": [str], "
             "\"conclusion\": [str], \"hypothesis_assessment\": [{\"id\": str, \"verdict\": "
             "\"didukung|tidak didukung|belum dapat dinilai\", \"reason\": str}]}."),
            path=path,
        )
    if payload:
        return {
            "abstract": str(payload.get("abstract", "")),
            "discussion": [str(x) for x in payload.get("discussion", [])][:6],
            "implications": [str(x) for x in payload.get("implications", [])][:6],
            "conclusion": [str(x) for x in payload.get("conclusion", [])][:5],
            "hypothesis_assessment": [
                {"id": str(item.get("id", "")), "verdict": str(item.get("verdict", "belum dapat dinilai")),
                 "reason": str(item.get("reason", ""))}
                for item in payload.get("hypothesis_assessment", [])[:4] if isinstance(item, dict)
            ],
            "method": f"AI ({meta.get('provider')}/{meta.get('model')})",
            **meta,
        }
    discussion = [
        "[DATA] " + fact for fact in facts[:4]
    ] or ["[KETERBATASAN] Tidak ada indikator dengan observasi memadai untuk analisis kuantitatif."]
    return {
        "abstract": (f"Riset ini meneliti {ctx['topic']} menggunakan data indikator yang tersimpan pada "
                     "basis data IERP. Temuan bersifat deskriptif; identifikasi kausal tidak dilakukan."),
        "discussion": discussion,
        "implications": ["[INTERPRETASI] Implikasi kebijakan tidak dapat disimpulkan tanpa identifikasi kausal.",
                         "[HIPOTESIS] Arah hubungan perlu diuji dengan data frekuensi lebih tinggi."],
        "conclusion": ["[KETERBATASAN] Kesimpulan dibatasi oleh cakupan data yang tersedia dan metode deskriptif.",
                       "[DATA] Semua angka pada dokumen ini dihitung dari observasi tersimpan."],
        "hypothesis_assessment": [],
        "method": "template sintesis deterministik (AI tidak aktif)",
        "used_ai": False, "provider": "", "model": "", "status": "FALLBACK", "error": "",
    }


# ---------------------------------------------------------------- Evidence tracking
def evidence_rows(project_id: int, ctx: dict) -> list[dict]:
    """Catat klaim penting beserta sumber, periode, dan metode analisisnya."""
    rows: list[dict] = []
    for item in ctx.get("quant", {}).get("results", []):
        summary = item.get("summary", {})
        if not summary.get("count"):
            continue
        rows.append({
            "claim": (f"{item['name']} {item['country']} bergerak dari {summary['first']} "
                      f"({summary['first_period']}) ke {summary['last']} ({summary['last_period']}) {item['unit']}."),
            "claim_type": "data_finding",
            "source": item.get("provider") or "",
            "source_url": item.get("source_url") or "",
            "publication_date": "",
            "reference_period": f"{summary['first_period']}–{summary['last_period']}",
            "method": "statistik deskriptif dari observasi tersimpan",
            "section": "Temuan Empiris",
            "status": "data_tersimpan",
        })
    for relation in ctx.get("quant", {}).get("relations", [])[:3]:
        corr = relation.get("correlation", {})
        if corr.get("r") is None:
            continue
        rows.append({
            "claim": (f"Korelasi {relation['left']} dengan {relation['right']} = {corr['r']} "
                      f"(n={corr['n']}, {corr['period_start']}–{corr['period_end']})."),
            "claim_type": "data_finding",
            "source": "perhitungan IERP",
            "source_url": "",
            "publication_date": "",
            "reference_period": f"{corr['period_start']}–{corr['period_end']}",
            "method": "koefisien korelasi Pearson",
            "section": "Analisis Komparatif",
            "status": "dihitung_python",
        })
    for hypothesis in ctx.get("questions", {}).get("hypotheses", []):
        rows.append({
            "claim": hypothesis.get("statement", ""),
            "claim_type": "hypothesis",
            "source": "Research Question Architect",
            "source_url": "",
            "publication_date": "",
            "reference_period": ctx.get("period") or "",
            "method": "perumusan hipotesis",
            "section": "Hipotesis",
            "status": "belum_diuji",
        })
    for channel in ctx.get("mechanism", {}).get("channels", [])[:4]:
        rows.append({
            "claim": f"{channel['channel']}: {channel['mechanism']}",
            "claim_type": "hypothesis",
            "source": "kerangka transmisi ekonomi",
            "source_url": "",
            "publication_date": "",
            "reference_period": ctx.get("period") or "",
            "method": "analisis mekanisme",
            "section": "Analisis Mekanisme Ekonomi",
            "status": channel.get("confidence", "rendah"),
        })
    return rows