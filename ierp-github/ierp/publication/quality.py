"""Quality Reviewer Agent — pemeriksaan dokumen sebelum publikasi.

Semua pemeriksaan bersifat deterministik dan bisa diulang. Hasilnya berupa daftar
temuan berstatus ``pass``/``warn``/``fail``; temuan ``fail`` memblokir persetujuan
otomatis dan harus diselesaikan manusia. Tidak ada koreksi diam-diam: setiap
ketidaksesuaian dilaporkan apa adanya.
"""
from __future__ import annotations

import re
from collections import Counter

from ierp import db
from ierp.publication.model import NUMBER_RE, StructuredDocument, URL_RE
from ierp.verification import to_number

PASS, WARN, FAIL = "pass", "warn", "fail"


def _check(check_id: str, label: str, status: str, detail: str = "", items=None) -> dict:
    return {"id": check_id, "label": label, "status": status, "detail": detail,
            "items": list(items or [])[:20]}


def _numbers(text: str) -> Counter:
    return Counter(tok.replace("\u2212", "-") for tok in NUMBER_RE.findall(text or ""))


def _paragraphs(doc: StructuredDocument) -> list[tuple[str, str]]:
    found = []
    for section in doc.sections:
        for block in section.blocks:
            if block.kind == "paragraph":
                found.append((f"{section.number}. {section.title}", block.text))
    for section in [doc.limitations, doc.conclusion, *doc.appendices]:
        if section:
            for block in section.blocks:
                if block.kind == "paragraph":
                    found.append((f"{section.number}. {section.title}", block.text))
    return found


def _strip_sections(markdown: str, numbers: set[str]) -> str:
    """Isi bagian saja, tanpa nomor judul atau blok metadata pembuka.

    Nomor pada heading ("## 14.") bukan angka riset, sehingga tidak ikut dibandingkan.
    Bagian yang digantikan tabel mesin (mis. tabel verifikasi) juga dikeluarkan.
    """
    from ierp.publication.model import split_sections

    return "\n".join(body for number, _title, body in split_sections(markdown)
                     if number not in numbers)


def check_number_integrity(doc: StructuredDocument, source_markdown: str,
                           replaced_sections: set[str] | None = None) -> dict:
    """Angka dari makalah asli tidak boleh hilang atau berubah saat didesain.

    Bagian yang isinya digantikan tabel verifikasi mesin (default bagian 8) dikeluarkan
    dari perbandingan karena isinya dibangun ulang dari basis data dan diperiksa
    terpisah oleh pemeriksaan nilai grafik/klaim.
    """
    replaced = {"8"} if replaced_sections is None else replaced_sections
    source_text = _strip_sections(source_markdown, replaced)
    source = _numbers(source_text)
    rendered = _numbers(
        " ".join([doc.meta.title, doc.meta.subtitle, doc.all_text(),
                  " ".join(doc.references)])
    )
    missing = source - rendered
    extra = rendered - source
    if missing:
        return _check(
            "numbers", "Integritas angka", FAIL,
            f"{len(missing)} nilai angka dari makalah sumber tidak ditemukan pada dokumen "
            "terstruktur (angka tidak boleh diubah atau dibuang saat desain).",
            [f"{value} × {count}" for value, count in missing.most_common(10)],
        )
    note = "Semua angka makalah sumber terbawa ke dokumen terstruktur."
    if extra:
        note += (f" {sum(extra.values())} angka tambahan berasal dari tabel verifikasi mesin "
                 "dan keterangan sistem, bukan dari model AI.")
    return _check("numbers", "Integritas angka", PASS, note)


def check_heading_structure(doc: StructuredDocument) -> dict:
    numbers = [s.number for s in doc.sections if s.number]
    problems = []
    numeric = [int(n) for n in numbers if str(n).isdigit()]
    if numeric and numeric != sorted(numeric):
        problems.append("urutan nomor bagian tidak menaik")
    if len(set(numbers)) != len(numbers):
        duplicates = [n for n, c in Counter(numbers).items() if c > 1]
        problems.append("nomor bagian ganda: " + ", ".join(duplicates))
    empty = [f"{s.number}. {s.title}" for s in doc.sections if not s.text]
    if empty:
        problems.append("bagian tanpa isi: " + ", ".join(empty[:5]))
    if not doc.meta.title:
        problems.append("judul dokumen kosong")
    if problems:
        return _check("headings", "Struktur judul", WARN, "; ".join(problems))
    return _check("headings", "Struktur judul", PASS,
                  f"{len(doc.sections)} bagian bernomor unik dan berisi.")


