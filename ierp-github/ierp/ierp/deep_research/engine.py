"""Mesin riset mendalam 14 langkah dengan penyimpanan artefak per tahap.

Setiap tahap disimpan ke tabel ``research_stages`` segera setelah selesai, sehingga
proses bisa dilanjutkan setelah gangguan tanpa mengulang tahap yang sudah beres.
Nilai antara (pertanyaan, dataset, perhitungan, kritik, sintesis) tetap bisa diperiksa
pengguna — kesimpulan akhir tidak muncul sebagai kotak hitam.

Mode A (Economic Intelligence Brief) dan Mode B (Deep Macroeconomic Research) dipisah
secara eksplisit: ringkasan berita tidak pernah diperlakukan sebagai riset mendalam.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from ierp import config, db, econ, reports, verification
from ierp.deep_research import agents, quant

MODE_BRIEF = "brief"
MODE_DEEP = "deep"

STEPS = [
    (1, "Masalah penelitian", "Merumuskan masalah ekonomi yang diteliti"),
    (2, "Pertanyaan dan hipotesis", "Pertanyaan spesifik yang dapat diuji + kriteria dukungan/penolakan"),
    (3, "Ruang lingkup", "Geografi, periode, variabel, dan definisi"),
    (4, "Literatur dan teori", "Aliran pemikiran, perdebatan, celah riset (tanpa sitasi karangan)"),
    (5, "Pengumpulan data", "Data primer dari basis data IERP dan registry verifikasi"),
    (6, "Verifikasi data", "Pencocokan nilai dengan sumber primer"),
    (7, "Konteks historis", "Rentang panjang, titik balik, perubahan struktural"),
    (8, "Mekanisme ekonomi", "Saluran transmisi, arah, jeda waktu, dan status bukti"),
    (9, "Analisis kuantitatif", "Pertumbuhan, korelasi, regresi, dan keterbatasannya"),
    (10, "Penjelasan alternatif", "Kontra-argumen, variabel terlewat, kelemahan desain"),
    (11, "Sintesis dan evaluasi hipotesis", "Menghubungkan bukti dengan kesimpulan"),
    (12, "Keterbatasan dan ketidakpastian", "Batas bukti, metode, dan cakupan"),
    (13, "Penyusunan makalah", "Makalah lengkap dengan tabel verifikasi"),
    (14, "Publication Studio", "Mengirim makalah ke mesin desain publikasi"),
]

STEP_NAMES = {num: name for num, name, _ in STEPS}


# ------------------------------------------------------------------ proyek
def create_project(topic: str, question: str = "", geography: str = "Indonesia",
                   period: str = "", depth: str = "standard", mode: str = MODE_DEEP,
                   path=None) -> int:
    if not (topic or "").strip() and not (question or "").strip():
        raise ValueError("Topik atau pertanyaan riset wajib diisi")
    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO research_projects(topic, question, mode, geography, period, depth,
               status, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            ((topic or question).strip(), question.strip(), mode, geography, period, depth,
             "draft", db.now_iso(), db.now_iso()),
        )
        project_id = int(cursor.lastrowid)
        for num, name, _ in STEPS:
            conn.execute(
                """INSERT INTO research_stages(project_id, step, name, status) VALUES(?,?,?,'pending')
                ON CONFLICT(project_id, step) DO NOTHING""",
                (project_id, num, name),
            )
        conn.commit()
    return project_id


def project(project_id: int, path=None) -> dict | None:
    with db.session(path) as conn:
        row = conn.execute("SELECT * FROM research_projects WHERE id=?", (project_id,)).fetchone()
    return dict(row) if row else None


def stages(project_id: int, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM research_stages WHERE project_id=? ORDER BY step",
                            (project_id,)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try:
            item["payload_data"] = json.loads(item.get("payload") or "{}")
        except (TypeError, ValueError):
            item["payload_data"] = {}
        result.append(item)
    return result


def stage(project_id: int, step: int, path=None) -> dict | None:
    return next((s for s in stages(project_id, path=path) if s["step"] == step), None)


def _save_stage(project_id: int, step: int, status: str, payload: dict | None = None,
                method: str = "", error: str = "", path=None) -> None:
    with db.session(path) as conn:
        conn.execute(
            """UPDATE research_stages SET status=?, payload=?, method=?, error=?,
               finished_at=? WHERE project_id=? AND step=?""",
            (status, json.dumps(payload or {}, ensure_ascii=False), method, error[:500],
             db.now_iso() if status in ("done", "failed", "skipped") else None,
             project_id, step),
        )
        conn.commit()


def _mark_running(project_id: int, step: int, path=None) -> None:
    with db.session(path) as conn:
        conn.execute("UPDATE research_stages SET status='running', started_at=?, error=NULL "
                     "WHERE project_id=? AND step=?", (db.now_iso(), project_id, step))
        conn.commit()


def _update_project(project_id: int, path=None, **fields) -> None:
    allowed = {"status", "paper_id", "publication_id", "quality_json", "question", "period",
               "geography", "depth", "topic"}
    sets, values = [], []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key}=?")
            values.append(json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value)
    if not sets:
        return
    sets.append("updated_at=?")
    values.extend([db.now_iso(), project_id])
    with db.session(path) as conn:
        conn.execute(f"UPDATE research_projects SET {', '.join(sets)} WHERE id=?", values)
        conn.commit()


def add_evidence(project_id: int, rows: list[dict], path=None) -> int:
    if not rows:
        return 0
    with db.session(path) as conn:
        for row in rows:
            conn.execute(
                """INSERT INTO research_evidence(project_id, claim, claim_type, source, source_url,
                   publication_date, reference_period, method, section, status, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (project_id, row.get("claim", "")[:1000], row.get("claim_type"),
                 row.get("source"), row.get("source_url"), row.get("publication_date"),
                 row.get("reference_period"), row.get("method"), row.get("section"),
                 row.get("status"), db.now_iso()),
            )
        conn.commit()
    return len(rows)


