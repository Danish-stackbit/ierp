"""Visualisasi data Publication Studio.

Grafik selalu dibangun dari nilai yang benar-benar tersimpan di basis data IERP
(``paper_claims`` atau ``indicator_observations``). Tidak ada angka contoh, tidak ada
interpolasi, dan setiap grafik membawa judul, satuan, periode acuan, serta catatan sumber.

Satu spesifikasi grafik dirender tiga kali dari geometri yang sama:
* SVG (WeasyPrint / pratinjau HTML),
* Drawing ReportLab (jalur PDF tanpa dependensi sistem),
* figure Plotly (pratinjau interaktif di Streamlit).
"""
from __future__ import annotations

import hashlib
import html
import math
import re
from typing import Iterable

from ierp import db
from ierp.verification import to_number

WIDTH = 640
HEIGHT = 300
PAD_L, PAD_R, PAD_T, PAD_B = 62, 18, 40, 54


# ------------------------------------------------------------------ utilitas
def _fmt(value: float, unit: str = "") -> str:
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if abs(value) < 1000 else f"{value:,.0f}"
    text = text.replace(",", "\u00a0")
    if unit in ("%", "% tahunan", "% PDB", "% angkatan kerja", "% perubahan"):
        return f"{text}%"
    return text


def _tick_values(lo: float, hi: float, count: int = 4) -> list[float]:
    if hi == lo:
        hi = lo + 1.0
    raw = (hi - lo) / count
    magnitude = 10 ** math.floor(math.log10(abs(raw))) if raw else 1
    step = max(magnitude, round(raw / magnitude) * magnitude or magnitude)
    start = math.floor(lo / step) * step
    ticks = []
    value = start
    while value <= hi + step * 0.5 and len(ticks) < 12:
        ticks.append(round(value, 4))
        value += step
    return ticks


def _short(text: str, limit: int = 34) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _signed_summary(values: Iterable[float]) -> str:
    vals = list(values)
    if not vals:
        return "tidak ada nilai"
    positives = sum(1 for v in vals if v > 0)
    return f"{len(vals)} observasi · {positives} positif · {len(vals) - positives} negatif/nol"


# --------------------------------------------------------------- pembuat grafik
def chart_from_series(indicator: dict, observations: list[dict], limit: int = 18) -> dict:
    rows = [o for o in observations if o.get("value") is not None][-limit:]
    labels = [str(o.get("obs_date") or "")[:10] for o in rows]
    values = [float(o["value"]) for o in rows]
    spec = {
        "id": "chart-" + hashlib.sha1(
            f"{indicator.get('code')}|{labels[0] if labels else ''}|{labels[-1] if labels else ''}".encode()
        ).hexdigest()[:8],
        "kind": "line",
        "title": f"{indicator.get('name')} — {indicator.get('country')}",
        "unit": indicator.get("unit") or "",
        "period": f"{labels[0]} – {labels[-1]}" if labels else "tidak tersedia",
        "labels": labels,
        "series": [{"name": indicator.get("name") or "nilai", "values": values}],
        "source_note": (
            f"Sumber: {indicator.get('provider')} — {indicator.get('source_url') or 'URL tidak tersedia'}. "
            f"Frekuensi {indicator.get('frequency') or 'tidak diketahui'}; nilai disimpan apa adanya "
            "dari basis data IERP."
        ),
        "indicator_code": indicator.get("code"),
        "data_points": len(values),
        "table": {
            "caption": f"Data grafik: {indicator.get('name')} ({indicator.get('unit')})",
            "columns": ["Periode", f"Nilai ({indicator.get('unit') or 'satuan tidak diketahui'})"],
            "rows": [[label, f"{value:g}"] for label, value in zip(labels, values)],
            "source": indicator.get("source_url") or "",
        },
    }
    return spec