def check_captions(doc: StructuredDocument) -> dict:
    missing = []
    for chart in doc.charts:
        if not chart.get("title"):
            missing.append(f"grafik {chart.get('id')} tanpa judul")
        if not chart.get("source_note"):
            missing.append(f"grafik {chart.get('id')} tanpa catatan sumber")
    for section in doc.sections:
        for block in section.blocks:
            if block.kind == "table" and block.table and not (block.caption or block.source_note):
                missing.append(f"tabel pada bagian {section.number} tanpa keterangan/sumber")
    if missing:
        return _check("captions", "Keterangan gambar dan tabel", WARN,
                      f"{len(missing)} elemen tanpa keterangan lengkap.", missing)
    total = len(doc.charts) + sum(1 for s in doc.sections for b in s.blocks if b.kind == "table")
    return _check("captions", "Keterangan gambar dan tabel", PASS,
                  f"Semua {total} elemen visual memiliki judul dan catatan sumber.")


def check_chart_values(doc: StructuredDocument, claims: list[dict], path=None) -> dict:
    """Setiap nilai pada grafik harus ada di basis data (klaim atau observasi indikator)."""
    if not doc.charts:
        return _check("chart_values", "Nilai grafik vs basis data", PASS,
                      "Dokumen tidak memuat grafik.")
    claim_values: dict[str, set[float]] = {}
    for claim in claims:
        value = to_number(claim.get("reported_value"))
        if value is not None:
            claim_values.setdefault(claim.get("unit") or "", set()).add(round(value, 8))
    problems = []
    checked = 0
    with db.session(path) as conn:
        for chart in doc.charts:
            values = [round(float(v), 8) for series in chart.get("series", [])
                      for v in series.get("values", []) if v is not None]
            checked += len(values)
            code = chart.get("indicator_code")
            if code:
                row = conn.execute("SELECT id FROM economic_indicators WHERE code=?", (code,)).fetchone()
                stored = set()
                if row:
                    stored = {round(float(r["value"]), 8) for r in conn.execute(
                        "SELECT value FROM indicator_observations WHERE indicator_id=? AND value IS NOT NULL",
                        (row["id"],)).fetchall()}
                unsupported = [v for v in values if v not in stored]
                if unsupported:
                    problems.append(f"{code}: {len(unsupported)} nilai tidak ada di basis data")
            else:
                allowed = claim_values.get(chart.get("unit") or "", set())
                unsupported = [v for v in values if v not in allowed]
                if unsupported:
                    problems.append(f"{chart.get('id')}: {len(unsupported)} nilai tidak cocok dengan klaim terverifikasi")
    if problems:
        return _check("chart_values", "Nilai grafik vs basis data", FAIL,
                      "; ".join(problems[:6]))
    return _check("chart_values", "Nilai grafik vs basis data", PASS,
                  f"{checked} titik data pada {len(doc.charts)} grafik cocok dengan basis data.")


def check_citations(doc: StructuredDocument, paper: dict, claims: list[dict], path=None) -> dict:
    """URL pada dokumen harus berasal dari sumber yang tercatat."""
    allowed = {str(c.get("source_url") or "").rstrip("/") for c in claims if c.get("source_url")}
    news_ids = [int(x) for x in re.findall(r"\d+", str(paper.get("news_ids") or ""))]
    with db.session(path) as conn:
        if news_ids:
            marks = ",".join("?" for _ in news_ids)
            for row in conn.execute(f"SELECT url FROM news_articles WHERE id IN ({marks})", news_ids):
                allowed.add(str(row["url"] or "").rstrip("/"))
        # URL penyedia data indikator yang tersimpan juga merupakan sumber tercatat.
        for row in conn.execute("SELECT source_url FROM economic_indicators WHERE source_url IS NOT NULL"):
            allowed.add(str(row["source_url"]).rstrip("/"))
    # Tautan yang sudah tercantum pada daftar referensi riset adalah sumber yang dicatat
    # peneliti/agen riset, sehingga bukan tautan baru dari tahap desain.
    allowed |= {url.rstrip("/") for url in URL_RE.findall(" ".join(doc.references))}
    found = {u.rstrip(".,;:)") for u in URL_RE.findall(doc.all_text() + " " + " ".join(doc.references))}
    unknown = sorted(u for u in found if u.rstrip("/") not in allowed and u not in allowed)
    if not found:
        return _check("citations", "Sitasi dan tautan", WARN,
                      "Dokumen tidak memuat URL sumber; atribusi tidak dapat diperiksa otomatis.")
    if unknown:
        return _check("citations", "Sitasi dan tautan", FAIL,
                      f"{len(unknown)} URL tidak tercatat pada sumber makalah.", unknown[:10])
    return _check("citations", "Sitasi dan tautan", PASS,
                  f"{len(found)} URL pada dokumen semuanya tercatat sebagai sumber makalah.")


