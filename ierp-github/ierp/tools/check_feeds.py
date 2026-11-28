"""Utilitas: periksa kesehatan feed RSS pada config/feeds.json.

Jalankan: python tools/check_feeds.py
Berguna saat sebuah sumber resmi mengubah URL feed-nya.
"""
from __future__ import annotations

import concurrent.futures
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import feedparser
import requests

from ierp import config


def check(name: str, url: str) -> tuple[str, str, str]:
    try:
        response = requests.get(url, timeout=20, headers={"User-Agent": config.USER_AGENT})
        if response.status_code != 200:
            return name, url, f"HTTP {response.status_code}"
        parsed = feedparser.parse(response.content)
        count = len(getattr(parsed, "entries", []) or [])
        return name, url, f"OK {count} entri" if count else "kosong"
    except Exception as exc:  # noqa: BLE001 - diagnostik
        return name, url, f"{type(exc).__name__}: {exc}"


def main() -> None:
    feeds = config.load_feeds()
    verbose = "--all" in sys.argv
    targets = [f for f in feeds if f.get("enabled") or verbose]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(check, f["name"], f["url"]) for f in targets]
        for future in concurrent.futures.as_completed(futures):
            name, url, status = future.result()
            print(f"{status:>22}  {name:<38} {url}")


if __name__ == "__main__":
    main()
