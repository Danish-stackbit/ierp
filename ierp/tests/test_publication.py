"""Uji Publication Studio: model dokumen, tema, grafik, render, agen, kualitas, versi."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ierp import config, db, verification
from ierp.publication import agents, charts, model, quality, render, service, store, themes

PAPER_MD = """# Contoh Makalah

> **Model:** non-AI / template
> **Versi:** 2.0 — contoh metadata pembuka

## 1. Judul
Tekanan upah dan inflasi jasa di Amerika Serikat

## 2. Abstrak
Makalah ini meneliti hubungan upah dan inflasi jasa pada 2026. Laju upah tahunan 3,1 persen
dan inflasi inti 0,3 persen per bulan. [KETERBATASAN] Identifikasi kausal tidak dilakukan.

## 3. Kata Kunci
inflasi, upah, produktivitas, Amerika Serikat

## 4. Pendahuluan
[FAKTA] Rilis BLS mencatat kenaikan upah 0,4 persen. Pembahasan menghubungkan angka ini
dengan biaya per unit tenaga kerja.

### 4.1 Subbagian
- Poin pertama dengan angka 165.000.
- Poin kedua tanpa angka.

## 5. Latar Belakang dan Konteks
[KONTEKS] Inflasi jasa lebih persisten dibanding barang.

## 6. Pertanyaan Penelitian
1. Sejauh mana upah menjelaskan inflasi jasa?
2. Apakah produktivitas mengimbangi biaya tenaga kerja?

## 7. Metodologi Penelitian
Data diambil dari rilis primer. Satuan dan periode acuan dicatat.

Indikator tersimpan: inflasi 3,7 persen; pengangguran 4,1 persen.

## 8. Tabel Verifikasi Data
Tabel verifikasi dilampirkan otomatis oleh mesin verifikasi IERP.

## 9. Kerangka Ekonomi
[INTERPRETASI] Upah memengaruhi harga melalui biaya per unit.

## 10. Analisis dan Pembahasan
| Indikator | Nilai | Satuan |
|---|---|---|
| Upah per jam | 0,4 | % m/m |
| Inflasi inti | 0,3 | % m/m |

[INTERPRETASI] Angka di atas konsisten dengan tekanan biaya yang mereda.

## 11. Mekanisme Transmisi Ekonomi
[hipotesis] Saluran upah ke harga jasa bekerja dengan jeda dua kuartal.

## 12. Interpretasi Alternatif
[KETERBATASAN] Komposisi industri dapat menjelaskan sebagian perbedaan.

## 13. Potensi Implikasi Ekonomi
[PROYEKSI] Tekanan upah diperkirakan mereda bila lowongan kerja menurun.

## 14. Risiko dan Ketidakpastian
- Revisi data dapat mengubah besaran.

## 15. Keterbatasan Data
- Hanya enam rilis yang dipakai.

## 16. Kesimpulan
[INTERPRETASI] Bukti mendukung tekanan biaya yang mereda, tetapi kausalitas belum terbukti.
Angka 3,1 persen adalah nominal, bukan riil.

## 17. Referensi
- Bureau of Labor Statistics. (2026, 6 November). *Employment Situation*. https://www.bls.gov/news.release/empsit.htm
"""


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "pub.db"
    db.init_db(path=path)
    return path


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    for attr in ("ANALYSIS_DIR", "PAPER_DIR", "DAILY_DIR", "EXPORT_DIR"):
        target = tmp_path / attr.lower()
        target.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(config, attr, target)
    return tmp_path


def seed_paper(db_path, markdown=PAPER_MD, claims=True):
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO news_articles(dedupe_hash, title, url, source, source_type, category,
               region, published_at, fetched_at, description) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            ("h1", "Rilis BLS", "https://www.bls.gov/news.release/empsit.htm", "BLS", "official",
             "Labor Market", "Amerika Serikat", "2026-11-06", db.now_iso(), "contoh"),
        )
        news_id = conn.execute("SELECT last_insert_rowid() id").fetchone()["id"]
        cursor = conn.execute(
            """INSERT INTO research_papers(title, news_ids, category, provider, model, content_md,
               status, verification, warnings, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            ("Tekanan upah dan inflasi jasa di Amerika Serikat", str(news_id), "Labor Market",
             "non-AI", "template", markdown, "draft", "contoh", json.dumps(["catatan contoh"]),
             db.now_iso(), db.now_iso()),
        )
        paper_id = int(cursor.lastrowid)
        conn.commit()
    if claims:
        verification.save_claims(paper_id, [
            {
                "indicator": "Average hourly earnings, m/m", "reported_value": "+0,4", "unit": "%",
                "reference_period": "Oktober 2026", "publication_date": "2026-11-06",
                "seasonal_adjustment": "SA", "rate_status": "m/m",
                "source_url": "https://www.bls.gov/news.release/empsit.htm",
                "source_value": "0.4",
                "evidence_snippet": "average hourly earnings rose 0.4 percent",
                "status": verification.VERIFIED, "topic": "uji",
            },
            {
                "indicator": "Core CPI, m/m", "reported_value": "0,3", "unit": "%",
                "reference_period": "Oktober 2026", "publication_date": "2026-11-10",
                "seasonal_adjustment": "SA", "rate_status": "m/m",
                "source_url": "https://www.bls.gov/news.release/cpi.htm", "source_value": "0.3",
                "evidence_snippet": "core index rose 0.3 percent", "status": verification.VERIFIED,
                "topic": "uji",
            },
        ], path=db_path)
    return paper_id