def evidence(project_id: int, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM research_evidence WHERE project_id=? ORDER BY id",
                            (project_id,)).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------ pemilihan data
_COUNTRY_BY_LABEL = {value.lower(): code for code, value in econ.COUNTRIES.items()}
_COUNTRY_BY_LABEL.update({code.lower(): code for code in econ.COUNTRIES})


def resolve_geography(text: str) -> str:
    """Ubah label geografi pengguna menjadi kode negara IERP/World Bank."""
    cleaned = (text or "").strip().lower()
    if not cleaned or cleaned in ("global", "dunia"):
        return "WLD"
    for label, code in _COUNTRY_BY_LABEL.items():
        if label and (label in cleaned or cleaned in label):
            return code
    return "WLD"


def select_indicator_codes(ctx: dict, path=None, limit: int = 6) -> list[str]:
    code = resolve_geography(ctx.get("geography", ""))
    keywords = set(re.findall(r"[a-z]{4,}", f"{ctx.get('topic', '')} {ctx.get('question', '')}".lower()))
    with db.session(path) as conn:
        rows = conn.execute(
            "SELECT i.code, i.name, i.country, count(o.value) obs FROM economic_indicators i "
            "LEFT JOIN indicator_observations o ON o.indicator_id=i.id AND o.value IS NOT NULL "
            "GROUP BY i.id HAVING obs >= 3 ORDER BY i.code").fetchall()
    candidates = [dict(r) for r in rows]
    country_name = econ.COUNTRIES.get(code, "Dunia")
    local = [c for c in candidates if c["country"] == country_name]
    scored = sorted(local, key=lambda c: -len(keywords & set(re.findall(r"[a-z]{4,}", c["name"].lower()))))
    chosen = [c["code"] for c in scored[:limit]]
    if not chosen:
        chosen = [c["code"] for c in candidates[:limit]]
    return chosen


def _ctx(project_id: int, path=None) -> dict:
    record = project(project_id, path=path) or {}
    stored = {}
    for item in stages(project_id, path=path):
        if item["status"] == "done":
            stored[item["step"]] = item["payload_data"]
    return {
        "project_id": project_id,
        "topic": record.get("topic", ""), "question": record.get("question", ""),
        "geography": record.get("geography", ""), "period": record.get("period", ""),
        "depth": record.get("depth", "standard"), "mode": record.get("mode", MODE_DEEP),
        "questions": stored.get(1, {}).get("architect", stored.get(2, {})),
        "scope": stored.get(3, {}),
        "literature": stored.get(4, {}),
        "data": stored.get(5, {}),
        "verified": stored.get(6, {}),
        "history": stored.get(7, {}),
        "mechanism": stored.get(8, {}),
        "quant": stored.get(9, {}),
        "critical": stored.get(10, {}),
        "synthesis": stored.get(11, {}),
        "limitations": stored.get(12, {}),
        "indicator_codes": stored.get(5, {}).get("indicator_codes") or stored.get(3, {}).get("indicator_codes", []),
    }


