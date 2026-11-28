"""Konektor data ekonomi: World Bank (tanpa kunci), FRED (kunci opsional), impor CSV resmi.

Nilai hanya disimpan apa adanya dari sumber. Tidak ada angka yang dibuat atau diinterpolasi.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
from typing import Iterable

import requests

from ierp import config, db

COUNTRIES = {
    "WLD": "Dunia",
    "IDN": "Indonesia",
    "USA": "Amerika Serikat",
    "EUU": "Uni Eropa",
    "CHN": "Tiongkok",
    "JPN": "Jepang",
    "IND": "India",
    "SGP": "Singapura",
    "MYS": "Malaysia",
    "THA": "Thailand",
    "VNM": "Vietnam",
    "PHL": "Filipina",
    "GBR": "Inggris",
    "KOR": "Korea Selatan",
}

# Indikator World Bank yang relevan untuk riset makro.
WORLD_BANK_SERIES = [
    {"code": "NY.GDP.MKTP.KD.ZG", "name": "Pertumbuhan PDB (harga konstan)", "unit": "% tahunan", "freq": "annual"},
    {"code": "NY.GDP.PCAP.CD", "name": "PDB per kapita (USD berlaku)", "unit": "USD", "freq": "annual"},
    {"code": "FP.CPI.TOTL.ZG", "name": "Inflasi harga konsumen", "unit": "% tahunan", "freq": "annual"},
    {"code": "SL.UEM.TOTL.ZS", "name": "Tingkat pengangguran (ILO)", "unit": "% angkatan kerja", "freq": "annual"},
    {"code": "GC.DOD.TOTL.GD.ZS", "name": "Utang pemerintah pusat", "unit": "% PDB", "freq": "annual"},
    {"code": "NE.CON.GOVT.ZS", "name": "Konsumsi pemerintah (belanja pemerintah)", "unit": "% PDB", "freq": "annual"},
    {"code": "NE.RSB.GNFS.ZS", "name": "Neraca perdagangan barang dan jasa", "unit": "% PDB", "freq": "annual"},
    {"code": "BN.CAB.XOKA.GD.ZS", "name": "Neraca transaksi berjalan", "unit": "% PDB", "freq": "annual"},
    {"code": "NE.GDI.TOTL.ZS", "name": "Pembentukan modal bruto", "unit": "% PDB", "freq": "annual"},
    {"code": "FR.INR.LEND", "name": "Suku bunga pinjaman", "unit": "% tahunan", "freq": "annual"},
    {"code": "PA.NUS.FCRF", "name": "Kurs resmi (LCU per USD)", "unit": "mata uang lokal/USD", "freq": "annual"},
]

FRED_SERIES = [
    {"code": "FEDFUNDS", "name": "Federal Funds Rate efektif", "unit": "%", "freq": "monthly"},
    {"code": "CPIAUCSL", "name": "CPI AS (indeks, 1982-84=100)", "unit": "indeks", "freq": "monthly"},
    {"code": "UNRATE", "name": "Tingkat pengangguran AS", "unit": "%", "freq": "monthly"},
    {"code": "PAYEMS", "name": "Nonfarm payrolls AS", "unit": "ribu orang", "freq": "monthly"},
    {"code": "GDPC1", "name": "PDB riil AS", "unit": "miliar USD (2017)", "freq": "quarterly"},
    {"code": "DGS10", "name": "Yield US Treasury 10 tahun", "unit": "%", "freq": "daily"},
    {"code": "INDPRO", "name": "Produksi industri AS", "unit": "indeks", "freq": "monthly"},
]

CATEGORY_SERIES = {
    "Inflation": ["FP.CPI.TOTL.ZG", "CPIAUCSL"],
    "Monetary Policy": ["FR.INR.LEND", "FEDFUNDS"],
    "Labor Market": ["SL.UEM.TOTL.ZS", "UNRATE", "PAYEMS"],
    "GDP and Growth": ["NY.GDP.MKTP.KD.ZG", "NY.GDP.PCAP.CD", "GDPC1"],
    "Fiscal Policy": ["GC.DOD.TOTL.GD.ZS"],
    "Trade": ["NE.RSB.GNFS.ZS", "BN.CAB.XOKA.GD.ZS"],
    "Foreign Exchange": ["PA.NUS.FCRF"],
    "Financial Markets": ["DGS10"],
}


class DataSourceError(RuntimeError):
    pass


def _upsert_indicator(conn, code: str, name: str, country: str, unit: str, freq: str,
                      provider: str, source_url: str, notes: str = "") -> int:
    conn.execute(
        """INSERT INTO economic_indicators(code, name, country, unit, frequency, provider, source_url, notes, updated_at)
        VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(code) DO UPDATE SET name=excluded.name, unit=excluded.unit,
            frequency=excluded.frequency, source_url=excluded.source_url, updated_at=excluded.updated_at""",
        (code, name, country, unit, freq, provider, source_url, notes, db.now_iso()),
    )
    row = conn.execute("SELECT id FROM economic_indicators WHERE code=?", (code,)).fetchone()
    return int(row["id"])


def _store_observations(conn, indicator_id: int, rows: Iterable[tuple[str, float | None]],
                        source_url: str) -> int:
    retrieved = db.now_iso()
    count = 0
    for obs_date, value in rows:
        if value is None:
            continue
        conn.execute(
            """INSERT INTO indicator_observations(indicator_id, obs_date, value, published_at, retrieved_at, source_url)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(indicator_id, obs_date) DO UPDATE SET value=excluded.value,
                retrieved_at=excluded.retrieved_at, source_url=excluded.source_url""",
            (indicator_id, obs_date, value, None, retrieved, source_url),
        )
        count += 1
    return count


def fetch_worldbank(indicator_code: str, country: str = "WLD",
                    start_year: int = 2000, end_year: int | None = None) -> list[tuple[str, float]]:
    end_year = end_year or dt.date.today().year
    url = (
        f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator_code}"
        f"?format=json&per_page=500&date={start_year}:{end_year}"
    )
    response = requests.get(url, timeout=config.REQUEST_TIMEOUT + 10,
                            headers={"User-Agent": config.USER_AGENT})
    if response.status_code != 200:
        raise DataSourceError(f"World Bank HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise DataSourceError("World Bank: respons bukan JSON") from exc
    if not isinstance(payload, list) or len(payload) < 2 or payload[1] is None:
        raise DataSourceError("World Bank: indikator atau negara tidak tersedia")
    rows = []
    for item in payload[1]:
        value = item.get("value")
        if value is None:
            continue
        rows.append((f"{item['date']}-12-31", float(value)))
    rows.sort(key=lambda r: r[0])
    return rows


def sync_worldbank(countries: list[str] | None = None, codes: list[str] | None = None,
                   path=None) -> dict:
    countries = countries or ["WLD", "IDN", "USA"]
    codes = codes or [s["code"] for s in WORLD_BANK_SERIES]
    meta = {s["code"]: s for s in WORLD_BANK_SERIES}
    stats = {"stored": 0, "errors": [], "indicators": 0}
    with db.session(path) as conn:
        for country in countries:
            country_name = COUNTRIES.get(country, country)
            for code in codes:
                if code not in meta:
                    continue
                series = meta[code]
                url = f"https://api.worldbank.org/v2/country/{country}/indicator/{code}"
                try:
                    rows = fetch_worldbank(code, country)
                except (requests.RequestException, DataSourceError) as exc:
                    stats["errors"].append({"indicator": code, "country": country, "error": str(exc)})
                    continue
                indicator_code = f"WB:{code}:{country}"
                indicator_id = _upsert_indicator(
                    conn, indicator_code, series["name"], country_name, series["unit"],
                    series["freq"], "World Bank", url,
                    "Sumber: World Bank Open Data (data.worldbank.org)",
                )
                stats["stored"] += _store_observations(conn, indicator_id, rows, url)
                stats["indicators"] += 1
        conn.commit()
    return stats


def fetch_fred(series_id: str, api_key: str, start: str = "2000-01-01") -> list[tuple[str, float]]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id, "api_key": api_key, "file_type": "json",
        "observation_start": start,
    }
    response = requests.get(url, params=params, timeout=config.REQUEST_TIMEOUT + 10,
                            headers={"User-Agent": config.USER_AGENT})
    if response.status_code != 200:
        raise DataSourceError(f"FRED HTTP {response.status_code}")
    payload = response.json()
    rows = []
    for item in payload.get("observations", []):
        raw = item.get("value")
        if raw in (None, "", "."):
            continue  # FRED menandai data hilang dengan "."
        try:
            rows.append((item["date"], float(raw)))
        except (KeyError, ValueError):
            continue
    return rows


def sync_fred(series: list[str] | None = None, path=None) -> dict:
    api_key = config.env("FRED_API_KEY")
    if not api_key:
        return {"skipped": True, "reason": "FRED_API_KEY tidak diset (opsional)", "stored": 0, "errors": []}
    series = series or [s["code"] for s in FRED_SERIES]
    meta = {s["code"]: s for s in FRED_SERIES}
    stats = {"stored": 0, "errors": [], "indicators": 0}
    with db.session(path) as conn:
        for code in series:
            if code not in meta:
                continue
            item = meta[code]
            url = f"https://fred.stlouisfed.org/series/{code}"
            try:
                rows = fetch_fred(code, api_key)
            except (requests.RequestException, DataSourceError) as exc:
                stats["errors"].append({"indicator": code, "error": str(exc)})
                continue
            indicator_id = _upsert_indicator(
                conn, f"FRED:{code}", item["name"], "Amerika Serikat", item["unit"],
                item["freq"], "FRED", url, "Sumber: FRED, Federal Reserve Bank of St. Louis",
            )
            stats["stored"] += _store_observations(conn, indicator_id, rows, url)
            stats["indicators"] += 1
        conn.commit()
    return stats


def import_csv(path, indicator_code: str, name: str, country: str, unit: str,
               frequency: str, provider: str, source_url: str = "", db_path=None) -> dict:
    """Impor data resmi yang diunduh pengguna (BPS, Bank Indonesia, dll).

    Format: kolom `date` (YYYY-MM-DD atau YYYY) dan `value`.
    """
    rows: list[tuple[str, float]] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "date" not in reader.fieldnames or "value" not in reader.fieldnames:
            raise DataSourceError("CSV harus memiliki kolom 'date' dan 'value'")
        for record in reader:
            raw_date = (record.get("date") or "").strip()
            raw_value = (record.get("value") or "").strip().replace(",", ".")
            if not raw_date or not raw_value:
                continue
            if len(raw_date) == 4:
                raw_date = f"{raw_date}-12-31"
            try:
                dt.date.fromisoformat(raw_date)
                value = float(raw_value)
            except ValueError:
                continue
            rows.append((raw_date, value))
    if not rows:
        raise DataSourceError("Tidak ada baris valid pada CSV")
    with db.session(db_path) as conn:
        indicator_id = _upsert_indicator(
            conn, indicator_code, name, country, unit, frequency, provider, source_url,
            "Diimpor manual dari berkas CSV resmi",
        )
        stored = _store_observations(conn, indicator_id, rows, source_url)
        conn.commit()
    return {"stored": stored, "indicator": indicator_code}


def latest_observations(conn, limit: int = 12) -> list[dict]:
    rows = conn.execute(
        """SELECT i.name, i.country, i.unit, i.provider, i.source_url, o.obs_date, o.value
        FROM indicator_observations o JOIN economic_indicators i ON i.id = o.indicator_id
        ORDER BY i.name, o.obs_date DESC"""
    ).fetchall()
    seen: dict[tuple, dict] = {}
    for row in rows:
        key = (row["name"], row["country"])
        if key not in seen:
            seen[key] = dict(row)
    return list(seen.values())[:limit]


def related_indicators(conn, category: str | None, limit: int = 6) -> list[dict]:
    codes = CATEGORY_SERIES.get(category or "", [])
    results: list[dict] = []
    for code in codes:
        rows = conn.execute(
            """SELECT i.name, i.country, i.unit, i.provider, i.source_url, o.obs_date, o.value
            FROM indicator_observations o JOIN economic_indicators i ON i.id = o.indicator_id
            WHERE i.code LIKE ? ORDER BY o.obs_date DESC LIMIT 3""",
            (f"%{code}%",),
        ).fetchall()
        results.extend(dict(r) for r in rows)
    if not results:
        results = latest_observations(conn, limit)
    return results[:limit]


def freshness_warning(obs_date: str | None, max_days: int = 500) -> str | None:
    if not obs_date:
        return "Tanggal observasi tidak tersedia."
    try:
        when = dt.date.fromisoformat(obs_date[:10])
    except ValueError:
        return "Tanggal observasi tidak valid."
    age = (dt.date.today() - when).days
    if age > max_days:
        return f"Data berumur {age} hari; periksa apakah ada rilis yang lebih baru."
    return None


def fred_key_available() -> bool:
    return bool(os.getenv("FRED_API_KEY", "").strip())