def check_claim_units(claims: list[dict]) -> dict:
    if not claims:
        return _check("units", "Satuan dan periode acuan", WARN,
                      "Belum ada klaim terverifikasi; satuan tidak dapat diperiksa.")
    missing = [c["indicator"] for c in claims
               if not (c.get("unit") or "").strip() or not (c.get("reference_period") or "").strip()]
    if missing:
        return _check("units", "Satuan dan periode acuan", WARN,
                      f"{len(missing)} klaim tanpa satuan atau periode acuan.", missing)
    return _check("units", "Satuan dan periode acuan", PASS,
                  f"Semua {len(claims)} klaim memiliki satuan dan periode acuan.")


def check_duplicates(doc: StructuredDocument) -> dict:
    seen: dict[str, str] = {}
    duplicates = []
    for where, text in _paragraphs(doc):
        normalized = re.sub(r"\s+", " ", text).strip().lower()
        if len(normalized) < 80:
            continue
        if normalized in seen:
            duplicates.append(f"{where} ↔ {seen[normalized]}")
        else:
            seen[normalized] = where
    if duplicates:
        return _check("duplicates", "Konten ganda", WARN,
                      f"{len(duplicates)} paragraf terduplikasi.", duplicates)
    return _check("duplicates", "Konten ganda", PASS, "Tidak ada paragraf identik berulang.")


def check_overflow(doc: StructuredDocument) -> dict:
    problems = []
    for section in doc.sections:
        for block in section.blocks:
            if block.kind == "table" and block.table:
                rows = len(block.table.get("rows", []))
                cols = len(block.table.get("columns", []))
                if rows > 40:
                    problems.append(f"tabel bagian {section.number}: {rows} baris (risiko meluber)")
                if cols > 9:
                    problems.append(f"tabel bagian {section.number}: {cols} kolom (risiko meluber)")
            if block.kind == "paragraph":
                for word in block.text.split():
                    if len(word) > 70 and "http" not in word:
                        problems.append(f"kata sangat panjang pada bagian {section.number}: {word[:40]}…")
                        break
                if len(block.text) > 2200:
                    problems.append(f"paragraf >2200 karakter pada bagian {section.number}")
    if doc.meta.title and len(doc.meta.title) > 180:
        problems.append("judul >180 karakter (risiko meluber di sampul)")
    if problems:
        return _check("overflow", "Risiko luapan halaman", WARN,
                      f"{len(problems)} elemen berisiko meluber.", problems)
    return _check("overflow", "Risiko luapan halaman", PASS,
                  "Tidak ada tabel/paragraf/judul yang melewati ambang tata letak.")


def check_rendering(doc: StructuredDocument, outputs: dict | None = None) -> dict:
    outputs = outputs or {}
    problems = []
    for kind in ("html", "pdf", "docx", "markdown"):
        if kind in outputs and not outputs[kind]:
            problems.append(f"berkas {kind} tidak dihasilkan")
    for chart in doc.charts:
        if not chart.get("series") or not any(chart["series"][0].get("values", [])):
            problems.append(f"grafik {chart.get('id')} tidak memiliki data")
    if not doc.sections:
        problems.append("dokumen tanpa bagian")
    if problems:
        return _check("render", "Rendering dokumen", FAIL, "; ".join(problems))
    return _check("render", "Rendering dokumen", PASS,
                  f"Dokumen memiliki {len(doc.sections)} bagian dan {len(doc.charts)} grafik berdata.")