# ------------------------------------------------------------------ eksekusi
def run_step(project_id: int, step: int, use_ai: bool = True, path=None) -> dict:
    record = project(project_id, path=path)
    if not record:
        raise ValueError(f"Proyek riset id {project_id} tidak ditemukan")
    ctx = _ctx(project_id, path=path)
    _mark_running(project_id, step, path=path)
    try:
        payload, method = _dispatch(step, ctx, use_ai=use_ai, path=path)
    except Exception as exc:  # noqa: BLE001 - kegagalan tahap tidak menghapus progres
        _save_stage(project_id, step, "failed", {}, "", f"{type(exc).__name__}: {exc}", path=path)
        _update_project(project_id, path=path, status="terhenti")
        return {"step": step, "status": "failed", "error": f"{type(exc).__name__}: {exc}"}
    if step == 14 and not payload.get("publication_id"):
        _save_stage(project_id, step, "skipped", payload, method,
                    payload.get("reason", "Publication Studio dilewati"), path=path)
    else:
        _save_stage(project_id, step, "done", payload, method, path=path)
    if step == 13 and payload.get("paper_id"):
        _update_project(project_id, path=path, paper_id=int(payload["paper_id"]), status="makalah")
    if step == 14 and payload.get("publication_id"):
        _update_project(project_id, path=path, publication_id=int(payload["publication_id"]))
    return {"step": step, "name": STEP_NAMES.get(step, ""), "status": "done", "method": method}


def _dispatch(step: int, ctx: dict, use_ai: bool, path=None) -> tuple[dict, str]:
    if step == 1:
        architect = agents.research_question_architect(ctx, use_ai=use_ai, path=path)
        return {"architect": architect}, architect.get("method", "")
    if step == 2:
        architect = ctx.get("questions") or agents.research_question_architect(ctx, use_ai=False)
        return {"questions": architect.get("questions", []),
                "hypotheses": architect.get("hypotheses", []),
                "what_would_be_needed": architect.get("what_would_be_needed", [])}, \
               architect.get("method", "template")
    if step == 3:
        codes = select_indicator_codes(ctx, path=path)
        return {
            "geography": ctx.get("geography") or "Dunia",
            "country_code": resolve_geography(ctx.get("geography", "")),
            "period": ctx.get("period") or "seluruh periode yang tersedia pada basis data",
            "indicator_codes": codes,
            "definitions": [
                "Nilai disimpan apa adanya dari penyedia data; tidak ada interpolasi.",
                "Satuan dan frekuensi mengikuti metadata indikator.",
                "Perbandingan lintas negara hanya dilakukan pada indikator dengan definisi sebanding.",
            ],
        }, "pemilihan variabel deterministik dari basis data"
    if step == 4:
        literature = agents.literature_analyst(ctx, use_ai=use_ai, path=path)
        return literature, literature.get("method", "")
    if step == 5:
        data = agents.data_investigator({**ctx, "indicator_codes": ctx.get("indicator_codes", [])},
                                        path=path)
        data["indicator_codes"] = ctx.get("indicator_codes", [])
        return data, data.get("method", "")
    if step == 6:
        claims = verification.claims_from_indicators(
            [{"name": d["name"], "country": d["country"],
              "value": d["series"][-1]["value"] if d.get("series") else None,
              "unit": d["unit"], "obs_date": d["last_period"], "provider": d["provider"],
              "source_url": d["source_url"]}
             for d in ctx.get("data", {}).get("dataset", []) if d.get("series")])
        summary = verification.summary(claims)
        return {"claims": claims, "summary": summary,
                "statuses": verification.STATUS_LABELS,
                "note": "Verifikasi memakai mesin IERP: nilai harus cocok numerik dengan rekaman sumber."}, \
               "mesin verifikasi IERP"
    if step == 7:
        history = []
        for dataset in ctx.get("data", {}).get("dataset", []):
            if len(dataset.get("series", [])) < 3:
                continue
            summary = quant.describe(dataset["series"])
            history.append({
                "name": dataset["name"], "country": dataset["country"], "unit": dataset["unit"],
                "summary": summary, "turning_points": quant.turning_points(dataset["series"]),
                "provider": dataset["provider"], "source_url": dataset["source_url"],
            })
        return {"history": history}, "statistik historis deterministik"
    if step == 8:
        mechanism = agents.mechanism_analyst(ctx, use_ai=use_ai, path=path)
        return mechanism, mechanism.get("method", "")
    if step == 9:
        result = agents.quantitative_analyst(ctx, path=path)
        return result, result.get("method", "")
    if step == 10:
        critical = agents.critical_analyst(ctx, use_ai=use_ai, path=path)
        return critical, critical.get("method", "")
    if step == 11:
        synthesis = agents.synthesis_writer(ctx, use_ai=use_ai, path=path)
        return synthesis, synthesis.get("method", "")
    if step == 12:
        return {"limitations": _limitations(ctx)}, "daftar keterbatasan deterministik"
    if step == 13:
        return _build_paper(project_id=ctx["project_id"], ctx=ctx, path=path)
    if step == 14:
        return _send_to_publication(ctx, path=path)
    raise ValueError(f"Tahap {step} tidak dikenal")


