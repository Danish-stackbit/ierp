"""Uji Deep Research Engine: 14 tahap, artefak, resume, fallback AI, bukti, kualitas."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ierp import config, db, verification
from ierp.ai import providers
from ierp.deep_research import agents, brief, engine, quant
from ierp.publication import service as pub_service, store as pub_store


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "deep.db"
    db.init_db(path=path)
    return path


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    for attr in ("ANALYSIS_DIR", "PAPER_DIR", "DAILY_DIR", "EXPORT_DIR"):
        target = tmp_path / attr.lower()
        target.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(config, attr, target)
    return tmp_path


def seed_indicator(db_path, country="Indonesia", code="WB:FP.CPI.TOTL.ZG:IDN",
                   values=None, name="Inflasi harga konsumen", unit="% tahunan"):
    values = values or [(str(2015 + i), round(3.0 + (i % 3) * 0.6, 2)) for i in range(10)]
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO economic_indicators(code, name, country, unit, frequency, provider,
               source_url, notes, updated_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (code, name, country, unit, "annual", "World Bank",
             "https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG", "", db.now_iso()),
        )
        indicator_id = conn.execute("SELECT id FROM economic_indicators WHERE code=?",
                                    (code,)).fetchone()["id"]
        for period, value in values:
            conn.execute(
                """INSERT INTO indicator_observations(indicator_id, obs_date, value, retrieved_at,
                   source_url) VALUES(?,?,?,?,?)""",
                (indicator_id, f"{period}-01-01", value, db.now_iso(),
                 "https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG"),
            )
        conn.commit()
    return indicator_id


def seed_news(db_path):
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO news_articles(dedupe_hash, title, url, source, source_type, category,
               region, published_at, fetched_at, description) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            ("b1", "Inflasi Indonesia melandai", "https://example.org/berita", "Contoh",
             "official", "Inflation", "Indonesia", "2026-11-01", db.now_iso(), "deskripsi"),
        )
        news_id = conn.execute("SELECT last_insert_rowid() id").fetchone()["id"]
        conn.commit()
    return news_id


def no_ai(monkeypatch):
    def fake_chat(messages, profile="GENERAL_ANALYSIS", path=None, category=None, timeout=90):
        return providers.AIResult(False, status="ALL_FAILED",
                                  error="kuota habis (uji)", attempts=[])
    monkeypatch.setattr(providers, "chat", fake_chat)


# -------------------------------------------------------------------- kuantitatif
def test_describe_and_growth():
    rows = [{"obs_date": f"{2015 + i}-01-01", "value": float(10 + i)} for i in range(6)]
    summary = quant.describe(rows)
    assert summary["count"] == 6
    assert summary["first"] == 10.0 and summary["last"] == 15.0
    assert summary["pct_change_first_to_last"] == pytest.approx(50.0)
    growth = quant.growth_rates(rows)
    assert len(growth) == 5 and growth[0]["value"] == pytest.approx(10.0)


def test_correlation_and_ols_shapes():
    left = [{"obs_date": f"{2015 + i}-01-01", "value": float(i + 1)} for i in range(8)]
    right = [{"obs_date": f"{2015 + i}-01-01", "value": float(2 * i + 3)} for i in range(8)]
    corr = quant.correlation(left, right)
    assert corr["r"] == pytest.approx(1.0)
    reg = quant.ols(right, left)
    assert reg["slope"] == pytest.approx(2.0)
    assert reg["r2"] == pytest.approx(1.0)
    assert "kausal" in reg["caveat"].lower()


def test_turning_points_detects_peak():
    rows = [{"obs_date": str(2000 + i), "value": v} for i, v in enumerate([1, 2, 5, 2, 1])]
    points = quant.turning_points(rows)
    assert any(p["type"] == "puncak lokal" and p["value"] == 5.0 for p in points)


def test_insufficient_observations_are_reported():
    rows = [{"obs_date": "2020", "value": 1.0}, {"obs_date": "2021", "value": 2.0}]
    assert quant.correlation(rows, rows)["r"] is None
    assert quant.ols(rows, rows)["slope"] is None


# ---------------------------------------------------------------- proyek & tahap
def test_create_project_creates_fourteen_pending_stages(db_path):
    project_id = engine.create_project("Inflasi Indonesia", question="Apa pendorong inflasi?",
                                       geography="Indonesia", path=db_path)
    rows = engine.stages(project_id, path=db_path)
    assert len(rows) == 14
    assert all(r["status"] == "pending" for r in rows)
    assert engine.project(project_id, path=db_path)["mode"] == engine.MODE_DEEP


def test_resolve_geography_labels():
    assert engine.resolve_geography("Indonesia") == "IDN"
    assert engine.resolve_geography("Amerika Serikat") == "USA"
    assert engine.resolve_geography("global") == "WLD"
    assert engine.resolve_geography("") == "WLD"


def test_select_indicator_codes_prefers_country(db_path):
    seed_indicator(db_path)
    seed_indicator(db_path, country="Dunia", code="WB:FP.CPI.TOTL.ZG:WLD")
    codes = engine.select_indicator_codes({"topic": "inflasi", "question": "", "geography": "Indonesia"},
                                          path=db_path)
    assert codes and all(code.endswith(":IDN") for code in codes)


def test_full_pipeline_without_ai(dirs, db_path):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi harga konsumen Indonesia",
                                       question="Bagaimana pergerakan inflasi Indonesia 2015–2024?",
                                       geography="Indonesia", period="2015–2024", path=db_path)
    result = engine.run(project_id, use_ai=False, path=db_path)
    assert result["failed"] == []
    assert 13 in result["completed"]
    record = engine.project(project_id, path=db_path)
    assert record["paper_id"], "makalah harus tersimpan"
    paper = pub_service.load_paper(record["paper_id"], path=db_path)
    assert paper and "## 1." in paper["content_md"]
    assert "Tabel verifikasi" in paper["content_md"] or "verifikasi" in paper["content_md"].lower()
    assert Path(paper["file_path"] and (config.ROOT / paper["file_path"])).exists()
    evidence = engine.evidence(project_id, path=db_path)
    assert evidence and {row["claim_type"] for row in evidence} >= {"data_finding", "hypothesis"}
    report = json.loads(record["quality_json"])
    assert report["dimensions"]["cakupan_bukti"]
    assert report["strengths"]


def test_intermediate_stage_artifacts_are_inspectable(dirs, db_path):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    engine.run(project_id, use_ai=False, steps=[1, 2, 3, 4, 5, 6, 7, 8, 9], path=db_path)
    first = engine.stage(project_id, 1, path=db_path)["payload_data"]
    assert first["architect"]["problem"]
    quant_stage = engine.stage(project_id, 9, path=db_path)["payload_data"]
    assert quant_stage["results"], "analisis kuantitatif harus tersimpan"
    assert quant_stage["results"][0]["summary"]["count"] >= 3


def test_resume_after_interruption_keeps_completed_stages(dirs, db_path):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    engine.run(project_id, use_ai=False, steps=[1, 2, 3], path=db_path)
    before = engine.stage(project_id, 1, path=db_path)["payload_data"]
    result = engine.run(project_id, use_ai=False, path=db_path)
    after = engine.stage(project_id, 1, path=db_path)["payload_data"]
    assert before == after, "tahap selesai tidak boleh diulang"
    assert 13 in result["completed"]


def test_failed_stage_is_recorded_and_recoverable(dirs, db_path, monkeypatch):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    original = engine._dispatch

    def boom(step, ctx, use_ai, path=None):
        if step == 5:
            raise RuntimeError("kegagalan simulasi")
        return original(step, ctx, use_ai=use_ai, path=path)

    monkeypatch.setattr(engine, "_dispatch", boom)
    result = engine.run(project_id, use_ai=False, path=db_path)
    assert result["failed"] == [5]
    assert engine.project(project_id, path=db_path)["status"] == "terhenti"
    monkeypatch.setattr(engine, "_dispatch", original)
    resumed = engine.run(project_id, use_ai=False, path=db_path)
    assert 5 in resumed["completed"] and resumed["failed"] == []


def test_quota_exhaustion_does_not_disable_research(dirs, db_path, monkeypatch):
    seed_indicator(db_path)
    no_ai(monkeypatch)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    result = engine.run(project_id, use_ai=True, path=db_path)
    assert result["failed"] == []
    assert engine.project(project_id, path=db_path)["paper_id"]
    synthesis = engine.stage(project_id, 11, path=db_path)
    assert synthesis["status"] == "done"


def test_full_pipeline_creates_publication(dirs, db_path):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    engine.run(project_id, use_ai=False, path=db_path)
    record = engine.project(project_id, path=db_path)
    assert record["publication_id"], "tahap 14 harus mengirim ke Publication Studio"
    publication = pub_store.get(record["publication_id"], path=db_path)
    assert publication and publication["theme"] == "institutional"
    assert Path(publication["files"]["pdf"]).exists()


def test_paper_numbers_come_from_dataset(dirs, db_path):
    values = [(str(2015 + i), round(1.0 + i * 0.5, 2)) for i in range(8)]
    seed_indicator(db_path, values=values)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    engine.run(project_id, use_ai=False, steps=list(range(1, 14)), path=db_path)
    paper = pub_service.load_paper(engine.project(project_id, path=db_path)["paper_id"],
                                   path=db_path)
    assert "Temuan Empiris" in paper["content_md"]
    assert "4.5" in paper["content_md"] or "4,5" in paper["content_md"]


def test_quality_report_has_no_score_certification(dirs, db_path):
    seed_indicator(db_path)
    project_id = engine.create_project("Inflasi Indonesia", geography="Indonesia", path=db_path)
    engine.run(project_id, use_ai=False, steps=[1, 2, 3, 4, 5], path=db_path)
    report = engine.evaluate_quality(project_id, path=db_path)
    assert "bukan sertifikasi" in report["note"]
    assert report["stages_done"] == 5
    assert isinstance(report["strengths"], list) and isinstance(report["weaknesses"], list)


# --------------------------------------------------------------------- mode brief
def test_brief_is_not_a_research_paper(dirs, db_path):
    seed_indicator(db_path)
    news_id = seed_news(db_path)
    result = brief.build_brief([news_id], focus="inflasi", use_ai=False, path=db_path)
    assert "Indikator Kunci" in result["markdown"]
    assert "Hipotesis" not in result["markdown"]
    assert "bukan makalah riset" in result["markdown"]
    with db.session(db_path) as conn:
        row = conn.execute("SELECT * FROM research_analyses WHERE id=?", (result["id"],)).fetchone()
        count = conn.execute("SELECT count(*) c FROM research_projects").fetchone()["c"]
    assert row and "Brief" in row["title"]
    assert count == 0, "brief tidak boleh membuat proyek riset mendalam"


def test_brief_requires_news(dirs, db_path):
    with pytest.raises(ValueError):
        brief.build_brief([], path=db_path)


# -------------------------------------------------------------------- agen terpisah
def test_agents_declare_limitations_instead_of_inventing_literature():
    literature = agents.literature_analyst({"topic": "inflasi", "question": ""}, use_ai=False)
    assert literature["portals"]
    assert "tidak" in literature["disclosure"].lower()
    assert literature["schools"] == [], "tanpa AI, tidak boleh mengarang aliran/papers"


def test_mechanism_agent_labels_channels_as_hypotheses():
    result = agents.mechanism_analyst({"topic": "inflasi", "quant": {"results": []}}, use_ai=False)
    assert result["channels"]
    assert all(channel["label"] == "[HIPOTESIS]" for channel in result["channels"])


def test_critical_agent_challenges_primary_argument():
    result = agents.critical_analyst({"topic": "inflasi", "questions": {"hypotheses": []},
                                      "quant": {"results": []}}, use_ai=False)
    assert result["challenges"] and result["alternative_explanations"]
    assert result["what_would_change_conclusion"]