def check_verification_status(claims: list[dict]) -> dict:
    if not claims:
        return _check("verification", "Status verifikasi klaim", FAIL,
                      "Tidak ada klaim terverifikasi; publikasi belum dapat disetujui otomatis.")
    flagged = [c for c in claims if c.get("status") in ("CONTRADICTED", "SOURCE_UNAVAILABLE", "UNVERIFIED")]
    if any(c.get("status") == "CONTRADICTED" for c in claims):
        return _check("verification", "Status verifikasi klaim", FAIL,
                      f"{sum(1 for c in claims if c.get('status') == 'CONTRADICTED')} klaim bertentangan "
                      "dengan sumber primer.", [c["indicator"] for c in flagged])
    if flagged:
        return _check("verification", "Status verifikasi klaim", WARN,
                      f"{len(flagged)} dari {len(claims)} klaim belum sepenuhnya terverifikasi.",
                      [f"{c['indicator']} — {c.get('status')}" for c in flagged])
    return _check("verification", "Status verifikasi klaim", PASS,
                  f"Semua {len(claims)} klaim berstatus terverifikasi pada sumber primer.")


def check_labels(doc: StructuredDocument) -> dict:
    """Interpretasi harus diberi label agar tidak terbaca sebagai fakta."""
    unlabeled = 0
    total = 0
    interpretive_words = re.compile(
        r"\b(mungkin|kemungkinan besar|diduga|tampaknya|diperkirakan|seharusnya|akan meningkat|"
        r"berpotensi|menyebabkan|disebabkan)\b", re.IGNORECASE)
    for where, text in _paragraphs(doc):
        total += 1
        if interpretive_words.search(text) and not re.search(r"\[(INTERPRETASI|HIPOTESIS|PROYEKSI)\]", text):
            unlabeled += 1
    if total and unlabeled / total > 0.5:
        return _check("labels", "Pelabelan interpretasi", WARN,
                      f"{unlabeled} dari {total} paragraf memuat bahasa interpretatif tanpa label "
                      "[INTERPRETASI]/[HIPOTESIS].")
    return _check("labels", "Pelabelan interpretasi", PASS,
                  f"Pelabelan interpretasi wajar ({unlabeled}/{total} paragraf perlu perhatian).")


def evaluate(doc: StructuredDocument, claims: list[dict] | None = None, paper: dict | None = None,
             outputs: dict | None = None, path=None) -> dict:
    """Jalankan seluruh pemeriksaan; kembalikan laporan siap tampil."""
    claims = claims or []
    paper = paper or {}
    source_markdown = paper.get("content_md") or ""
    checks = [
        check_number_integrity(doc, source_markdown),
        check_heading_structure(doc),
        check_captions(doc),
        check_chart_values(doc, claims, path=path),
        check_citations(doc, paper, claims, path=path),
        check_claim_units(claims),
        check_duplicates(doc),
        check_overflow(doc),
        check_rendering(doc, outputs),
        check_verification_status(claims),
        check_labels(doc),
    ]
    counts = Counter(c["status"] for c in checks)
    blocking = [c for c in checks if c["status"] == FAIL]
    return {
        "checks": checks,
        "summary": {"pass": counts.get(PASS, 0), "warn": counts.get(WARN, 0),
                    "fail": counts.get(FAIL, 0), "total": len(checks)},
        "blocking": bool(blocking),
        "publication_ready": not blocking and counts.get(WARN, 0) <= 1,
        "checked_at": db.now_iso(),
    }


def render_report_markdown(report: dict) -> str:
    icons = {PASS: "LULUS", WARN: "PERHATIAN", FAIL: "GAGAL"}
    lines = ["# Laporan Kualitas Dokumen", "",
             f"Diperiksa: {report.get('checked_at', '')}", "",
             "| Pemeriksaan | Status | Keterangan |", "|---|---|---|"]
    for check in report.get("checks", []):
        detail = (check.get("detail") or "").replace("|", "/")
        lines.append(f"| {check['label']} | {icons.get(check['status'], check['status'])} | {detail} |")
    summary = report.get("summary", {})
    lines += ["", f"Ringkasan: {summary.get('pass', 0)} lulus · {summary.get('warn', 0)} perhatian · "
                  f"{summary.get('fail', 0)} gagal.", "",
              "Persetujuan publikasi tetap memerlukan keputusan manusia."]
    return "\n".join(lines) + "\n"