def chart_from_claims(claims: list[dict], unit: str, topic_label: str = "") -> dict | None:
    rows = []
    for claim in claims:
        if (claim.get("unit") or "") != unit:
            continue
        value = to_number(claim.get("reported_value"))
        if value is None:
            continue
        label = _short(f"{claim.get('indicator')} ({claim.get('reference_period') or 'periode tidak dicantumkan'})")
        rows.append((label, value, claim))
    if len(rows) < 2:
        return None
    rows = rows[:12]
    spec = {
        "id": "chart-" + hashlib.sha1(
            ("claims|" + unit + "|" + "|".join(f"{r[0]}={r[1]}" for r in rows)).encode()
        ).hexdigest()[:8],
        "kind": "hbar",
        "title": f"Nilai indikator terverifikasi (satuan: {unit})" + (f" — {topic_label}" if topic_label else ""),
        "unit": unit,
        "period": "; ".join(sorted({str(c.get("reference_period") or "-") for _, _, c in rows})),
        "labels": [r[0] for r in rows],
        "series": [{"name": unit, "values": [r[1] for r in rows]}],
        "source_note": (
            "Sumber: rilis primer yang tercatat pada tabel verifikasi IERP (nilai dibaca ulang "
            "oleh mesin verifikasi). Setiap batang memakai periode acuannya sendiri — perhatikan "
            "label periode; angka dengan periode berbeda tidak boleh dijumlahkan."
        ),
        "data_points": len(rows),
        "table": {
            "caption": f"Data grafik: nilai indikator ({unit})",
            "columns": ["Indikator (periode)", f"Nilai ({unit})", "Status verifikasi"],
            "rows": [[r[0], f"{r[1]:g}", str(r[2].get("status") or "-")] for r in rows],
            "source": "",
        },
    }
    return spec


def build_charts(paper: dict, claims: list[dict] | None = None, limit: int = 3,
                 path=None) -> list[dict]:
    """Pilih grafik yang benar-benar didukung data tersimpan untuk satu makalah."""
    charts: list[dict] = []
    claims = claims or []
    units: dict[str, int] = {}
    for claim in claims:
        if claim.get("unit") and to_number(claim.get("reported_value")) is not None:
            units[claim["unit"]] = units.get(claim["unit"], 0) + 1
    for unit, count in sorted(units.items(), key=lambda kv: -kv[1]):
        if count < 2:
            continue
        chart = chart_from_claims(claims, unit, paper.get("category") or "")
        if chart:
            charts.append(chart)
        if len(charts) >= limit:
            return charts

    # Seri waktu dari indikator tersimpan, dipilih menurut kategori makalah.
    from ierp import econ

    codes = econ.CATEGORY_SERIES.get(paper.get("category") or "", [])
    if not codes:
        return charts
    with db.session(path) as conn:
        rows = conn.execute(
            "SELECT id, code, name, country, unit, frequency, provider, source_url "
            "FROM economic_indicators ORDER BY country, code"
        ).fetchall()
        for indicator in rows:
            if len(charts) >= limit:
                break
            wb_code = str(indicator["code"]).split(":")[1] if ":" in str(indicator["code"]) else ""
            if wb_code not in codes or indicator["country"] not in ("Amerika Serikat", "Indonesia", "Dunia"):
                continue
            obs = conn.execute(
                "SELECT obs_date, value FROM indicator_observations WHERE indicator_id=? "
                "AND value IS NOT NULL ORDER BY obs_date",
                (indicator["id"],),
            ).fetchall()
            if len(obs) < 5:
                continue
            charts.append(chart_from_series(dict(indicator), [dict(o) for o in obs]))
    return charts[:limit]


# ------------------------------------------------------------------ geometri
def _scale(spec: dict, width: int, height: int) -> tuple[list[float], float, float, list[float]]:
    values = [v for series in spec.get("series", []) for v in series.get("values", []) if v is not None]
    if not values:
        values = [0.0, 1.0]
    lo, hi = min(min(values), 0.0), max(max(values), 0.0)
    ticks = _tick_values(lo, hi, 4)
    lo, hi = min(ticks[0], lo), max(ticks[-1], hi)
    if hi == lo:
        hi = lo + 1
    return ticks, lo, hi


