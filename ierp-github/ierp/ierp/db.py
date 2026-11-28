"""Akses SQLite: skema, migrasi aman, pengaturan aplikasi."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import sqlite3
from typing import Any, Iterator

from ierp import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS news_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_hash TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    url_normalized TEXT,
    source TEXT,
    source_type TEXT,
    category TEXT,
    region TEXT,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    description TEXT,
    relevance_score INTEGER DEFAULT 0,
    score_reason TEXT,
    manual_category TEXT,
    manual_priority INTEGER DEFAULT 0,
    ai_summary TEXT,
    feed_name TEXT
);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles(published_at);
CREATE INDEX IF NOT EXISTS idx_news_category ON news_articles(category);
CREATE INDEX IF NOT EXISTS idx_news_source ON news_articles(source);

CREATE TABLE IF NOT EXISTS economic_indicators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    country TEXT NOT NULL,
    unit TEXT,
    frequency TEXT,
    provider TEXT NOT NULL,
    source_url TEXT,
    notes TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS indicator_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    indicator_id INTEGER NOT NULL REFERENCES economic_indicators(id) ON DELETE CASCADE,
    obs_date TEXT NOT NULL,
    value REAL,
    published_at TEXT,
    retrieved_at TEXT NOT NULL,
    source_url TEXT,
    UNIQUE (indicator_id, obs_date)
);
CREATE INDEX IF NOT EXISTS idx_obs_indicator ON indicator_observations(indicator_id, obs_date);

CREATE TABLE IF NOT EXISTS research_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    news_ids TEXT NOT NULL,
    category TEXT,
    provider TEXT,
    model TEXT,
    content_md TEXT NOT NULL,
    status TEXT DEFAULT 'draft',
    verification TEXT DEFAULT 'belum diverifikasi',
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS research_papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    news_ids TEXT,
    category TEXT,
    provider TEXT,
    model TEXT,
    content_md TEXT NOT NULL,
    status TEXT DEFAULT 'draft',
    verification TEXT DEFAULT 'belum diverifikasi',
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS research_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER,
    paper_id INTEGER,
    news_id INTEGER,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_providers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    base_url TEXT NOT NULL,
    api_key_env TEXT NOT NULL,
    models TEXT NOT NULL,
    free_tier INTEGER DEFAULT 1,
    enabled INTEGER DEFAULT 1,
    priority INTEGER DEFAULT 100,
    last_success TEXT,
    last_error TEXT,
    rate_limited_until TEXT,
    status TEXT DEFAULT 'unknown',
    notes TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS ai_request_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT,
    model TEXT,
    profile TEXT,
    status TEXT,
    http_status INTEGER,
    error TEXT,
    latency_ms INTEGER,
    category TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_created ON ai_request_logs(created_at);

CREATE TABLE IF NOT EXISTS paper_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id INTEGER NOT NULL,
    indicator TEXT NOT NULL,
    reported_value TEXT,
    unit TEXT,
    reference_period TEXT,
    publication_date TEXT,
    seasonal_adjustment TEXT,
    rate_status TEXT,
    source_url TEXT,
    source_value TEXT,
    evidence_snippet TEXT,
    status TEXT DEFAULT 'UNVERIFIED',
    note TEXT,
    topic TEXT,
    verified_at TEXT,
    reviewer_decision TEXT,
    reviewer_note TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_claims_paper ON paper_claims(paper_id);

CREATE TABLE IF NOT EXISTS application_settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
);

-- ===== Publication Studio =====
CREATE TABLE IF NOT EXISTS publications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id INTEGER NOT NULL,
    theme TEXT NOT NULL,
    version INTEGER DEFAULT 1,
    status TEXT DEFAULT 'draft',
    title TEXT,
    subtitle TEXT,
    author TEXT,
    meta_json TEXT,
    doc_json TEXT,
    design_json TEXT,
    layout_json TEXT,
    quality_json TEXT,
    agents_json TEXT,
    files_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT,
    approved_at TEXT,
    approved_by TEXT,
    review_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_pub_paper ON publications(paper_id);

CREATE TABLE IF NOT EXISTS design_cache (
    key TEXT PRIMARY KEY,
    payload TEXT,
    updated_at TEXT
);

-- ===== Deep Research Intelligence Engine =====
CREATE TABLE IF NOT EXISTS research_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    question TEXT,
    mode TEXT DEFAULT 'deep',
    geography TEXT,
    period TEXT,
    depth TEXT DEFAULT 'standard',
    status TEXT DEFAULT 'draft',
    quality_json TEXT,
    paper_id INTEGER,
    publication_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS research_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    step INTEGER NOT NULL,
    name TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    method TEXT,
    payload TEXT,
    error TEXT,
    started_at TEXT,
    finished_at TEXT,
    UNIQUE (project_id, step)
);
CREATE INDEX IF NOT EXISTS idx_stages_project ON research_stages(project_id, step);

CREATE TABLE IF NOT EXISTS research_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    claim TEXT NOT NULL,
    claim_type TEXT,
    source TEXT,
    source_url TEXT,
    publication_date TEXT,
    reference_period TEXT,
    method TEXT,
    section TEXT,
    status TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evidence_project ON research_evidence(project_id);
"""


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def connect(path=None) -> sqlite3.Connection:
    config.ensure_dirs()
    conn = sqlite3.connect(str(path or config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextlib.contextmanager
def session(path=None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, decl: str) -> None:
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")


def init_db(path=None) -> None:
    """Buat skema jika belum ada dan terapkan migrasi ringan yang idempoten."""
    with session(path) as conn:
        conn.executescript(SCHEMA)
        # migrasi ringan untuk database lama
        _ensure_column(conn, "news_articles", "feed_name", "TEXT")
        _ensure_column(conn, "news_articles", "manual_priority", "INTEGER DEFAULT 0")
        _ensure_column(conn, "research_analyses", "verification", "TEXT DEFAULT 'belum diverifikasi'")
        _ensure_column(conn, "research_papers", "verification", "TEXT DEFAULT 'belum diverifikasi'")
        _ensure_column(conn, "ai_request_logs", "category", "TEXT")
        for table in ("research_analyses", "research_papers"):
            _ensure_column(conn, table, "warnings", "TEXT")
            _ensure_column(conn, table, "evidence", "TEXT")
            _ensure_column(conn, table, "file_path", "TEXT")
    seed_providers(path=path)


def get_setting(key: str, default: Any = None, path=None) -> Any:
    with session(path) as conn:
        row = conn.execute("SELECT value FROM application_settings WHERE key=?", (key,)).fetchone()
    if not row or row["value"] is None:
        return default
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        return row["value"]


def set_setting(key: str, value: Any, path=None) -> None:
    payload = json.dumps(value, ensure_ascii=False)
    with session(path) as conn:
        conn.execute(
            "INSERT INTO application_settings(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, payload, now_iso()),
        )


DEFAULT_PROFILE_SETTING = {"mode": "auto", "provider": "", "model": ""}


def get_profile_config(profile: str, path=None) -> dict:
    value = get_setting(f"ai_profile_{profile}", None, path=path)
    if isinstance(value, dict):
        return {**DEFAULT_PROFILE_SETTING, **value}
    return dict(DEFAULT_PROFILE_SETTING)


def seed_providers(path=None) -> None:
    seeds = config.load_provider_seeds()
    with session(path) as conn:
        for item in seeds:
            name = item.get("name")
            if not name:
                continue
            models = item.get("models", [])
            conn.execute(
                "INSERT INTO ai_providers(name, base_url, api_key_env, models, free_tier, enabled, priority, notes, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO NOTHING",
                (
                    name,
                    item.get("base_url", ""),
                    item.get("api_key_env", ""),
                    json.dumps(models, ensure_ascii=False),
                    int(bool(item.get("free_tier", True))),
                    int(bool(item.get("enabled", True))),
                    int(item.get("priority", 100)),
                    item.get("notes", ""),
                    now_iso(),
                ),
            )
            # Migrasi model usang tanpa menimpa daftar yang sudah disesuaikan pengguna.
            legacy = item.get("legacy_models") or []
            row = conn.execute("SELECT models FROM ai_providers WHERE name=?", (name,)).fetchone()
            if legacy and row:
                try:
                    current = json.loads(row["models"])
                except (json.JSONDecodeError, TypeError):
                    current = None
                if current == legacy:
                    conn.execute(
                        "UPDATE ai_providers SET models=?, base_url=?, notes=?, updated_at=? WHERE name=?",
                        (json.dumps(models, ensure_ascii=False), item.get("base_url", ""),
                         item.get("notes", ""), now_iso(), name),
                    )


def backup_to(target, path=None):
    """Salinan database (SQLite backup API) untuk cadangan lokal."""
    from pathlib import Path

    config.ensure_dirs()
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()  # hindari sisa halaman lama pada berkas cadangan
    source = connect(path)
    destination = sqlite3.connect(str(target))
    try:
        with destination:
            source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def provider_models(row: sqlite3.Row | dict) -> list[str]:
    raw = row["models"] if isinstance(row, sqlite3.Row) else row.get("models", "[]")
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError):
        return []
    return [str(m) for m in (value or []) if str(m).strip()]