def run(project_id: int, use_ai: bool = True, steps: list[int] | None = None,
        path=None, stop_before: int | None = None) -> dict:
    """Jalankan (atau lanjutkan) seluruh tahap yang belum selesai."""
    existing = {s["step"]: s for s in stages(project_id, path=path)}
    targets = steps or [num for num, _, _ in STEPS]
    completed, failed = [], []
    for num in targets:
        if stop_before and num >= stop_before:
            break
        current = existing.get(num)
        if current and current["status"] == "done":
            completed.append(num)
            continue
        result = run_step(project_id, num, use_ai=use_ai, path=path)
        if result["status"] == "failed":
            failed.append(num)
            break
        completed.append(num)
        existing = {s["step"]: s for s in stages(project_id, path=path)}
    if not failed:
        _update_project(project_id, path=path,
                        status="selesai" if len(completed) >= len(STEPS) else "berjalan")
    return {"project_id": project_id, "completed": completed, "failed": failed,
            "stages": stages(project_id, path=path)}


def _limitations(ctx: dict) -> list[str]:
    data = ctx.get("data", {})
    quant_ctx = ctx.get("quant", {})
    items = [
        "[KETERBATASAN] Analisis bersifat deskriptif; tidak ada strategi identifikasi kausal.",
        f"[KETERBATASAN] Cakupan data: {data.get('indicator_count', 0)} indikator, "
        f"{data.get('total_observations', 0)} observasi tersimpan.",
        "[KETERBATASAN] Data tahunan membatasi jumlah observasi dan kekuatan uji statistik.",
        "[KETERBATASAN] Revisi data resmi dapat mengubah besaran angka tanpa mengubah arah umum.",
        "[KETERBATASAN] Literatur akademik tidak diunduh otomatis; klaim teoretis tidak disitasi "
        "sebagai paper tertentu.",
    ]
    if data.get("gaps"):
        items.append("[KETERBATASAN] Indikator dengan observasi minim: " + ", ".join(data["gaps"][:6]))
    if quant_ctx.get("relations"):
        items.append("[KETERBATASAN] Korelasi yang dilaporkan tidak boleh ditafsirkan sebagai sebab-akibat.")
    if ctx.get("verified", {}).get("summary"):
        summary = ctx["verified"]["summary"]
        items.append(
            f"[KETERBATASAN] Verifikasi mesin: {summary.get('VERIFIED', 0)} klaim cocok, "
            f"{summary.get('UNVERIFIED', 0)} belum, {summary.get('SOURCE_UNAVAILABLE', 0)} sumber tidak tersedia.")
    return items


# ------------------------------------------------------------ penyusunan makalah
def _fmt(value) -> str:
    if isinstance(value, float):
        return f"{value:,.4f}".rstrip("0").rstrip(".").replace(",", ".")
    return str(value)


