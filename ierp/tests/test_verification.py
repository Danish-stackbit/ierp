"""Uji mesin verifikasi fakta: status, tabel, penyimpanan, tinjauan, dan integrasi makalah."""
from __future__ import annotations

import pytest

from ierp import analysis, config, db, reports, verification
from ierp.ai import prompts

NO_KEY_VARS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "CEREBRAS_API_KEY")


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "verify.db"
    db.init_db(path=path)
    return path


@pytest.fixture()
def research_dirs(tmp_path, monkeypatch):
    for attr in ("ANALYSIS_DIR", "PAPER_DIR", "DAILY_DIR", "EXPORT_DIR"):
        target = tmp_path / attr.lower()
        target.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(config, attr, target)
    return tmp_path


@pytest.fixture()
def no_keys(monkeypatch):
    for var in NO_KEY_VARS:
        monkeypatch.delenv(var, raising=False)


def claim(**overrides):
    base = {
        "indicator": "CPI-U semua item",
        "reported_value": "0,4",
        "unit": "%",
        "reference_period": "Oktober 2026",
        "publication_date": "2026-11-10",
        "seasonal_adjustment": "SA",
        "rate_status": "m/m",
        "source_url": "https://www.bls.gov/news.release/cpi.htm",
        "source_value": "0.4",
        "evidence_snippet": "increased 0.4 percent on a seasonally adjusted basis in October",
        "status": verification.UNVERIFIED,
    }
    base.update(overrides)
    return base


# ------------------------------------------------------------------ utilitas angka
def test_to_number_handles_common_formats():
    assert verification.to_number("+0,4") == 0.4
    assert verification.to_number("−0.7") == -0.7
    assert verification.to_number("$38.00") == 38.0
    assert verification.values_match("1,234.5", "1234.5")
    assert verification.values_match("165.000", "165,000")
    assert verification.values_match("337,511", "337.511")
    assert verification.to_number("tidak diterbitkan") is None


def test_values_match_uses_tolerance():
    assert verification.values_match("0,4", "0.4")
    assert verification.values_match("3,04", "3.04141321556539")
    assert not verification.values_match("0,5", "0.4")


# ------------------------------------------------------------------ status klaim
def test_verified_only_when_snippet_and_value_match():
    page = "The Consumer Price Index ... increased 0.4 percent on a seasonally adjusted basis in October after rising 0.6 percent"
    result = verification.verify_claim(claim(), fetcher=lambda url: (True, page, ""))
    assert result["status"] == verification.VERIFIED
    assert result["verified_at"]


def test_contradicted_when_source_says_other_value():
    page = "increased 0.4 percent on a seasonally adjusted basis in October"
    result = verification.verify_claim(claim(reported_value="+0,9"), fetcher=lambda url: (True, page, ""))
    assert result["status"] == verification.CONTRADICTED


def test_unavailable_release_is_verified_by_quote():
    page = ("BLS did not collect survey data for October 2025 because of a lapse in appropriations. "
            "BLS cannot publish 12-month percent changes for October 2026 for indexes where "
            "October 2025 data are unavailable")
    item = claim(
        indicator="CPI 12 bulan", reported_value="tidak diterbitkan", source_value="",
        evidence_snippet=("BLS cannot publish 12-month percent changes for October 2026 for indexes "
                          "where October 2025 data are unavailable"),
    )
    result = verification.verify_claim(item, fetcher=lambda url: (True, page, ""))
    assert result["status"] == verification.VERIFIED


def test_unverified_when_snippet_missing():
    result = verification.verify_claim(claim(), fetcher=lambda url: (True, "halaman lain", ""))
    assert result["status"] == verification.UNVERIFIED
    assert "kutipan" in result["note"].lower()


def test_source_unavailable_when_fetch_fails():
    result = verification.verify_claim(claim(), fetcher=lambda url: (False, "", "HTTP 503"))
    assert result["status"] == verification.SOURCE_UNAVAILABLE


def test_claim_without_source_url_is_unverified():
    result = verification.verify_claim(claim(source_url=""), fetcher=lambda url: (True, "", ""))
    assert result["status"] == verification.UNVERIFIED


def test_worldbank_claim_compares_observation_year():
    rows = [{"year": "2025", "value": 3.04141321556539, "country": "World",
             "indicator": "Inflation", "indicator_code": "FP.CPI.TOTL.ZG"}]
    wb = claim(indicator="Inflasi dunia", reported_value="3,04", unit="% tahunan",
               source_url="https://api.worldbank.org/v2/country/WLD/indicator/FP.CPI.TOTL.ZG",
               reference_period="Tahun 2025", evidence_snippet="", source_value="")
    result = verification.verify_claim(wb, worldbank_fetcher=lambda url: (True, rows, ""))
    assert result["status"] == verification.VERIFIED

    wrong = verification.verify_claim({**wb, "reported_value": "7,5"},
                                      worldbank_fetcher=lambda url: (True, rows, ""))
    assert wrong["status"] == verification.CONTRADICTED


