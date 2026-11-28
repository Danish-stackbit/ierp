"""Konfigurasi global IERP: path, environment, dan pemuatan feed."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
DB_DIR = DATA_DIR / "database"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
EXPORT_DIR = DATA_DIR / "exports"
RESEARCH_DIR = ROOT / "research"
DAILY_DIR = RESEARCH_DIR / "daily_briefs"
ANALYSIS_DIR = RESEARCH_DIR / "news_analysis"
PAPER_DIR = RESEARCH_DIR / "research_papers"
REPORT_DIR = ROOT / "reports"
CONFIG_DIR = ROOT / "config"

FEEDS_FILE = CONFIG_DIR / "feeds.json"
PROVIDERS_FILE = CONFIG_DIR / "ai_providers.json"

load_dotenv(ROOT / ".env")


def _load_streamlit_secrets() -> None:
    """Salin kunci dari Streamlit Cloud (menu Secrets) ke environment variable.

    Di Streamlit Community Cloud tidak ada berkas .env, jadi kunci diletakkan di
    menu *Secrets*. Nilai yang sudah ada di environment tidak pernah ditimpa, dan
    ketika aplikasi dijalankan lokal (tanpa berkas secrets) fungsi ini tidak
    melakukan apa pun.
    """
    try:
        import streamlit as st

        secrets = dict(st.secrets)
    except Exception:  # streamlit tidak ada / berkas secrets belum dibuat
        return
    for key, value in secrets.items():
        if isinstance(value, str) and key not in os.environ:
            os.environ[key] = value.strip()


_load_streamlit_secrets()

DB_PATH = Path(os.getenv("IERP_DB", str(DB_DIR / "ierp.db")))
USER_AGENT = os.getenv(
    "IERP_USER_AGENT",
    "IERP/1.0 (independent economic research; local use)",
)
REQUEST_TIMEOUT = int(os.getenv("IERP_HTTP_TIMEOUT", "20"))

CATEGORIES = [
    "Monetary Policy",
    "Inflation",
    "Labor Market",
    "GDP and Growth",
    "Fiscal Policy",
    "Trade",
    "Foreign Exchange",
    "Banking",
    "Financial Markets",
    "Commodities",
    "Geopolitics and Economic Risk",
    "Indonesia",
    "Southeast Asia",
    "Other",
]

CATEGORY_ID = {
    "Monetary Policy": "Kebijakan Moneter",
    "Inflation": "Inflasi",
    "Labor Market": "Pasar Tenaga Kerja",
    "GDP and Growth": "PDB dan Pertumbuhan",
    "Fiscal Policy": "Kebijakan Fiskal",
    "Trade": "Perdagangan",
    "Foreign Exchange": "Nilai Tukar",
    "Banking": "Perbankan",
    "Financial Markets": "Pasar Keuangan",
    "Commodities": "Komoditas",
    "Geopolitics and Economic Risk": "Geopolitik dan Risiko Ekonomi",
    "Indonesia": "Indonesia",
    "Southeast Asia": "Asia Tenggara",
    "Other": "Lainnya",
}

AI_PROFILES = [
    "FAST_SUMMARY",
    "DEEP_RESEARCH",
    "STRUCTURED_EXTRACTION",
    "LONG_REPORT",
    "GENERAL_ANALYSIS",
]


def ensure_dirs() -> None:
    for d in (
        DATA_DIR,
        DB_DIR,
        RAW_DIR,
        PROCESSED_DIR,
        EXPORT_DIR,
        RESEARCH_DIR,
        DAILY_DIR,
        ANALYSIS_DIR,
        PAPER_DIR,
        REPORT_DIR,
        CONFIG_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


def load_feeds() -> list[dict]:
    if not FEEDS_FILE.exists():
        return []
    try:
        data = json.loads(FEEDS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"config/feeds.json tidak valid: {exc}") from exc
    feeds = data.get("feeds", data if isinstance(data, list) else [])
    cleaned = []
    for feed in feeds:
        if not feed.get("url") or not feed.get("name"):
            continue
        cleaned.append(
            {
                "name": str(feed["name"]).strip(),
                "url": str(feed["url"]).strip(),
                "category": str(feed.get("category", "Other")),
                "region": str(feed.get("region", "Global")),
                "source_type": str(feed.get("source_type", "official")),
                "enabled": bool(feed.get("enabled", True)),
            }
        )
    return cleaned


def load_provider_seeds() -> list[dict]:
    if not PROVIDERS_FILE.exists():
        return []
    try:
        data = json.loads(PROVIDERS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"config/ai_providers.json tidak valid: {exc}") from exc
    return data.get("providers", [])


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()
