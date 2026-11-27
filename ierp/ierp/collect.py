"""Kolektor RSS: normalisasi URL, deduplikasi, penyimpanan metadata berita."""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import requests

from ierp import classify, config, db

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source")
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def normalize_url(url: str) -> str:
    """Hapus parameter pelacakan dan fragmen agar URL sama dikenali sebagai duplikat."""
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(TRACKING_PREFIXES) and not k.lower().startswith(("utm_",))
    ]
    netloc = parts.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower() or "https", netloc, path, urlencode(query), ""))


def clean_text(value: str | None, limit: int = 900) -> str:
    if not value:
        return ""
    text = html.unescape(TAG_RE.sub(" ", value))
    text = WS_RE.sub(" ", text).strip()
    return text[:limit].strip()


def _entry_date(entry) -> str | None:
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        value = getattr(entry, attr, None)
        if value:
            try:
                return dt.datetime(*value[:6], tzinfo=dt.timezone.utc).isoformat()
            except (TypeError, ValueError):
                continue
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, None)
        if raw:
            return raw
    return None


def _dedupe_hash(url_norm: str, title: str, source: str) -> str:
    basis = url_norm or f"{title.strip().lower()}|{source.strip().lower()}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]


def fetch_feed(url: str, timeout: int | None = None) -> feedparser.FeedParserDict:
    response = requests.get(
        url,
        timeout=timeout or config.REQUEST_TIMEOUT,
        headers={"User-Agent": config.USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"},
    )
    response.raise_for_status()
    return feedparser.parse(response.content)


def _insert_article(conn, feed: dict, entry, fetched_at: str) -> bool:
    link = (getattr(entry, "link", "") or "").strip()
    title = clean_text(getattr(entry, "title", ""), 400)
    if not title:
        return False
    url_norm = normalize_url(link)
    source_name = clean_text(feed.get("name", ""), 160)
    description = clean_text(
        getattr(entry, "summary", None) or getattr(entry, "description", None), 900
    )
    published_at = _entry_date(entry)
    category, scores = classify.classify(title, description)
    region = feed.get("region", "Global")
    score_value, reason = classify.score(
        title, description, source_name, published_at, category, region,
        category_raw_score=scores.get(category, 0),
    )
    dedupe = _dedupe_hash(url_norm, title, source_name)
    duplicate = conn.execute(
        "SELECT id FROM news_articles WHERE dedupe_hash=? "
        "OR (lower(title)=? AND lower(coalesce(source,''))=?)",
        (dedupe, title.lower(), source_name.lower()),
    ).fetchone()
    if duplicate:
        return False
    conn.execute(
        """INSERT INTO news_articles
        (dedupe_hash, title, url, url_normalized, source, source_type, category, region,
         published_at, fetched_at, description, relevance_score, score_reason, feed_name)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            dedupe, title, link or url_norm, url_norm, source_name,
            feed.get("source_type", "official"), category, region, published_at,
            fetched_at, description, score_value, reason, feed.get("name", ""),
        ),
    )
    return True


def collect_all(feeds: list[dict] | None = None, path=None) -> dict:
    """Ambil seluruh feed aktif. Kegagalan satu feed tidak menghentikan yang lain."""
    feeds = config.load_feeds() if feeds is None else feeds
    enabled = [f for f in feeds if f.get("enabled", True)]
    fetched_at = db.now_iso()
    stats = {
        "feeds_total": len(enabled),
        "feeds_disabled": len(feeds) - len(enabled),
        "feeds_ok": 0,
        "feeds_failed": 0,
        "new": 0,
        "duplicates": 0,
        "errors": [],
        "started_at": fetched_at,
    }
    with db.session(path) as conn:
        for feed in enabled:
            try:
                parsed = fetch_feed(feed["url"])
                entries = getattr(parsed, "entries", []) or []
                if not entries:
                    stats["feeds_failed"] += 1
                    stats["errors"].append({"feed": feed["name"], "error": "tidak ada entri / feed tidak valid"})
                    continue
                before = stats["new"]
                for entry in entries:
                    if _insert_article(conn, feed, entry, fetched_at):
                        stats["new"] += 1
                    else:
                        stats["duplicates"] += 1
                stats["feeds_ok"] += 1
                if stats["new"] == before and not entries:
                    stats["errors"].append({"feed": feed["name"], "error": "kosong"})
            except requests.RequestException as exc:
                stats["feeds_failed"] += 1
                stats["errors"].append({"feed": feed["name"], "error": f"HTTP: {exc}"})
            except Exception as exc:  # feed rusak / XML tidak valid
                stats["feeds_failed"] += 1
                stats["errors"].append({"feed": feed["name"], "error": f"{type(exc).__name__}: {exc}"})
        conn.commit()
    return stats


def recategorize_all(path=None) -> int:
    """Hitung ulang kategori dan skor (berguna setelah aturan diubah)."""
    updated = 0
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM news_articles").fetchall()
        for row in rows:
            category, scores = classify.classify(row["title"], row["description"])
            score_value, reason = classify.score(
                row["title"], row["description"], row["source"], row["published_at"],
                category, row["region"], category_raw_score=scores.get(category, 0),
            )
            conn.execute(
                "UPDATE news_articles SET category=?, relevance_score=?, score_reason=? WHERE id=?",
                (category, score_value, reason, row["id"]),
            )
            updated += 1
        conn.commit()
    return updated