def test_worldbank_missing_year_is_unverified():
    wb = claim(reported_value="1,91", unit="% tahunan", reference_period="Tahun 2031",
               source_url="https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG",
               evidence_snippet="", source_value="")
    result = verification.verify_claim(wb, worldbank_fetcher=lambda url: (True, [], ""))
    assert result["status"] == verification.UNVERIFIED


# ------------------------------------------------------------------ rekaman sumber
def test_registry_has_topics_and_complete_claims():
    topics = {item["key"]: item for item in verification.topics()}
    assert "us_bls_2026_10" in topics
    assert "idn_wld_cpi" in topics

    claims = verification.claims_for_topic("us_bls_2026_10")
    assert len(claims) >= 25
    for item in claims:
        assert item["indicator"]
        assert item["source_url"].startswith("https://")
        assert item["reference_period"]
        assert item["status"] in verification.STATUSES
        assert item["status"] != verification.VERIFIED or item["note"] is not None


def test_registry_bls_sources_use_release_pages():
    urls = {s["url"] for s in verification.sources_for_topic("us_bls_2026_10")}
    assert "https://www.bls.gov/news.release/empsit.htm" in urls
    assert len(urls) == 6
    assert all("/news.release/" in url for url in urls)


def test_registry_claims_verified_have_source_value():
    for item in verification.claims_for_topic("us_bls_2026_10"):
        if item["status"] == verification.VERIFIED and item["reported_value"] != "tidak diterbitkan":
            assert item["source_value"], item["indicator"]
            assert item["evidence_snippet"], item["indicator"]


# ------------------------------------------------------------------ tabel & ringkasan
def test_table_has_nine_columns_and_timestamp():
    table = verification.render_table_markdown([claim(), claim(indicator="PPI")])
    header = table.splitlines()[2]
    assert header.count("|") == 10  # 9 kolom
    assert "Waktu verifikasi" in table
    assert "bukan oleh model AI" in table


def test_summary_counts_statuses():
    stats = verification.summary([
        claim(status=verification.VERIFIED),
        claim(status=verification.UNVERIFIED),
        claim(status=verification.CONTRADICTED),
    ])
    assert stats["total"] == 3
    assert stats[verification.VERIFIED] == 1
    assert stats["verified_pct"] == pytest.approx(33.3, abs=0.1)


def test_quality_flags_unverified_and_not_publication_ready():
    report = verification.quality([claim(status=verification.UNVERIFIED),
                                   claim(indicator="X", source_url="")])
    assert report["publication_ready"] is False
    assert any("belum terverifikasi" in w.lower() for w in report["warnings"])
    assert any("tanpa URL sumber" in w for w in report["warnings"])


def test_quality_publication_ready_only_when_all_verified():
    assert verification.quality([claim(status=verification.VERIFIED)])["publication_ready"] is True


# ------------------------------------------------------------------ penyimpanan & tinjauan
def test_claims_persist_and_review_decisions(db_path):
    count = verification.save_claims(1, [claim(status=verification.VERIFIED)], path=db_path)
    assert count == 1
    stored = verification.claims_for_paper(1, path=db_path)
    assert stored[0]["indicator"] == claim()["indicator"]

    verification.set_review(stored[0]["id"], "approved", "sudah dicek", path=db_path)
    again = verification.claims_for_paper(1, path=db_path)[0]
    assert again["reviewer_decision"] == "approved"
    assert again["reviewer_note"] == "sudah dicek"
    assert again["reviewed_at"]


def test_replacing_claims_does_not_duplicate(db_path):
    verification.save_claims(2, [claim(), claim(indicator="B")], path=db_path)
    verification.replacing_claims(2, [claim(indicator="C")], path=db_path)
    stored = verification.claims_for_paper(2, path=db_path)
    assert len(stored) == 1 and stored[0]["indicator"] == "C"


def test_review_notes_are_stored(db_path):
    verification.add_review_note(5, "angka PPI perlu dicek ulang", path=db_path)
    notes = verification.review_notes(5, path=db_path)
    assert notes and "PPI" in notes[0]["body"]


def test_set_review_rejects_unknown_decision(db_path):
    with pytest.raises(ValueError):
        verification.set_review(1, "mungkin", path=db_path)