def _build_paper(project_id: int, ctx: dict, path=None) -> tuple[dict, str]:
    data = ctx.get("data", {})
    quant_ctx = ctx.get("quant", {})
    history = ctx.get("history", {}).get("history", [])
    project_record = project(project_id, path=path) or {}
    topic = project_record.get("topic", "Topik ekonomi")
    title = f"Riset Mendalam: {topic}" if len(topic) < 90 else topic[:90]
    architect = ctx.get("questions") or {}
    synthesis = ctx.get("synthesis") or {}
    critical = ctx.get("critical") or {}
    mechanism = ctx.get("mechanism") or {}
    literature = ctx.get("literature") or {}

    abstract = synthesis.get("abstract") or (
        f"Riset ini menganalisis {topic} untuk {project_record.get('geography') or 'Dunia'} "
        f"dengan data tersimpan pada basis data IERP. Metode bersifat deskriptif dan transparan "
        "terhadap keterbatasannya.")
    abstract += (" Dokumen memuat pertanyaan riset, hipotesis, bukti data, analisis mekanisme, "
                 "penjelasan alternatif, dan peringatan kualitas.")

    sections: list[tuple[str, str]] = []

    def add(title_text: str, body: str) -> None:
        if body and body.strip():
            sections.append((title_text, body.strip()))

    add("Abstrak", abstract)
    exec_lines = [f"- [DATA] Topik: {topic}.",
                  f"- [DATA] Cakupan: {data.get('indicator_count', 0)} indikator, "
                  f"{data.get('total_observations', 0)} observasi."]
    if synthesis.get("conclusion"):
        exec_lines += [f"- {item}" for item in synthesis["conclusion"][:3]]
    add("Ringkasan Eksekutif", "\n".join(exec_lines))

    add("Masalah Penelitian", architect.get("problem", ""))
    if architect.get("questions"):
        add("Pertanyaan Penelitian", "\n".join(
            f"{idx}. {q}" for idx, q in enumerate(architect["questions"], start=1)))
    if architect.get("hypotheses"):
        lines = []
        for hyp in architect["hypotheses"]:
            lines.append(f"**{hyp.get('id', 'H')}.** {hyp.get('statement', '')}")
            if hyp.get("support"):
                lines.append(f"- Didukung bila: {hyp['support']}")
            if hyp.get("reject"):
                lines.append(f"- Ditolak bila: {hyp['reject']}")
        add("Hipotesis", "\n".join(lines))

    scope = ctx.get("scope", {})
    add("Ruang Lingkup dan Definisi", "\n".join(
        [f"- Geografi: {scope.get('geography', '-')} (kode {scope.get('country_code', '-')}).",
         f"- Periode: {scope.get('period', '-')}.",
         f"- Variabel: {len(scope.get('indicator_codes', []))} indikator terpilih."]
        + [f"- {item}" for item in scope.get("definitions", [])]))

    lit_lines = []
    if literature.get("schools"):
        for school in literature["schools"]:
            lit_lines.append(f"- **{school['name']}** — {school['core_argument']} "
                             f"Implikasi: {school['implication']}")
    if literature.get("debates"):
        lit_lines += ["", "**Perdebatan yang tercatat:**"] + [f"- {d}" for d in literature["debates"]]
    if literature.get("gaps"):
        lit_lines += ["", "**Celah riset:**"] + [f"- {g}" for g in literature["gaps"]]
    portals = literature.get("portals", [])
    if portals:
        lit_lines += ["", "**Portal sumber otoritatif yang tersedia:**"] + [
            f"- {p['name']} ({p['type']}) — {p['url']}" for p in portals]
    if literature.get("disclosure"):
        lit_lines += ["", f"[KETERBATASAN] {literature['disclosure']}"]
    add("Kajian Literatur dan Kerangka Teoretis", "\n".join(lit_lines))

    data_lines = ["| Indikator | Wilayah | Satuan | Frekuensi | Observasi | Periode | Penyedia |",
                  "|---|---|---|---|---|---|---|"]
    for item in data.get("dataset", []):
        data_lines.append(
            f"| {item['name']} | {item['country']} | {item['unit']} | {item['frequency']} | "
            f"{item['observations']} | {item['first_period']}–{item['last_period']} | {item['provider']} |")
    if data.get("notes"):
        data_lines += [""] + [f"- {note}" for note in data["notes"]]
    claims = ctx.get("verified", {}).get("claims", [])
    if claims:
        data_lines += ["", "**Tabel verifikasi data (mesin verifikasi IERP):**", "",
                       verification.render_table_markdown(claims)]
    add("Data dan Sumber", "\n".join(data_lines))

    add("Metodologi", "\n".join([
        "- Data diambil dari tabel `indicator_observations` tanpa interpolasi.",
        "- Perhitungan (pertumbuhan, rata-rata bergerak, korelasi, OLS) dijalankan Python secara deterministik.",
        "- Verifikasi nilai dilakukan mesin verifikasi terhadap rekaman sumber primer.",
        "- Model bahasa hanya dipakai untuk penalaran dan penulisan, tidak untuk menghitung angka.",
        f"- Mode riset: {project_record.get('mode', MODE_DEEP)} · kedalaman: {project_record.get('depth', 'standard')}.",
    ]))

    if history:
        hist_lines = []
        for item in history[:8]:
            summary = item.get("summary", {})
            if not summary.get("count"):
                continue
            hist_lines.append(
                f"- **{item['name']}** ({item['country']}, {item['unit']}): {summary['count']} observasi "
                f"{summary['first_period']}–{summary['last_period']}; awal {summary['first']}, "
                f"akhir {summary['last']}, rata-rata {summary['mean']}, rentang "
                f"{summary['min']['value']}–{summary['max']['value']}.")
            for point in item.get("turning_points", [])[:3]:
                hist_lines.append(f"  - Titik balik: {point['type']} pada {point['period']} "
                                  f"({point['value']}).")
        add("Konteks Historis dan Perubahan Struktural", "\n".join(hist_lines))

    findings = []
    for item in quant_ctx.get("results", [])[:8]:
        summary = item.get("summary", {})
        if not summary.get("count"):
            continue
        findings.append(
            f"**[DATA] {item['name']} ({item['country']})** — {summary['count']} observasi "
            f"{summary['first_period']}–{summary['last_period']}, satuan {item['unit']}. "
            f"Nilai berubah dari {_fmt(summary['first'])} ke {_fmt(summary['last'])} "
            f"(perubahan {_fmt(summary['change_last_minus_first'])}; "
            f"rata-rata {_fmt(summary['mean'])}; simpangan baku {_fmt(summary['stdev'])}).")
        if item.get("growth"):
            last = item["growth"][-1]
            findings.append(f"- Perubahan terakhir ({last['period']}): {_fmt(last['value'])}%.")
    add("Temuan Empiris", "\n".join(findings))

    if mechanism.get("channels"):
        mech_lines = ["| Saluran | Mekanisme | Jeda waktu | Bukti | Keyakinan |", "|---|---|---|---|---|"]
        for channel in mechanism["channels"]:
            mech_lines.append(
                f"| {channel['channel']} | {channel['mechanism']} | {channel['lag']} | "
                f"{channel['evidence']} | {channel['confidence']} |")
        mech_lines += ["", "[INTERPRETASI] Saluran di atas adalah kerangka penalaran; hanya sebagian "
                            "yang dapat diuji dengan data proyek ini."]
        add("Analisis Mekanisme Ekonomi", "\n".join(mech_lines))

    relations = quant_ctx.get("relations", [])
    if relations:
        rel_lines = ["| Variabel A | Variabel B | Wilayah | Korelasi (r) | n | R² regresi | Catatan |",
                     "|---|---|---|---|---|---|---|"]
        for rel in relations:
            corr = rel.get("correlation", {})
            reg = rel.get("regression", {})
            rel_lines.append(
                f"| {rel['left']} | {rel['right']} | {rel['country']} | {corr.get('r')} | "
                f"{corr.get('n')} | {reg.get('r2')} | Korelasi bukan kausalitas |")
        rel_lines += [""] + [f"- [KETERBATASAN] {c}" for c in quant_ctx.get("caveats", [])]
        add("Analisis Komparatif dan Hubungan Antarvariabel", "\n".join(rel_lines))

    crit_lines = []
    for label, key in (("Kontra-argumen", "challenges"),
                       ("Penjelasan alternatif", "alternative_explanations"),
                       ("Variabel yang terlewat", "omitted_variables"),
                       ("Kelemahan desain", "design_weaknesses"),
                       ("Bukti yang akan mengubah kesimpulan", "what_would_change_conclusion")):
        items = critical.get(key) or []
        if items:
            crit_lines += [f"**{label}:**"] + [f"- {item}" for item in items] + [""]
    add("Penjelasan Alternatif dan Kritik", "\n".join(crit_lines))

    discussion = list(synthesis.get("discussion", []))
    assessment = synthesis.get("hypothesis_assessment", [])
    if assessment:
        discussion += ["", "**Evaluasi hipotesis:**"]
        discussion += [f"- {item.get('id')}: {item.get('verdict')} — {item.get('reason')}"
                       for item in assessment]
    add("Diskusi", "\n".join(discussion))
    if synthesis.get("implications"):
        add("Implikasi", "\n".join(f"- {item}" for item in synthesis["implications"]))
    limitations = ctx.get("limitations", {}).get("limitations") or _limitations(ctx)
    add("Keterbatasan dan Ketidakpastian", "\n".join(f"- {item}" for item in limitations))
    if synthesis.get("conclusion"):
        add("Kesimpulan", "\n".join(f"- {item}" for item in synthesis["conclusion"]))

    reference_lines = []
    for portal in literature.get("portals", [])[:8]:
        reference_lines.append(f"- {portal['name']}. *Portal resmi*. {portal['url']}")
    for item in data.get("dataset", [])[:8]:
        if item.get("source_url"):
            reference_lines.append(
                f"- {item['provider']}. *{item['name']}* ({item['country']}). {item['source_url']}")
    if claims:
        for url in sorted({c.get("source_url") for c in claims if c.get("source_url")})[:8]:
            reference_lines.append(f"- Rilis primer terverifikasi. {url}")
    if reference_lines:
        add("Referensi", "\n".join(reference_lines))

    evidence_list = evidence(project_id, path=path)
    if evidence_list:
        rows = ["| Klaim | Jenis | Sumber | Periode | Metode |", "|---|---|---|---|---|"]
        for item in evidence_list[:40]:
            rows.append(f"| {item['claim'][:150]} | {item.get('claim_type')} | "
                        f"{item.get('source') or '-'} | {item.get('reference_period') or '-'} | "
                        f"{item.get('method') or '-'} |")
        add("Lampiran: Jejak Bukti", "\n".join(rows))

    # Nomor bagian diberikan setelah bagian yang kosong dibuang.
    body = []
    for idx, (section_title, content) in enumerate(sections, start=1):
        body.append(f"## {idx}. {section_title}\n{content}")
    markdown = f"# {title}\n\n" + "\n\n".join(body) + "\n"

    v_summary = verification.summary(claims) if claims else {}
    warnings = []
    if v_summary:
        warnings.append(
            f"Verifikasi mesin: {v_summary.get('VERIFIED', 0)}/{v_summary.get('total', 0)} klaim cocok "
            "secara numerik; tinjauan manusia tetap diperlukan.")
        if v_summary.get(verification.UNVERIFIED):
            warnings.append(f"{v_summary[verification.UNVERIFIED]} klaim belum terverifikasi.")
        if v_summary.get(verification.SOURCE_UNAVAILABLE):
            warnings.append(f"{v_summary[verification.SOURCE_UNAVAILABLE]} klaim bersumber pada halaman "
                            "yang tidak dapat diakses.")
    else:
        warnings.append("Belum ada klaim terverifikasi; angka wajib diperiksa manual.")
    warnings.append("Riset ini tidak menggunakan strategi identifikasi kausal; kesimpulan bersifat asosiatif.")
    markdown += "\n" + reports.human_review_checklist(v_summary or None)

    provider = "deep-research"
    model = ", ".join(sorted({s.get("provider") or "deterministik"
                              for s in [ctx.get("synthesis", {}), ctx.get("mechanism", {})]
                              if s.get("used_ai")})) or "deterministik"
    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO research_papers(title, news_ids, category, provider, model, content_md,
               status, verification, warnings, evidence, file_path, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (title, "", project_record.get("geography") or "Global", provider, model, markdown,
             "draft", verification_text(v_summary), json.dumps(warnings, ensure_ascii=False),
             json.dumps({"mode": project_record.get("mode"), "project_id": project_id,
                         "stages_completed": len([s for s in stages(project_id, path=path)
                                                  if s["status"] == "done"])}, ensure_ascii=False),
             None, db.now_iso(), db.now_iso()),
        )
        paper_id = int(cursor.lastrowid)
        conn.commit()
    slug = f"deep-{reports.slugify(title, 50)}-{paper_id}"
    file_path = reports.save_markdown(config.PAPER_DIR, slug, markdown)
    with db.session(path) as conn:
        conn.execute("UPDATE research_papers SET file_path=? WHERE id=?",
                     (reports.relative_path(file_path), paper_id))
        conn.commit()
    if claims:
        verification.save_claims(paper_id, claims, path=path)
    add_evidence(project_id, agents.evidence_rows(project_id, ctx), path=path)
    quality = evaluate_quality(project_id, path=path)
    _update_project(project_id, path=path, paper_id=paper_id, quality_json=quality)
    return ({"paper_id": paper_id, "title": title, "path": str(file_path),
             "sections": len(sections), "claims": v_summary, "warnings": warnings,
             "quality": quality}, "penyusunan makalah deterministik dengan narasi AI bila tersedia")