def chart_primitives(spec: dict, width: int = WIDTH, height: int = HEIGHT,
                     ink: str = "#111111", muted: str = "#555555",
                     rule: str = "#c8c8c8", panel: str = "#ffffff",
                     accent: str = "#333333", palette: list[str] | None = None) -> list[dict]:
    """Geometri grafik netral: dipakai bersama oleh renderer SVG dan ReportLab."""
    palette = palette or [accent]
    prims: list[dict] = [{"type": "rect", "x": 0, "y": 0, "w": width, "h": height, "fill": panel}]
    prims.append({"type": "text", "x": PAD_L, "y": 20, "text": _short(spec.get("title", ""), 92),
                  "size": 11, "fill": ink, "bold": True})
    subtitle = f"Satuan: {spec.get('unit') or 'tidak dicantumkan'} · Periode: {spec.get('period') or '-'}"
    prims.append({"type": "text", "x": PAD_L, "y": 34, "text": _short(subtitle, 110),
                  "size": 8, "fill": muted})
    plot_h = height - PAD_T - PAD_B
    plot_w = width - PAD_L - PAD_R
    top = PAD_T + 12
    ticks, lo, hi = _scale(spec, width, height)

    def y_of(value: float) -> float:
        return top + plot_h - (value - lo) / (hi - lo) * plot_h

    for tick in ticks:
        y = y_of(tick)
        prims.append({"type": "line", "x1": PAD_L, "y1": y, "x2": PAD_L + plot_w, "y2": y,
                      "stroke": rule, "width": 0.5})
        prims.append({"type": "text", "x": PAD_L - 6, "y": y + 3, "text": _short(_fmt(tick), 12),
                      "size": 7.5, "fill": muted, "anchor": "end"})
    prims.append({"type": "line", "x1": PAD_L, "y1": top + plot_h, "x2": PAD_L + plot_w,
                  "y2": top + plot_h, "stroke": rule, "width": 0.8})

    labels = spec.get("labels", [])
    series = spec.get("series", [])
    if spec.get("kind") == "hbar":
        return _hbar_primitives(spec, width, height, ink=ink, muted=muted, rule=rule,
                                panel=panel, palette=palette)
    if spec.get("kind") == "bar":
        values = series[0].get("values", []) if series else []
        count = max(len(values), 1)
        slot = plot_w / count
        bar_w = min(slot * 0.62, 48)
        for idx, value in enumerate(values):
            x = PAD_L + slot * idx + (slot - bar_w) / 2
            y0, y1 = y_of(0), y_of(value)
            prims.append({"type": "rect", "x": x, "y": min(y0, y1), "w": bar_w,
                          "h": abs(y1 - y0) or 1, "fill": palette[idx % len(palette)]})
            prims.append({"type": "text", "x": x + bar_w / 2, "y": (min(y0, y1) - 4),
                          "text": _fmt(value), "size": 7.5, "fill": ink, "anchor": "middle"})
            label = labels[idx] if idx < len(labels) else ""
            # Label dipendekkan agar tidak bertumpuk pada PDF (ReportLab tidak memutar teks).
            prims.append({"type": "text", "x": x + bar_w / 2, "y": top + plot_h + 12,
                          "text": _short(label, 14), "size": 6.6, "fill": muted,
                          "anchor": "middle"})
        prims.append({"type": "text", "x": PAD_L, "y": height - 8,
                      "text": _short(spec.get("source_note", ""), 150), "size": 6.6, "fill": muted})
        return prims

    count = max(len(labels), 1)
    step = plot_w / max(count - 1, 1)
    for s_idx, line in enumerate(series[:3]):
        points = []
        for idx, value in enumerate(line.get("values", [])):
            if value is None:
                continue
            points.append((PAD_L + step * idx, y_of(float(value))))
        color = palette[s_idx % len(palette)]
        if len(points) > 1:
            prims.append({"type": "polyline", "points": points, "stroke": color, "width": 1.8})
        for point in points[-12:]:
            prims.append({"type": "circle", "cx": point[0], "cy": point[1], "r": 2.1, "fill": color})
        if len(points) == 1:
            prims.append({"type": "text", "x": points[0][0], "y": points[0][1] - 6,
                          "text": _fmt(line["values"][0]), "size": 7, "fill": color})
    keep = max(1, count // 7)
    for idx, label in enumerate(labels):
        if idx % keep and idx != count - 1:
            continue
        prims.append({"type": "text", "x": PAD_L + step * idx, "y": top + plot_h + 14,
                      "text": _short(label, 12), "size": 7, "fill": muted, "anchor": "middle"})
    prims.append({"type": "text", "x": PAD_L, "y": height - 8,
                  "text": _short(spec.get("source_note", ""), 150), "size": 6.6, "fill": muted})
    return prims


def _hbar_primitives(spec: dict, width: int, height: int, ink: str = "#111111",
                     muted: str = "#555555", rule: str = "#c8c8c8", panel: str = "#ffffff",
                     palette: list[str] | None = None) -> list[dict]:
    """Batang horizontal: label indikator panjang tetap terbaca tanpa rotasi."""
    palette = palette or ["#333333"]
    prims: list[dict] = [{"type": "rect", "x": 0, "y": 0, "w": width, "h": height, "fill": panel}]
    label_w = max(120, int(width * 0.36))
    left = label_w + 14
    right = width - 64
    top = PAD_T + 4
    bottom = height - PAD_B
    prims.append({"type": "text", "x": 14, "y": 20, "text": _short(spec.get("title", ""), 80),
                  "size": 11, "fill": ink, "bold": True})
    prims.append({"type": "text", "x": 14, "y": 34,
                  "text": _short(f"Satuan: {spec.get('unit') or '-'} · Periode: {spec.get('period') or '-'}", 96),
                  "size": 8, "fill": muted})
    values = [float(v) for v in (spec.get("series") or [{}])[0].get("values", []) if v is not None]
    labels = spec.get("labels", [])
    if not values:
        return prims
    ticks, lo, hi = _scale(spec, width, height)
    span = hi - lo or 1.0

    def x_of(value: float) -> float:
        return left + (value - lo) / span * (right - left)

    for tick in ticks:
        x = x_of(tick)
        prims.append({"type": "line", "x1": x, "y1": top, "x2": x, "y2": bottom,
                      "stroke": rule, "width": 0.5})
        prims.append({"type": "text", "x": x, "y": bottom + 12,
                      "text": _short(_fmt(tick), 10), "size": 7, "fill": muted,
                      "anchor": "middle"})
    rows = len(values)
    row_h = (bottom - top) / max(rows, 1)
    bar_h = min(row_h * 0.62, 22)
    for idx, value in enumerate(values):
        y = top + idx * row_h + (row_h - bar_h) / 2
        x0, x1 = x_of(0), x_of(value)
        prims.append({"type": "rect", "x": min(x0, x1), "y": y, "w": max(abs(x1 - x0), 1.5),
                      "h": bar_h, "fill": palette[idx % len(palette)]})
        prims.append({"type": "text", "x": left - 6, "y": y + bar_h * 0.72,
                      "text": _short(labels[idx] if idx < len(labels) else "", 42),
                      "size": 7, "fill": ink, "anchor": "end"})
        prims.append({"type": "text", "x": max(x0, x1) + 4, "y": y + bar_h * 0.72,
                      "text": _fmt(value), "size": 7.4, "fill": ink})
    prims.append({"type": "text", "x": 14, "y": height - 8,
                  "text": _short(spec.get("source_note", ""), 150), "size": 6.6, "fill": muted})
    return prims


def to_svg(spec: dict, width: int = WIDTH, height: int = HEIGHT, **colors) -> str:
    prims = chart_primitives(spec, width, height, **colors)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" role="img" '
             f'aria-label="{html.escape(_short(spec.get("title", "grafik"), 120))}">']
    for prim in prims:
        kind = prim["type"]
        if kind == "rect":
            parts.append(f'<rect x="{prim["x"]:.1f}" y="{prim["y"]:.1f}" width="{prim["w"]:.1f}" '
                         f'height="{prim["h"]:.1f}" fill="{prim["fill"]}"/>')
        elif kind == "line":
            parts.append(f'<line x1="{prim["x1"]:.1f}" y1="{prim["y1"]:.1f}" x2="{prim["x2"]:.1f}" '
                         f'y2="{prim["y2"]:.1f}" stroke="{prim["stroke"]}" '
                         f'stroke-width="{prim["width"]}"/>')
        elif kind == "polyline":
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in prim["points"])
            parts.append(f'<polyline points="{points}" fill="none" stroke="{prim["stroke"]}" '
                         f'stroke-width="{prim["width"]}" stroke-linejoin="round"/>')
        elif kind == "circle":
            parts.append(f'<circle cx="{prim["cx"]:.1f}" cy="{prim["cy"]:.1f}" r="{prim["r"]}" '
                         f'fill="{prim["fill"]}"/>')
        elif kind == "text":
            anchor = prim.get("anchor", "start")
            rotate = prim.get("rotate")
            transform = (f' transform="rotate({rotate} {prim["x"]:.1f} {prim["y"]:.1f})"'
                         if rotate else "")
            weight = ' font-weight="700"' if prim.get("bold") else ""
            parts.append(f'<text x="{prim["x"]:.1f}" y="{prim["y"]:.1f}" font-size="{prim["size"]}" '
                         f'fill="{prim["fill"]}" text-anchor="{anchor}"{weight}{transform} '
                         f'font-family="Helvetica, Arial, sans-serif">'
                         f'{html.escape(prim["text"])}</text>')
    parts.append("</svg>")
    return "".join(parts)