def test_claims_from_indicators_start_unverified():
    claims = verification.claims_from_indicators([
        {"name": "Inflasi", "country": "Indonesia", "value": 1.9133, "unit": "%",
         "obs_date": "2025-12-31", "source_url": "https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG"}
    ])
    assert claims[0]["status"] == verification.UNVERIFIED
    assert claims[0]["reference_period"] == "Tahun 2025"


# ------------------------------------------------------------ struktur makalah
def test_paper_sections_follow_new_structure():
    titles = [title for _, title in prompts.PAPER_SECTIONS]
    assert titles[6] == "Metodologi Penelitian"
    assert titles[7] == "Tabel Verifikasi Data"
    assert "Mekanisme Transmisi Ekonomi" in titles
    assert "Interpretasi Alternatif" in titles
    assert titles[-1] == "Referensi"
    assert len(titles) == 17


def test_template_paper_has_all_sections():
    article = {"title": "Contoh", "source": "BLS", "url": "https://bls.gov/x",
               "published_at": "2026-11-06", "category": "Inflation", "description": "x"}
    text = reports.template_paper([article], [])
    assert reports.missing_sections(text, prompts.PAPER_SECTIONS) == []


def test_replace_section_keeps_other_sections():
    text = "## 1. Judul\nA\n\n## 8. Tabel Verifikasi Data\nlama\n\n## 9. Kerangka Ekonomi\nB\n"
    result = reports.replace_section(text, "8", "Tabel Verifikasi Data", "baru")
    assert "baru" in result and "lama" not in result
    assert "## 9. Kerangka Ekonomi" in result and "A" in result


def test_human_review_checklist_mentions_counts():
    text = reports.human_review_checklist({"total": 11, "VERIFIED": 9})
    assert "Daftar Periksa Tinjauan Manusia" in text
    assert "11 total" in text


# ------------------------------------------------------- integrasi generate_paper
def _insert_news(db_path):
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO news_articles(dedupe_hash, title, url, source, source_type, category, region,
               published_at, fetched_at, description, relevance_score, score_reason)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("h-1", "BLS merilis data CPI", "https://www.bls.gov/news.release/cpi.htm", "BLS",
             "official", "Inflation", "Amerika Serikat", "2026-11-10T00:00:00+00:00",
             "2026-11-10T00:00:00+00:00", "CPI naik 0,4 persen.", 80, "contoh"),
        )
        news_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        conn.commit()
    return news_id


def test_generate_paper_injects_verification_table(db_path, research_dirs, no_keys):
    news_id = _insert_news(db_path)
    result = analysis.generate_paper([news_id], focus="Uji verifikasi", path=db_path,
                                     verification_topic="us_bls_2026_10")
    stored = verification.claims_for_paper(result["id"], path=db_path)
    assert stored, "klaim harus tersimpan"
    assert result["claims"]["total"] == len(stored)
    assert "Tabel Verifikasi Data" in result["content"]
    assert "CPI-U semua item" in result["content"]
    assert "Terverifikasi" in result["content"]
    assert "Daftar Periksa Tinjauan Manusia" in result["content"]
    assert reports.missing_sections(result["content"], prompts.PAPER_SECTIONS) == []
    # Dua makalah pertama tidak tersentuh: klaim hanya menempel pada makalah baru.
    with db.session(db_path) as conn:
        rows = conn.execute("SELECT count(*) c FROM paper_claims WHERE paper_id<>?",
                            (result["id"],)).fetchone()
    assert rows["c"] == 0


def test_generate_paper_marks_unverified_indicators(db_path, research_dirs, no_keys):
    news_id = _insert_news(db_path)
    with db.session(db_path) as conn:
        conn.execute(
            """INSERT INTO economic_indicators(code, name, country, unit, frequency, provider, source_url, updated_at)
               VALUES('FP.CPI.TOTL.ZG','Inflasi','Indonesia','% tahunan','annual','World Bank',
               'https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG','2026-11-27')"""
        )
        indicator_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        conn.execute(
            """INSERT INTO indicator_observations(indicator_id, obs_date, value, retrieved_at, source_url)
               VALUES(?,?,?,?,?)""",
            (indicator_id, "2025-12-31", 1.9133, "2026-11-27",
             "https://api.worldbank.org/v2/country/IDN/indicator/FP.CPI.TOTL.ZG"),
        )
        conn.commit()
    result = analysis.generate_paper([news_id], focus="Uji indikator", path=db_path)
    stored = verification.claims_for_paper(result["id"], path=db_path)
    assert stored
    assert any(item["status"] == verification.UNVERIFIED for item in stored)
    assert "belum siap terbit" in " ".join(result["warnings"]).lower()
