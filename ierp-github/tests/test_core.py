"""Uji inti IERP: deduplikasi, klasifikasi, fallback AI, template, jejak bukti, ekspor."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import feedparser
import pytest

from ierp import analysis, classify, collect, config, db, econ, reports
from ierp.ai import prompts, providers

NO_KEY_VARS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY")


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "test.db"
    db.init_db(path=path)
    return path


@pytest.fixture()
def research_dirs(tmp_path, monkeypatch):
    """Arahkan keluaran riset ke folder sementara agar repo tetap bersih."""
    for attr in ("ANALYSIS_DIR", "PAPER_DIR", "DAILY_DIR", "EXPORT_DIR"):
        target = tmp_path / attr.lower()
        target.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(config, attr, target)
    return tmp_path


def clear_keys(monkeypatch):
    for var in NO_KEY_VARS:
        monkeypatch.delenv(var, raising=False)


def insert_news(db_path, title="Fed memangkas suku bunga", source="Federal Reserve",
                category="Monetary Policy", url="https://fed.org/x", published=True):
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO news_articles(dedupe_hash, title, url, source, source_type, category, region,
               published_at, fetched_at, description, relevance_score, score_reason)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (f"h-{title[:10]}-{url}", title, url, source, "official", category, "Amerika Serikat",
             "2026-03-01T00:00:00+00:00" if published else None,
             "2026-03-01T00:00:00+00:00", "Deskripsi contoh dari RSS.", 72, "contoh"),
        )
        news_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        conn.commit()
    return news_id


# --------------------------------------------------------------- kolektor
def test_normalize_url_removes_tracking():
    assert collect.normalize_url("https://www.fed.org/news/item/?utm_source=x&id=3#top") == \
        "https://fed.org/news/item?id=3"
    assert collect.normalize_url("https://example.org/a/") == "https://example.org/a"


def test_normalize_url_keeps_meaningful_query():
    assert collect.normalize_url("https://example.org/x?id=42&utm_campaign=z") == "https://example.org/x?id=42"


def _entry(title: str, link: str):
    return feedparser.FeedParserDict({
        "title": title,
        "link": link,
        "summary": "Ringkasan singkat dari feed.",
        "published_parsed": time.gmtime(),
    })


def test_deduplication_on_insert(db_path):
    feed = {"name": "Federal Reserve", "source_type": "official", "region": "Amerika Serikat"}
    with db.session(db_path) as conn:
        assert collect._insert_article(conn, feed, _entry("Fed holds rates", "https://fed.org/a?utm_medium=rss"), db.now_iso())
        assert not collect._insert_article(conn, feed, _entry("Fed holds rates", "https://www.fed.org/a"), db.now_iso())
        assert conn.execute("SELECT count(*) c FROM news_articles").fetchone()["c"] == 1
        conn.commit()


def test_source_name_is_stored(db_path):
    feed = {"name": "Bank Indonesia", "source_type": "official", "region": "Indonesia"}
    with db.session(db_path) as conn:
        collect._insert_article(conn, feed, _entry("BI menahan suku bunga", "https://bi.go.id/a"), db.now_iso())
        conn.commit()
        row = conn.execute("SELECT source FROM news_articles").fetchone()
    assert row["source"] == "Bank Indonesia"


# ------------------------------------------------------------- klasifikasi
def test_classification_basic():
    assert classify.classify("Fed raises policy rate by 25 basis points")[0] == "Monetary Policy"
    assert classify.classify("Inflasi Indonesia naik, BPS mencatat kenaikan harga konsumen")[0] == "Inflation"


def test_relevance_score_is_bounded_and_explained():
    score, reason = classify.score(
        "ECB holds policy rate as inflation slows", "The central bank kept rates unchanged.",
        "European Central Bank", db.now_iso(), "Monetary Policy", "Uni Eropa",
    )
    assert 0 <= score <= 100
    assert "kata kunci" in reason


# ------------------------------------------------------------ validasi teks
def test_section_matching_is_tolerant():
    text = "## **1. Ringkasan Eksekutif**\nisi\n### 2) Apa yang Terjadi?\nisi"
    sections = [("1", "Ringkasan Eksekutif"), ("2", "Apa yang Terjadi?")]
    assert reports.missing_sections(text, sections) == []
    assert "isi" in reports.section_text(text, "1", "Ringkasan Eksekutif")


def test_missing_sections_detects_absent_heading():
    text = "## 1. Ringkasan Eksekutif\nisi"
    sections = [("1", "Ringkasan Eksekutif"), ("15", "Sumber dan Referensi")]
    assert reports.missing_sections(text, sections) == ["15. Sumber dan Referensi"]


def test_unlisted_urls_flags_foreign_domain():
    text = "Lihat https://www.fed.org/a dan https://palsu.example/journal/123."
    allowed = ["https://www.federalreserve.gov/press"]
    unknown = reports.unlisted_urls(text, allowed)
    assert set(unknown) == {"https://palsu.example/journal/123", "https://www.fed.org/a"}


def test_unlisted_urls_allows_known_domain():
    text = "Sumber: https://www.federalreserve.gov/press dan https://api.worldbank.org/v2/x"
    allowed = ["https://federalreserve.gov/press", "https://api.worldbank.org/v2/data"]
    assert reports.unlisted_urls(text, allowed) == []


def test_apa_reference_never_invents_url():
    reference = reports.apa_reference({
        "source": "BPS", "title": "Rilis inflasi", "published_at": "2026-03-01T00:00:00+00:00",
        "url": "",
    })
    assert "URL tidak tersedia" in reference
    assert "2026, 1 Maret" in reference


# -------------------------------------------------------------- template
def test_template_analysis_has_all_sections():
    article = {
        "title": "Bank Indonesia menahan suku bunga", "source": "Bank Indonesia",
        "source_type": "official", "published_at": "2026-01-15T00:00:00+00:00",
        "category": "Monetary Policy", "region": "Indonesia", "url": "https://www.bi.go.id/contoh",
        "description": "Contoh deskripsi.", "relevance_score": 61, "score_reason": "contoh alasan",
    }
    text = reports.template_analysis(article, [])
    assert reports.missing_sections(text, prompts.ANALYSIS_SECTIONS) == []
    assert "Mode non-AI" in text


def test_template_paper_has_all_sections():
    article = {
        "title": "Judul berita", "source": "Reuters", "source_type": "media",
        "published_at": "2026-02-01T00:00:00+00:00", "category": "Trade",
        "url": "https://example.org/x", "description": "", "relevance_score": 40, "score_reason": "",
    }
    text = reports.template_paper([article], [])
    assert reports.missing_sections(text, prompts.PAPER_SECTIONS) == []


def test_daily_brief_written(db_path, research_dirs):
    insert_news(db_path)
    with db.session(db_path) as conn:
        text = reports.build_daily_brief(conn)
    files = list((research_dirs / "daily_dir").glob("*.md"))
    assert "Ringkasan Harian" in text
    assert files, "berkas ringkasan harian harus dibuat"


# ------------------------------------------------------------------- AI
def test_ai_without_keys_degrades_gracefully(db_path):
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok is False
    assert result.status == "NO_PROVIDER"
    assert result.label == "non-AI (template)"


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or str(payload)

    def json(self):
        return self._payload


def test_ai_fallback_skips_rate_limited_provider(db_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("GROQ_API_KEY", "dummy")
    calls = []

    def fake_post(base_url, key, model, messages, params, timeout=90):
        calls.append(model)
        if "gemini" in model:
            return _FakeResponse(429, text="quota exceeded")
        return _FakeResponse(200, {"choices": [{"message": {"content": "Jawaban uji"}}]})

    monkeypatch.setattr(providers, "_post_chat", fake_post)
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok is True
    assert result.provider == "groq"
    assert calls.count("gemini-3.8-flash") == 1
    assert not any(c.startswith("gemini-3.5") for c in calls), "model Gemini lain harus dilewati setelah 429"
    with db.session(db_path) as conn:
        row = conn.execute("SELECT rate_limited_until, status FROM ai_providers WHERE name='gemini'").fetchone()
        assert row["rate_limited_until"]
        assert row["status"] == "rate_limited"
        assert conn.execute("SELECT count(*) c FROM ai_request_logs").fetchone()["c"] >= 2


def test_auth_error_blocks_provider_and_falls_through(db_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "bad")
    monkeypatch.setenv("GROQ_API_KEY", "good")
    calls = []

    def fake_post(base_url, key, model, messages, params, timeout=90):
        calls.append(model)
        if "gemini" in model:
            return _FakeResponse(401, text="invalid api key")
        return _FakeResponse(200, {"choices": [{"message": {"content": "OK"}}]})

    monkeypatch.setattr(providers, "_post_chat", fake_post)
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok and result.provider == "groq"
    assert sum(1 for c in calls if "gemini" in c) == 1, "kunci tidak valid: jangan ulangi penyedia sama"
    with db.session(db_path) as conn:
        row = conn.execute("SELECT status FROM ai_providers WHERE name='gemini'").fetchone()
        assert row["status"] == "auth_error"


def test_all_providers_in_cooldown_is_reported(db_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    with db.session(db_path) as conn:
        conn.execute("UPDATE ai_providers SET rate_limited_until=? WHERE name='gemini'",
                     (providers._iso_plus(600),))
        conn.commit()
    monkeypatch.setattr(providers, "_post_chat", lambda *a, **k: _FakeResponse(200, {}))
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok is False
    assert result.status == "ALL_COOLDOWN"
    assert "cooldown" in result.error


def test_all_providers_failing_returns_all_failed(db_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(providers, "_post_chat",
                        lambda *a, **k: _FakeResponse(503, text="unavailable"))
    monkeypatch.setattr(providers.time, "sleep", lambda seconds: None)
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok is False
    assert result.status == "ALL_FAILED"
    assert all(attempt.status in ("SERVER_ERROR",) for attempt in result.attempts)


def test_time_budget_stops_fallback(db_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(providers, "TIME_BUDGET_SECONDS", 0)
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(args)
        return _FakeResponse(200, {"choices": [{"message": {"content": "x"}}]})

    monkeypatch.setattr(providers, "_post_chat", fake_post)
    result = providers.chat([{"role": "user", "content": "halo"}], path=db_path)
    assert result.ok is False
    assert calls == [], "tidak boleh ada permintaan HTTP setelah batas waktu habis"
    assert result.attempts[-1].status == "TIME_BUDGET"


# --------------------------------------------------------------- analisis
def test_analysis_uses_template_and_stores_audit_trail(db_path, research_dirs, monkeypatch):
    clear_keys(monkeypatch)
    news_id = insert_news(db_path)
    result = analysis.analyze_news(news_id, path=db_path)
    assert result["used_ai"] is False and result["provider"] == "non-AI"
    assert reports.missing_sections(result["content"], prompts.ANALYSIS_SECTIONS) == []
    with db.session(db_path) as conn:
        row = conn.execute("SELECT * FROM research_analyses").fetchone()
    assert row["file_path"] and row["file_path"] == result["path"]
    assert json.loads(row["warnings"]), "peringatan harus tersimpan"
    evidence = json.loads(row["evidence"])
    assert evidence["news"][0]["id"] == news_id
    assert evidence["ai_status"] == "NO_PROVIDER"
    assert result["path"].endswith(".md")


def test_update_analysis_overwrites_original_file(db_path, research_dirs, monkeypatch):
    clear_keys(monkeypatch)
    news_id = insert_news(db_path)
    result = analysis.analyze_news(news_id, path=db_path)
    before = set((research_dirs / "analysis_dir").glob("*.md"))
    analysis.update_analysis(result["id"], "# Versi revisi\n", status="review", path=db_path)
    after = set((research_dirs / "analysis_dir").glob("*.md"))
    assert before == after, "edit tidak boleh membuat berkas duplikat"
    assert (research_dirs / "analysis_dir" / f"{result['path'].split('/')[-1]}").read_text(encoding="utf-8") == "# Versi revisi\n"
    with db.session(db_path) as conn:
        row = conn.execute("SELECT status, content_md FROM research_analyses WHERE id=?", (result["id"],)).fetchone()
    assert row["status"] == "review" and row["content_md"] == "# Versi revisi\n"


def test_reanalysis_does_not_overwrite_previous_file(db_path, research_dirs, monkeypatch):
    clear_keys(monkeypatch)
    news_id = insert_news(db_path)
    first = analysis.analyze_news(news_id, path=db_path)
    second = analysis.analyze_news(news_id, path=db_path)
    assert first["path"] != second["path"]
    assert (research_dirs / "analysis_dir" / first["path"].split("/")[-1]).exists()
    assert (research_dirs / "analysis_dir" / second["path"].split("/")[-1]).exists()
    with db.session(db_path) as conn:
        paths = [r["file_path"] for r in conn.execute("SELECT file_path FROM research_analyses")]
    assert len(set(paths)) == 2


def test_summarize_fallback_is_labelled(db_path, monkeypatch):
    clear_keys(monkeypatch)
    news_id = insert_news(db_path)
    result = analysis.summarize_news(news_id, path=db_path)
    assert result["used_ai"] is False
    assert result["summary"].startswith("[NON-AI")
    with db.session(db_path) as conn:
        stored = conn.execute("SELECT ai_summary FROM news_articles WHERE id=?", (news_id,)).fetchone()["ai_summary"]
    assert stored == result["summary"]


def test_paper_template_multiple_news(db_path, research_dirs, monkeypatch):
    clear_keys(monkeypatch)
    first = insert_news(db_path, title="Berita satu", url="https://example.org/1")
    second = insert_news(db_path, title="Berita dua", url="https://example.org/2", category="Trade")
    result = analysis.generate_paper([first, second], focus="Fokus uji", path=db_path)
    assert result["used_ai"] is False
    assert "Fokus uji" in result["content"]
    assert reports.missing_sections(result["content"], prompts.PAPER_SECTIONS) == []
    with db.session(db_path) as conn:
        row = conn.execute("SELECT * FROM research_papers").fetchone()
        assert json.loads(row["evidence"])["news"].__len__() == 2


# ------------------------------------------------------------------ basis data
def test_settings_roundtrip(db_path):
    db.set_setting("angka", 42, path=db_path)
    db.set_setting("teks", "hello", path=db_path)
    db.set_setting("profil", {"mode": "manual"}, path=db_path)
    assert db.get_setting("angka", path=db_path) == 42
    assert db.get_setting("teks", path=db_path) == "hello"
    assert db.get_setting("profil", path=db_path) == {"mode": "manual"}


def test_init_is_idempotent_and_migrates_models(db_path):
    with db.session(db_path) as conn:
        conn.execute("UPDATE ai_providers SET models=? WHERE name='gemini'",
                     (json.dumps(["gemini-2.0-flash", "gemini-2.5-flash", "gemini-2.0-flash-lite"]),))
        conn.commit()
    db.init_db(path=db_path)
    with db.session(db_path) as conn:
        models = json.loads(conn.execute("SELECT models FROM ai_providers WHERE name='gemini'").fetchone()["models"])
    assert "gemini-2.0-flash" not in models
    assert any(m.startswith("gemini-3") for m in models)


def test_custom_models_are_not_overwritten_by_migration(db_path):
    custom = ["model-pilihan-saya"]
    with db.session(db_path) as conn:
        conn.execute("UPDATE ai_providers SET models=? WHERE name='gemini'", (json.dumps(custom),))
        conn.commit()
    db.init_db(path=db_path)
    with db.session(db_path) as conn:
        models = json.loads(conn.execute("SELECT models FROM ai_providers WHERE name='gemini'").fetchone()["models"])
    assert models == custom


def test_database_integrity_and_uniqueness(db_path):
    insert_news(db_path)
    with db.session(db_path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO news_articles(dedupe_hash, title, url, fetched_at) VALUES('h-dup','x','y','z')")
            conn.execute("INSERT INTO news_articles(dedupe_hash, title, url, fetched_at) VALUES('h-dup','x2','y2','z')")


def test_backup_creates_readable_copy(db_path, tmp_path):
    insert_news(db_path)
    target = tmp_path / "backup.db"
    db.backup_to(target, path=db_path)
    assert target.exists()
    copy = sqlite3.connect(str(target))
    try:
        assert copy.execute("SELECT count(*) FROM news_articles").fetchone()[0] == 1
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        copy.close()


# -------------------------------------------------------------------- ekonomi
def test_import_csv_stores_official_values(db_path, tmp_path):
    csv_file = tmp_path / "inflasi.csv"
    csv_file.write_text("date,value\n2025-01-31,1.57\n2025-02-28,1.20\n", encoding="utf-8")
    result = econ.import_csv(
        csv_file, "BPS:INFLASI:UMUM", "Inflasi umum bulanan", "Indonesia", "%", "monthly",
        "BPS", "https://www.bps.go.id/contoh", db_path=db_path,
    )
    assert result["stored"] == 2
    with db.session(db_path) as conn:
        values = [r["value"] for r in conn.execute("SELECT value FROM indicator_observations ORDER BY obs_date")]
        meta = conn.execute("SELECT unit, provider, source_url FROM economic_indicators").fetchone()
    assert values == [1.57, 1.2]
    assert meta["unit"] == "%" and meta["provider"] == "BPS" and meta["source_url"]


def test_import_csv_rejects_malformed_file(db_path, tmp_path):
    bad = tmp_path / "salah.csv"
    bad.write_text("kolom,lain\n1,2\n", encoding="utf-8")
    with pytest.raises(econ.DataSourceError):
        econ.import_csv(bad, "X", "X", "ID", "%", "monthly", "Manual", db_path=db_path)


def test_freshness_warning():
    assert econ.freshness_warning(None)
    assert econ.freshness_warning("2020-01-01") is not None
    assert econ.freshness_warning(db.now_iso()[:10]) is None


# -------------------------------------------------------------------- ekspor
def test_saved_path_is_portable(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    target = tmp_path / "research" / "news_analysis" / "x.md"
    target.parent.mkdir(parents=True)
    target.write_text("isi", encoding="utf-8")
    relative = reports.relative_path(target)
    assert not Path(relative).is_absolute()
    assert reports.resolve_saved_path(relative) == target


def test_markdown_to_docx(tmp_path):
    path = reports.markdown_to_docx("# Judul\n\n## Bagian\n\nIsi paragraf.", tmp_path / "x.docx")
    assert path is not None and path.exists() and path.stat().st_size > 0


def test_provider_seed_models_are_documented():
    seeds = config.load_provider_seeds()
    assert {s["name"] for s in seeds} == {"gemini", "groq", "cerebras", "openrouter"}
    for seed in seeds:
        assert seed["models"], f"{seed['name']} harus punya daftar model"
        assert seed["api_key_env"].isupper()
        assert "gemini-2.0" not in " ".join(seed["models"])