def to_reportlab(spec: dict, width: float = 470, height: float = 220,
                 ink="#111111", muted="#555555", rule="#cccccc", panel="#ffffff",
                 accent="#333333", palette: list[str] | None = None):
    """Drawing ReportLab untuk PDF. Mengembalikan None bila reportlab tidak terpasang."""
    try:
        from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
    except ImportError:  # pragma: no cover - reportlab opsional
        return None
    scale = width / WIDTH
    drawing = Drawing(width, height)
    drawing.renderScale = 1
    for prim in chart_primitives(spec, WIDTH, HEIGHT, ink=ink, muted=muted, rule=rule,
                                 panel=panel, accent=accent, palette=palette):
        kind = prim["type"]
        if kind == "rect":
            drawing.add(Rect(prim["x"] * scale, height - (prim["y"] + prim["h"]) * scale,
                             prim["w"] * scale, prim["h"] * scale,
                             fillColor=prim["fill"], strokeColor=None))
        elif kind == "line":
            drawing.add(Line(prim["x1"] * scale, height - prim["y1"] * scale,
                             prim["x2"] * scale, height - prim["y2"] * scale,
                             strokeColor=prim["stroke"], strokeWidth=prim["width"]))
        elif kind == "polyline":
            flat = []
            for x, y in prim["points"]:
                flat += [x * scale, height - y * scale]
            drawing.add(PolyLine(flat, strokeColor=prim["stroke"], strokeWidth=prim["width"]))
        elif kind == "circle":
            drawing.add(Circle(prim["cx"] * scale, height - prim["cy"] * scale,
                               max(1.0, prim["r"] * scale), fillColor=prim["fill"],
                               strokeColor=None))
        elif kind == "text":
            text = String(prim["x"] * scale, height - prim["y"] * scale,
                          prim["text"][:120], fontSize=prim["size"] * scale * 1.06,
                          fillColor=prim["fill"])
            if prim.get("bold"):
                text.fontName = "Helvetica-Bold"
            anchor = prim.get("anchor", "start")
            text.textAnchor = {"start": "start", "middle": "middle", "end": "end"}.get(anchor, "start")
            drawing.add(text)
    return drawing


