"""Perhitungan kuantitatif deterministik untuk Deep Research Engine.

Semua angka dihitung Python dari data yang tersimpan di basis data; model bahasa tidak
diminta menghitung apa pun. Setiap fungsi mengembalikan angka beserta metode, jumlah
observasi, dan keterbatasan sehingga hasilnya dapat direproduksi.
"""
from __future__ import annotations

import math
import statistics


def _clean(rows: list[dict]) -> list[tuple[str, float]]:
    out = []
    for row in rows:
        value = row.get("value")
        if value is None:
            continue
        try:
            out.append((str(row.get("obs_date") or "")[:10], float(value)))
        except (TypeError, ValueError):
            continue
    return sorted(out)


def pct_change(previous: float, current: float) -> float | None:
    if previous in (None, 0):
        return None
    return (current - previous) / abs(previous) * 100


def growth_rates(rows: list[dict]) -> list[dict]:
    data = _clean(rows)
    result = []
    for idx in range(1, len(data)):
        rate = pct_change(data[idx - 1][1], data[idx][1])
        if rate is not None:
            result.append({"period": data[idx][0], "value": round(rate, 4),
                           "method": "perubahan persen terhadap observasi sebelumnya"})
    return result


def yoy_rates(rows: list[dict], lag: int = 1) -> list[dict]:
    data = _clean(rows)
    result = []
    for idx in range(lag, len(data)):
        rate = pct_change(data[idx - lag][1], data[idx][1])
        if rate is not None:
            result.append({"period": data[idx][0], "value": round(rate, 4),
                           "base_period": data[idx - lag][0],
                           "method": f"perubahan persen terhadap {lag} observasi sebelumnya"})
    return result


def moving_average(rows: list[dict], window: int = 3) -> list[dict]:
    data = _clean(rows)
    result = []
    for idx in range(window - 1, len(data)):
        chunk = [v for _, v in data[idx - window + 1: idx + 1]]
        result.append({"period": data[idx][0], "value": round(sum(chunk) / window, 4),
                       "method": f"rata-rata bergerak {window} observasi"})
    return result


def describe(rows: list[dict]) -> dict:
    data = _clean(rows)
    if not data:
        return {"count": 0, "note": "tidak ada observasi"}
    values = [v for _, v in data]
    peak = max(data, key=lambda item: item[1])
    trough = min(data, key=lambda item: item[1])
    return {
        "count": len(values),
        "first_period": data[0][0], "last_period": data[-1][0],
        "first": values[0], "last": values[-1],
        "mean": round(statistics.fmean(values), 4),
        "median": round(statistics.median(values), 4),
        "stdev": round(statistics.stdev(values), 4) if len(values) > 1 else 0.0,
        "min": {"period": trough[0], "value": trough[1]},
        "max": {"period": peak[0], "value": peak[1]},
        "change_last_minus_first": round(values[-1] - values[0], 4),
        "pct_change_first_to_last": round(pct_change(values[0], values[-1]), 4)
        if pct_change(values[0], values[-1]) is not None else None,
        "method": "statistik deskriptif dari observasi tersimpan",
    }


def pair_series(left: list[dict], right: list[dict]) -> list[tuple[str, float, float]]:
    a = dict(_clean(left))
    b = dict(_clean(right))
    return [(period, a[period], b[period]) for period in sorted(set(a) & set(b))]


def correlation(left: list[dict], right: list[dict]) -> dict:
    pairs = pair_series(left, right)
    if len(pairs) < 3:
        return {"n": len(pairs), "r": None,
                "note": "observasi berpasangan kurang dari 3; korelasi tidak dihitung",
                "method": "Pearson"}
    xs = [p[1] for p in pairs]
    ys = [p[2] for p in pairs]
    try:
        r = statistics.correlation(xs, ys)
    except (statistics.StatisticsError, ZeroDivisionError):
        return {"n": len(pairs), "r": None, "note": "variasi nol pada salah satu seri",
                "method": "Pearson"}
    return {
        "n": len(pairs), "r": round(r, 4),
        "period_start": pairs[0][0], "period_end": pairs[-1][0],
        "method": "koefisien korelasi Pearson",
        "caveat": "Korelasi bukan bukti kausalitas; arah sebab-akibat tidak diidentifikasi.",
    }


def ols(y_rows: list[dict], x_rows: list[dict]) -> dict:
    """Regresi linear sederhana y = a + b·x dengan galat baku dan R²."""
    pairs = pair_series(x_rows, y_rows)
    n = len(pairs)
    if n < 4:
        return {"n": n, "slope": None, "note": "observasi kurang dari 4; regresi tidak dijalankan"}
    xs = [p[1] for p in pairs]
    ys = [p[2] for p in pairs]
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return {"n": n, "slope": None, "note": "variasi x nol; regresi tidak dapat diidentifikasi"}
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    sse = sum(r * r for r in residuals)
    sst = sum((y - mean_y) ** 2 for y in ys)
    r2 = 1 - sse / sst if sst else 0.0
    dof = n - 2
    if dof > 0 and sse > 0:
        sigma2 = sse / dof
        se_slope = math.sqrt(sigma2 / sxx)
        t_stat = slope / se_slope if se_slope else None
    else:
        se_slope, t_stat = None, None
    return {
        "n": n, "slope": round(slope, 6), "intercept": round(intercept, 6),
        "r2": round(r2, 4), "se_slope": round(se_slope, 6) if se_slope else None,
        "t_stat": round(t_stat, 3) if t_stat else None,
        "period_start": pairs[0][0], "period_end": pairs[-1][0],
        "method": "ordinary least squares dua variabel",
        "caveat": ("Regresi dua variabel tidak mengendalikan variabel perancu, autokorelasi, "
                   "atau akar unit. Koefisien tidak boleh ditafsirkan sebagai efek kausal."),
    }


def turning_points(rows: list[dict]) -> list[dict]:
    data = _clean(rows)
    points = []
    for idx in range(1, len(data) - 1):
        prev, cur, nxt = data[idx - 1][1], data[idx][1], data[idx + 1][1]
        if cur > prev and cur > nxt:
            points.append({"period": data[idx][0], "value": cur, "type": "puncak lokal"})
        elif cur < prev and cur < nxt:
            points.append({"period": data[idx][0], "value": cur, "type": "palung lokal"})
    return points[:10]


def analyse_indicator(indicator: dict, rows: list[dict]) -> dict:
    """Ringkasan kuantitatif satu indikator, siap dikutip di makalah."""
    summary = describe(rows)
    return {
        "code": indicator.get("code"),
        "name": indicator.get("name"),
        "country": indicator.get("country"),
        "unit": indicator.get("unit"),
        "frequency": indicator.get("frequency"),
        "provider": indicator.get("provider"),
        "source_url": indicator.get("source_url"),
        "summary": summary,
        "growth": growth_rates(rows)[-6:],
        "turning_points": turning_points(rows),
        "observations_used": summary.get("count", 0),
    }