def verification_text(summary: dict) -> str:
    if not summary:
        return "belum diverifikasi"
    return (f"{summary.get('VERIFIED', 0)}/{summary.get('total', 0)} klaim cocok numerik dengan sumber "
            "primer (mesin verifikasi IERP); riset mendalam; tinjauan manusia diperlukan")


def _send_to_publication(ctx: dict, path=None) -> tuple[dict, str]:
    from ierp.publication import service

    paper_id = ctx.get("project_id") and (project(ctx["project_id"], path=path) or {}).get("paper_id")
    if not paper_id:
        return {"publication_id": None, "reason": "Makalah belum dibuat (tahap 13 belum selesai)."}, "dilewati"
    try:
        result = service.create_publication(int(paper_id), theme="institutional", use_ai=False,
                                            path=path)
        return {"publication_id": result["id"], "theme": result["theme"],
                "files": result["files"], "quality_blocking": result["quality"]["blocking"]}, \
               "Publication Studio (tema institutional, non-AI)"
    except Exception as exc:  # noqa: BLE001
        return {"publication_id": None,
                "reason": f"Publication Studio gagal: {type(exc).__name__}: {exc}"}, "gagal"


# -------------------------------------------------------------- laporan kualitas
def evaluate_quality(project_id: int, path=None) -> dict:
    """Laporan kualitas riset: kekuatan, kelemahan, bukti yang hilang, saran."""
    record = project(project_id, path=path) or {}
    ctx = _ctx(project_id, path=path)
    stage_rows = stages(project_id, path=path)
    done = [s for s in stage_rows if s["status"] == "done"]
    rows = evidence(project_id, path=path)
    architect = ctx.get("questions") or {}
    data = ctx.get("data", {})
    quant_ctx = ctx.get("quant", {})
    critical = ctx.get("critical", {})
    claims = ctx.get("verified", {}).get("claims", [])

    specificity = len((record.get("question") or "").split())
    evidence_types = {r.get("claim_type") for r in rows}
    strengths, weaknesses, missing = [], [], []

    if specificity >= 8:
        strengths.append(f"Pertanyaan riset spesifik ({specificity} kata) dan dapat ditelusuri.")
    else:
        weaknesses.append("Pertanyaan riset masih pendek; pertimbangkan fokus yang lebih tajam.")
    if architect.get("hypotheses"):
        strengths.append(f"{len(architect['hypotheses'])} hipotesis dengan kriteria dukungan/penolakan.")
    else:
        weaknesses.append("Belum ada hipotesis eksplisit.")
    if data.get("indicator_count"):
        strengths.append(f"{data['indicator_count']} indikator dan {data.get('total_observations', 0)} "
                         "observasi tersimpan dengan sumber tercatat.")
    else:
        missing.append("Data indikator belum tersedia untuk topik ini.")
    if claims:
        verified = sum(1 for c in claims if c.get("status") == verification.VERIFIED)
        strengths.append(f"{verified}/{len(claims)} klaim cocok numerik dengan sumber primer.")
        if verified < len(claims):
            weaknesses.append(f"{len(claims) - verified} klaim belum cocok penuh dengan sumber.")
    else:
        missing.append("Tabel verifikasi klaim kosong.")
    if quant_ctx.get("results"):
        strengths.append("Analisis kuantitatif dihitung deterministik (dapat direproduksi).")
    else:
        missing.append("Tidak ada indikator dengan observasi cukup untuk analisis kuantitatif.")
    if critical.get("alternative_explanations"):
        strengths.append(f"{len(critical['alternative_explanations'])} penjelasan alternatif dipertimbangkan.")
    else:
        weaknesses.append("Penjelasan alternatif belum disusun.")
    if not any(r.get("claim_type") == "verified_fact" for r in rows):
        missing.append("Belum ada klaim bertipe verified_fact pada jejak bukti.")
    if len(done) < len(STEPS):
        weaknesses.append(f"{len(STEPS) - len(done)} tahap riset belum selesai.")

    report = {
        "project_id": project_id,
        "stages_done": len(done), "stages_total": len(STEPS),
        "evidence_rows": len(rows),
        "claim_types": sorted(t for t in evidence_types if t),
        "dimensions": {
            "spesifisitas_pertanyaan": "kuat" if specificity >= 8 else "perlu diperbaiki",
            "keterandalan_sumber": "kuat" if data.get("indicator_count") else "lemah",
            "cakupan_bukti": f"{len(rows)} baris bukti",
            "integritas_data": f"{len(claims)} klaim diverifikasi mesin",
            "kesesuaian_metode": "deskriptif" if quant_ctx.get("results") else "belum dinilai",
            "kedalaman_analitis": f"{len(quant_ctx.get('results', []))} indikator dianalisis",
            "penjelasan_alternatif": f"{len(critical.get('alternative_explanations', []))} alternatif",
            "konsistensi_logis": "dievaluasi pada tahap sintesis" if ctx.get("synthesis") else "belum",
            "reproduksibilitas": "perhitungan Python deterministik",
            "kualitas_sitasi": f"{len({d.get('source_url') for d in data.get('dataset', []) if d.get('source_url')})} URL primer",
        },
        "strengths": strengths,
        "weaknesses": weaknesses,
        "missing_evidence": missing,
        "method_concerns": quant_ctx.get("caveats", []),
        "recommendations": [
            "Tinjau laporan ini bersama tabel verifikasi sebelum publikasi.",
            "Tambahkan data frekuensi lebih tinggi bila ingin menguji dinamika jangka pendek.",
            "Jangan menaikkan klaim asosiatif menjadi klaim kausal tanpa strategi identifikasi.",
        ],
        "note": ("Skor numerik tidak dipakai sebagai bukti validitas ilmiah; laporan ini adalah "
                 "daftar periksa, bukan sertifikasi."),
        "evaluated_at": db.now_iso(),
    }
    _update_project(project_id, path=path, quality_json=report)
    return report


def status(project_id: int, path=None) -> dict:
    record = project(project_id, path=path) or {}
    rows = stages(project_id, path=path)
    done = [r["step"] for r in rows if r["status"] == "done"]
    failed = [r["step"] for r in rows if r["status"] == "failed"]
    current = next((r for r in rows if r["status"] in ("pending", "running", "failed")), None)
    return {
        "project": record, "stages": rows, "completed": done, "failed": failed,
        "progress": round(len(done) / len(STEPS) * 100),
        "next_step": current["step"] if current else None,
        "next_name": current["name"] if current else "selesai",
    }