def plotly_figure(spec: dict):
    """Figure Plotly untuk pratinjau interaktif di Streamlit/HTML."""
    try:
        import plotly.graph_objects as go
    except ImportError:  # pragma: no cover
        return None
    fig = go.Figure()
    colors = ["#1b3a6b", "#a8321f", "#1f4d2e", "#8a5a00"]
    for idx, series in enumerate(spec.get("series", [])):
        if spec.get("kind") in ("bar", "hbar"):
            horizontal = spec.get("kind") == "hbar"
            fig.add_trace(go.Bar(
                x=series.get("values", []) if horizontal else spec.get("labels", []),
                y=spec.get("labels", []) if horizontal else series.get("values", []),
                orientation="h" if horizontal else "v",
                name=series.get("name", "nilai"),
                marker_color=colors[idx % len(colors)]))
        else:
            fig.add_trace(go.Scatter(x=spec.get("labels", []), y=series.get("values", []),
                                     mode="lines+markers", name=series.get("name", "nilai"),
                                     line={"color": colors[idx % len(colors)], "width": 2}))
    fig.update_layout(
        title={"text": spec.get("title", "") + f"<br><sup>{spec.get('source_note', '')[:160]}</sup>",
               "font": {"size": 13}},
        yaxis_title=spec.get("unit", ""), xaxis_title="Periode",
        margin={"l": 48, "r": 18, "t": 64, "b": 64},
        template="simple_white", height=330,
        legend={"orientation": "h", "y": -0.22},
    )
    return fig


def spec_summary(spec: dict) -> str:
    return (f"{spec.get('title')} · satuan {spec.get('unit') or '-'} · periode {spec.get('period')} · "
            f"{spec.get('data_points', 0)} titik data")