def build(db_path, paper_id):
    paper = service.load_paper(paper_id, path=db_path)
    claims = verification.claims_for_paper(paper_id, path=db_path)
    return model.build_document(paper, claims=claims, claims_table=service.claims_table(claims))


# ------------------------------------------------------------------ model dokumen
def test_build_document_extracts_structure(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    assert doc.meta.title.startswith("Tekanan upah")
    assert "Makalah ini meneliti" in doc.abstract
    assert doc.meta.keywords[:2] == ["inflasi", "upah"]
    assert len(doc.research_questions) == 2
    assert doc.conclusion is not None and "3,1 persen" in doc.conclusion.text
    assert doc.limitations is not None
    assert doc.references and "bls.gov" in doc.references[0]
    assert doc.key_findings, "temuan kunci harus disarikan dari kesimpulan"
    assert doc.meta.paper_id == paper_id


def test_build_document_replaces_section_8_with_machine_table(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    # Nomor bagian dinormalkan 1..n saat desain, jadi bagian dicari lewat judul.
    section = next(s for s in doc.sections if s.title.lower().startswith("tabel verifikasi"))
    table = section.blocks[0].table
    assert table["columns"][0] == "Indikator"
    assert len(table["rows"]) == 2
    assert len(table["columns"]) == 10
    numbers = [s.number for s in doc.sections]
    assert numbers == [str(i) for i in range(1, len(numbers) + 1)]


def test_document_json_roundtrip(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    payload = doc.to_dict()
    restored = model.StructuredDocument.from_dict(payload)
    assert restored.meta.title == doc.meta.title
    assert len(restored.sections) == len(doc.sections)
    assert restored.sections[0].blocks[0].kind == doc.sections[0].blocks[0].kind
    assert json.dumps(payload, default=str)


def test_label_detection_on_paragraphs(db_path):
    doc = build(db_path, seed_paper(db_path))
    labels = {b.label for s in doc.sections for b in s.blocks if b.kind == "paragraph"}
    assert {"FAKTA", "INTERPRETASI", "KETERBATASAN", "HIPOTESIS"} & labels


# -------------------------------------------------------------------------- tema
def test_three_themes_are_distinct_and_complete():
    specs = [themes.default_spec(name) for name in themes.THEMES]
    assert len({s.color("accent") for s in specs}) == 3
    assert len({s.cover["layout"] for s in specs}) == 3
    for spec in specs:
        css = themes.css_for(spec)
        assert spec.color("accent") in css
        assert "@page" in css and "counter(page)" in css
        assert spec.base_size_pt >= 8


def test_validate_spec_rejects_unknown_theme_and_clamps_values():
    spec, notes = themes.validate_spec({"theme": "neon", "base_size_pt": 40, "line_height": 0.2})
    assert spec.theme == "academic"
    assert spec.base_size_pt <= 13.0
    assert spec.line_height >= 1.2
    assert notes, "setiap penyesuaian harus dilaporkan"


def test_validate_spec_applies_allowed_colors_only():
    spec, _ = themes.validate_spec({"theme": "editorial", "colors": {"accent": "#123456",
                                                                    "unknown": "#fff"}})
    assert spec.color("accent") == "#123456"
    assert "unknown" not in spec.colors


# ------------------------------------------------------------------------ grafik
def test_chart_from_claims_uses_stored_values(db_path):
    paper_id = seed_paper(db_path)
    claims = verification.claims_for_paper(paper_id, path=db_path)
    spec = charts.chart_from_claims(claims, "%")
    assert spec is not None
    assert spec["data_points"] == 2
    assert all(isinstance(v, float) for v in spec["series"][0]["values"])
    assert spec["unit"] == "%"
    assert spec["source_note"]
    assert spec["table"]["rows"], "grafik harus menyertakan data pendukungnya"


def test_chart_svg_contains_axis_labels_and_source():
    spec = {"id": "c1", "kind": "bar", "title": "Uji grafik", "unit": "%",
            "period": "2026", "labels": ["A", "B"], "series": [{"name": "%", "values": [1.0, 2.0]}],
            "source_note": "Sumber: BLS", "data_points": 2}
    svg = charts.to_svg(spec)
    assert "<svg" in svg and "Uji grafik" in svg
    assert "2026" in svg and "BLS" in svg


def test_build_charts_requires_stored_data(db_path):
    paper = {"id": 1, "category": "Other"}
    assert charts.build_charts(paper, [], path=db_path) == []


# ----------------------------------------------------------------------- render
def test_render_html_and_markdown(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    spec = themes.default_spec("institutional")
    plan = render.default_layout(doc, spec)
    html_text = render.render_html(doc, spec, plan)
    assert doc.meta.title in html_text
    assert "Abstrak" in html_text and "Temuan Kunci" in html_text
    assert spec.color("accent") in html_text
    markdown = render.render_markdown(doc, plan)
    assert "## 4. Pendahuluan" in markdown or "Pendahuluan" in markdown
    assert "| Indikator |" in markdown


def test_render_pdf_and_docx(dirs, db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    spec = themes.default_spec("academic")
    plan = render.default_layout(doc, spec)
    pdf_bytes, backend = render.render_pdf(doc, spec, plan)
    assert backend in ("weasyprint", "reportlab")
    assert pdf_bytes and pdf_bytes[:4] == b"%PDF"
    target = dirs / "contoh.docx"
    path = render.render_docx(doc, spec, plan, target=target)
    assert path and Path(path).exists() and Path(path).stat().st_size > 5000


def test_pdf_falls_back_without_weasyprint(monkeypatch, db_path):
    """Kuota/pustaka sistem tidak boleh mematikan pembuatan dokumen."""
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    spec = themes.default_spec("academic")
    plan = render.default_layout(doc, spec)
    monkeypatch.setattr(render, "_PDF_BACKEND", "reportlab")
    pdf_bytes, backend = render.render_pdf(doc, spec, plan)
    assert backend.startswith("reportlab") and pdf_bytes


# ------------------------------------------------------------------ agen & kualitas
def test_numbers_preserved_detects_alteration():
    assert agents.numbers_preserved("naik 0,4 persen", "kenaikan 0,4 persen")
    assert not agents.numbers_preserved("naik 0,4 persen", "naik 0,5 persen")


def test_editor_heuristic_without_ai(db_path):
    doc = build(db_path, seed_paper(db_path))
    review = agents.run_editor(doc, use_ai=False, path=db_path)
    assert review.used_ai is False
    assert review.notes
    assert doc.abstract.startswith("Makalah ini meneliti")


def test_art_director_cache_and_notes(db_path):
    doc = build(db_path, seed_paper(db_path))
    spec, notes = agents.run_art_director(doc, "editorial", use_ai=False, path=db_path)
    assert spec.theme == "editorial" and notes
    cached, cached_notes = agents.run_art_director(doc, "editorial", use_ai=False, path=db_path)
    assert cached.theme == "editorial" and cached.color("accent") == spec.color("accent")


def test_layout_places_charts_in_known_sections(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    agents.run_data_viz(doc, service.load_paper(paper_id, path=db_path),
                        verification.claims_for_paper(paper_id, path=db_path), path=db_path)
    spec = themes.default_spec("academic")
    plan, notes = agents.run_layout(doc, spec, use_ai=False, path=db_path)
    numbers = {s.number for s in doc.sections}
    assert all(target in numbers or target == "end" for target in plan.chart_placement.values())
    assert notes


def test_quality_blocks_on_invented_chart_value(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    claims = verification.claims_for_paper(paper_id, path=db_path)
    doc.charts = [{"id": "x", "unit": "%", "series": [{"values": [999.0]}], "data_points": 1}]
    report = quality.evaluate(doc, claims, service.load_paper(paper_id, path=db_path), path=db_path)
    assert any(c["id"] == "chart_values" and c["status"] == "fail" for c in report["checks"])


def test_quality_passes_and_numbers_survive(db_path):
    paper_id = seed_paper(db_path)
    doc = build(db_path, paper_id)
    claims = verification.claims_for_paper(paper_id, path=db_path)
    agents.run_data_viz(doc, service.load_paper(paper_id, path=db_path), claims, path=db_path)
    report = quality.evaluate(doc, claims, service.load_paper(paper_id, path=db_path),
                              outputs={"html": "x", "pdf": "x", "docx": "x", "markdown": "x"},
                              path=db_path)
    numbers = next(c for c in report["checks"] if c["id"] == "numbers")
    assert numbers["status"] == "pass"
    assert not report["blocking"]


# ------------------------------------------------------------------- orkestrasi
def test_create_publication_produces_all_formats(dirs, db_path):
    paper_id = seed_paper(db_path)
    before = service.load_paper(paper_id, path=db_path)["content_md"]
    result = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    assert result["version"] == 1
    for kind in ("pdf", "docx", "html", "markdown"):
        assert Path(result["files"][kind]).exists(), kind
    assert result["quality"]["summary"]["fail"] == 0
    assert result["claims"] == 2
    after = service.load_paper(paper_id, path=db_path)["content_md"]
    assert after == before, "makalah asli tidak boleh diubah"


def test_publication_versions_are_preserved(dirs, db_path):
    paper_id = seed_paper(db_path)
    first = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    second = service.create_publication(paper_id, theme="editorial", use_ai=False, path=db_path)
    assert second["version"] == first["version"] + 1
    assert store.get(first["id"], path=db_path)["theme"] == "academic"
    assert len(store.for_paper(paper_id, path=db_path)) == 2


def test_regenerate_design_keeps_research_content(dirs, db_path):
    paper_id = seed_paper(db_path)
    first = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    original = store.get(first["id"], path=db_path)["doc"]
    result = service.regenerate_design(first["id"], theme="institutional", use_ai=False, path=db_path)
    assert result["id"] != first["id"]
    regenerated = store.get(result["id"], path=db_path)["doc"]
    assert regenerated["sections"] == original["sections"]
    assert regenerated["meta"]["theme"] == "institutional"


def test_metadata_update_changes_rendered_title(dirs, db_path):
    paper_id = seed_paper(db_path)
    result = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    updated = service.update_metadata(result["id"], title="Judul Baru Publikasi",
                                      subtitle="Subjudul uji", author="Tim Peneliti",
                                      path=db_path)
    html_text = Path(updated["files"]["html"]).read_text(encoding="utf-8")
    assert "Judul Baru Publikasi" in html_text
    assert "Tim Peneliti" in html_text
    assert "Subjudul uji" in html_text


def test_approval_requires_quality_and_records_reviewer(dirs, db_path):
    paper_id = seed_paper(db_path)
    result = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    approved = service.approve(result["id"], "approved", reviewer="Dr. Uji", note="sudah dicek",
                               path=db_path)
    assert approved["status"] == "approved"
    assert approved["approved_by"] == "Dr. Uji"
    notes = verification.review_notes(paper_id, path=db_path)
    assert any("approved" in n["body"] for n in notes)


def test_approval_blocked_when_quality_fails(dirs, db_path):
    paper_id = seed_paper(db_path)
    result = service.create_publication(paper_id, theme="academic", use_ai=False, path=db_path)
    store.update(result["id"], path=db_path, quality_json={"blocking": True,
                                                           "summary": {"fail": 1}})
    with pytest.raises(ValueError):
        service.approve(result["id"], "approved", path=db_path)


def test_agent_configuration_is_independent(db_path):
    agents.set_agent_config("editor", path=db_path, enabled=False, profile="FAST_SUMMARY")
    config_rows = agents.agent_config(path=db_path)
    assert config_rows["editor"]["enabled"] is False
    assert config_rows["art_director"]["enabled"] is True