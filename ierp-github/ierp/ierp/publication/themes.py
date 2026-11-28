"""Sistem desain publikasi: tiga tema (Academic, Institutional, Editorial).

Setiap tema adalah ``DesignSpec`` terstruktur — tipografi, warna, spasi, hierarki
visual, dan komposisi halaman — sehingga bisa dipakai bersama oleh renderer HTML,
PDF, DOCX, dan Markdown. Tidak ada gambar latar berbayar atau font berlisensi.
"""
from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from string import Template

THEMES = ("academic", "institutional", "editorial")

THEME_LABELS = {
    "academic": "Academic — kertas riset formal",
    "institutional": "Institutional — laporan kebijakan",
    "editorial": "Editorial — publikasi riset modern",
}

# Font stack aman: tersedia di Linux (DejaVu), Windows (Georgia/Segoe), dan macOS.
SERIF_STACK = "'Source Serif Pro', Georgia, 'Times New Roman', 'DejaVu Serif', serif"
SANS_STACK = "'Inter', 'Segoe UI', 'Helvetica Neue', Helvetica, 'DejaVu Sans', sans-serif"
MONO_STACK = "'JetBrains Mono', 'Cascadia Mono', Consolas, 'DejaVu Sans Mono', monospace"

# Font built-in ReportLab untuk jalur PDF non-WeasyPrint (tanpa berkas TTF eksternal).
REPORTLAB_FONTS = {"serif": ("Times-Roman", "Times-Bold", "Times-Italic"),
                   "sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"),
                   "mono": ("Courier", "Courier-Bold", "Courier")}


@dataclass
class DesignSpec:
    """Spesifikasi desain yang dihasilkan Art Director Agent (atau preset tema)."""

    theme: str = "academic"
    name: str = "Academic"
    tagline: str = ""
    font_display: str = SERIF_STACK
    font_body: str = SERIF_STACK
    font_mono: str = MONO_STACK
    font_family_pdf: str = "serif"
    base_size_pt: float = 10.5
    line_height: float = 1.55
    heading_scale: dict = field(default_factory=lambda: {"h1": 1.0, "h2": 1.45, "h3": 1.15})
    colors: dict = field(default_factory=dict)
    spacing: dict = field(default_factory=dict)
    margins_mm: dict = field(default_factory=lambda: {"top": 22, "right": 20, "bottom": 22, "left": 22})
    cover: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)
    chart_palette: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "DesignSpec":
        data = data or {}
        base = default_spec(data.get("theme", "academic"))
        merged = base.to_dict()
        for key, value in data.items():
            if key not in merged:
                continue
            if isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key].update(value)
            else:
                merged[key] = value
        if merged.get("theme") not in THEMES:
            merged["theme"] = "academic"
        return cls(**merged)

    # Nilai warna bertingkat yang dipakai template CSS.
    def color(self, key: str, fallback: str = "#111111") -> str:
        return str(self.colors.get(key, fallback))


_ACADEMIC = DesignSpec(
    theme="academic",
    name="Academic",
    tagline="Kertas riset formal, tipografi terkendali, penomoran lengkap",
    font_display=SERIF_STACK,
    font_body=SERIF_STACK,
    base_size_pt=10.5,
    line_height=1.6,
    heading_scale={"h1": 1.0, "h2": 1.42, "h3": 1.12},
    colors={
        "ink": "#111111", "muted": "#555555", "rule": "#b9b9b9", "paper": "#ffffff",
        "accent": "#5a3e2b", "accent_soft": "#f2ede7", "panel": "#faf8f5",
        "label_fakta": "#1f4d2e", "label_interpretasi": "#5a3e2b",
        "label_hipotesis": "#6b4b00", "label_keterbatasan": "#7a2a2a",
    },
    spacing={"section_before_pt": 16, "paragraph_after_pt": 7, "cover_pad_pt": 36},
    margins_mm={"top": 24, "right": 22, "bottom": 24, "left": 22},
    cover={"layout": "classic", "rule": True, "band": False, "kicker": "RESEARCH PAPER",
           "align": "left", "show_meta_table": True},
    features={"numbered_figures": True, "page_numbers": True, "running_header": True,
              "label_chips": True, "exec_summary_box": False, "drop_cap": False,
              "two_column": False, "footer_note": True},
    chart_palette=["#5a3e2b", "#8a8f98", "#1f4d2e", "#9a6b4a", "#2f3e46"],
)

_INSTITUTIONAL = DesignSpec(
    theme="institutional",
    name="Institutional",
    tagline="Laporan kebijakan ekonomi: palet navy, ringkasan eksekutif, indikator kunci",
    font_display=SANS_STACK,
    font_body=SANS_STACK,
    font_family_pdf="sans",
    base_size_pt=9.8,
    line_height=1.55,
    heading_scale={"h1": 1.0, "h2": 1.3, "h3": 1.06},
    colors={
        "ink": "#12263f", "muted": "#5b6b7f", "rule": "#c8d2df", "paper": "#ffffff",
        "accent": "#1b3a6b", "accent_soft": "#e8eef7", "panel": "#f4f7fb",
        "label_fakta": "#14532d", "label_interpretasi": "#1b3a6b",
        "label_hipotesis": "#7c4a03", "label_keterbatasan": "#8a1c1c",
    },
    spacing={"section_before_pt": 14, "paragraph_after_pt": 6, "cover_pad_pt": 44},
    margins_mm={"top": 20, "right": 18, "bottom": 20, "left": 18},
    cover={"layout": "band", "rule": False, "band": True, "kicker": "POLICY REPORT",
           "align": "left", "show_meta_table": True},
    features={"numbered_figures": True, "page_numbers": True, "running_header": True,
              "label_chips": True, "exec_summary_box": True, "drop_cap": False,
              "two_column": False, "footer_note": True},
    chart_palette=["#1b3a6b", "#4f7cac", "#8fb3d9", "#0f6460", "#b5651d"],
)

_EDITORIAL = DesignSpec(
    theme="editorial",
    name="Editorial",
    tagline="Publikasi riset modern: judul kuat, ruang lega, grafik menonjol",
    font_display=SERIF_STACK,
    font_body=SANS_STACK,
    base_size_pt=10.8,
    line_height=1.7,
    heading_scale={"h1": 1.0, "h2": 1.75, "h3": 1.2},
    colors={
        "ink": "#141414", "muted": "#5f5f5f", "rule": "#d8d3cb", "paper": "#fffdf9",
        "accent": "#a8321f", "accent_soft": "#f7ece7", "panel": "#f6f1e8",
        "label_fakta": "#12604a", "label_interpretasi": "#a8321f",
        "label_hipotesis": "#8a5a00", "label_keterbatasan": "#7a2a2a",
    },
    spacing={"section_before_pt": 24, "paragraph_after_pt": 10, "cover_pad_pt": 56},
    margins_mm={"top": 26, "right": 24, "bottom": 26, "left": 24},
    cover={"layout": "magazine", "rule": True, "band": True, "kicker": "ECONOMIC REVIEW",
           "align": "left", "show_meta_table": True},
    features={"numbered_figures": True, "page_numbers": True, "running_header": True,
              "label_chips": False, "exec_summary_box": False, "drop_cap": True,
              "two_column": False, "footer_note": True},
    chart_palette=["#a8321f", "#1f4e5f", "#c98b2e", "#6b6b6b", "#3f6b3f"],
)

PRESETS = {"academic": _ACADEMIC, "institutional": _INSTITUTIONAL, "editorial": _EDITORIAL}


def default_spec(theme: str = "academic") -> DesignSpec:
    return copy.deepcopy(PRESETS.get(theme, _ACADEMIC))


def validate_spec(payload: dict) -> tuple[DesignSpec, list[str]]:
    """Terima keluaran Art Director Agent hanya pada bidang yang diizinkan.

    Nilai di luar rentang wajar dijepit dan dicatat sebagai catatan, bukan diterima
    diam-diam. Struktur halaman (warna, ukuran huruf) tidak memengaruhi angka riset.
    """
    notes: list[str] = []
    theme = payload.get("theme") if isinstance(payload, dict) else None
    if theme not in THEMES:
        notes.append(f"Tema '{theme}' tidak dikenal; memakai academic.")
        theme = "academic"
    spec = default_spec(theme)
    data = spec.to_dict()

    for key in ("name", "tagline", "font_display", "font_body", "font_mono", "font_family_pdf"):
        if isinstance(payload.get(key), str) and payload[key].strip():
            data[key] = payload[key].strip()[:160]
    if data["font_family_pdf"] not in REPORTLAB_FONTS:
        data["font_family_pdf"] = "serif"
    for key, low, high in (("base_size_pt", 8.5, 13.0), ("line_height", 1.2, 2.0)):
        value = payload.get(key)
        if isinstance(value, (int, float)):
            clamped = min(max(float(value), low), high)
            if clamped != value:
                notes.append(f"{key} {value} dijepit ke {clamped}.")
            data[key] = clamped

    for key in ("colors", "spacing", "margins_mm"):
        if isinstance(payload.get(key), dict):
            for sub, value in payload[key].items():
                if sub not in data[key]:
                    continue
                if key == "colors" and isinstance(value, str) and value.startswith("#"):
                    data[key][sub] = value[:9]
                elif isinstance(value, (int, float)):
                    data[key][sub] = value
    for key in ("cover", "features"):
        if isinstance(payload.get(key), dict):
            for sub, value in payload[key].items():
                if sub in data[key] and isinstance(value, (str, bool)):
                    data[key][sub] = value
    if isinstance(payload.get("chart_palette"), list) and payload["chart_palette"]:
        palette = [c for c in payload["chart_palette"] if isinstance(c, str) and c.startswith("#")]
        if palette:
            data["chart_palette"] = palette[:6]

    if data.get("cover", {}).get("layout") not in ("classic", "band", "magazine"):
        data["cover"]["layout"] = "classic"
        notes.append("Tata letak sampul tidak dikenal; memakai classic.")
    if isinstance(payload.get("heading_scale"), dict):
        for key in ("h1", "h2", "h3"):
            value = payload["heading_scale"].get(key)
            if isinstance(value, (int, float)) and 0.8 <= value <= 2.6:
                data["heading_scale"][key] = float(value)

    spec = DesignSpec(**data)
    return spec, notes


# ------------------------------------------------------------------- CSS halaman
CSS_TEMPLATE = Template("""
@page {
  size: A4;
  margin: ${margin_top}mm ${margin_right}mm ${margin_bottom}mm ${margin_left}mm;
  @top-left  { content: string(doctitle); font-family: ${font_body}; font-size: 7.6pt; color: ${muted}; }
  @top-right { content: string(sectionrunning); font-family: ${font_body}; font-size: 7.6pt; color: ${muted}; }
  @bottom-right { content: counter(page) " / " counter(pages); font-family: ${font_body}; font-size: 7.6pt; color: ${muted}; }
  @bottom-left  { content: "${footer_text}"; font-family: ${font_body}; font-size: 7pt; color: ${muted}; }
}
@page :first {
  margin: 0;
  @top-left { content: ""; } @top-right { content: ""; }
  @bottom-right { content: ""; } @bottom-left { content: ""; }
}
html { font-family: ${font_body}; font-size: ${base_size}pt; line-height: ${line_height}; color: ${ink};
       background: ${paper}; }
body { margin: 0; }
p { margin: 0 0 ${para_gap}pt 0; text-align: justify; hyphens: auto; orphans: 2; widows: 2; }
h1, h2, h3, h4 { font-family: ${font_display}; font-weight: 700; color: ${ink}; line-height: 1.22;
                 page-break-after: avoid; string-set: sectionrunning content(); }
a { color: ${accent}; text-decoration: none; word-break: break-word; }

.cover { page-break-after: always; position: relative; height: 297mm; padding: ${cover_pad}pt;
         box-sizing: border-box; background: ${cover_bg}; display: flex; flex-direction: column;
         justify-content: space-between; }
.cover-band { position: absolute; top: 0; left: 0; right: 0; height: ${band_height}mm;
              background: ${accent}; }
.cover-band--magazine { height: ${magazine_band}mm; }
.cover-body { position: relative; margin-top: ${band_height}mm; padding-top: ${cover_body_pad}pt; }
.kicker { font-family: ${font_body}; font-size: 8pt; letter-spacing: .18em; text-transform: uppercase;
          color: ${accent}; margin-bottom: 12pt; }
.cover-title { font-family: ${font_display}; font-size: ${cover_title}pt; font-weight: 700;
               line-height: 1.14; margin: 0 0 10pt 0; color: ${ink}; }
.cover-subtitle { font-family: ${font_display}; font-size: ${cover_sub}pt; font-weight: 400;
                  color: ${muted}; margin: 0 0 18pt 0; line-height: 1.35; }
.cover-rule { border: 0; border-top: 2pt solid ${accent}; width: ${rule_width}mm; margin: 14pt 0 16pt 0; }
.cover-meta { display: table; width: 100%; font-family: ${font_body}; font-size: 9pt;
              border-collapse: collapse; }
.cover-meta .row { display: table-row; }
.cover-meta .k { display: table-cell; color: ${muted}; padding: 2.5pt 12pt 2.5pt 0; width: 34%; }
.cover-meta .v { display: table-cell; color: ${ink}; padding: 2.5pt 0; }
.cover-footer { font-family: ${font_body}; font-size: 8pt; color: ${muted};
                border-top: .6pt solid ${rule}; padding-top: 8pt; }

.block { margin-bottom: ${block_gap}pt; }
.section { page-break-inside: auto; }
h2.section-title { font-size: ${h2_pt}pt; margin: ${section_gap}pt 0 8pt 0; padding-bottom: 5pt;
                   border-bottom: .8pt solid ${rule}; }
h2.section-title .num { color: ${accent}; margin-right: 7pt; font-weight: 700; }
h3 { font-size: ${h3_pt}pt; margin: 12pt 0 5pt 0; }
section.abstract { background: ${panel}; border-left: 3pt solid ${accent}; padding: 11pt 13pt;
                   margin: 0 0 14pt 0; }
section.abstract h2 { font-size: ${h3_pt}pt; text-transform: uppercase; letter-spacing: .08em;
                      margin: 0 0 6pt 0; border: 0; }
.exec { ${exec_box_css} }
.exec h2, .findings h2, .rq h2, .method h2 { font-size: ${h3_pt}pt; text-transform: uppercase;
   letter-spacing: .07em; margin: 14pt 0 6pt 0; border: 0; }
.findings ol, .rq ol { margin: 0 0 10pt 0; padding-left: 16pt; }
.findings li, .rq li { margin-bottom: 4pt; text-align: left; }
.label { font-family: ${font_body}; font-size: 7pt; font-weight: 700; letter-spacing: .07em;
         text-transform: uppercase; color: ${accent}; ${chip_css} }
.label--fakta { color: ${label_fakta}; }
.label--interpretasi { color: ${label_interpretasi}; }
.label--hipotesis { color: ${label_hipotesis}; }
.label--keterbatasan { color: ${label_keterbatasan}; }
blockquote { margin: 8pt 0; padding: 7pt 11pt; border-left: 2pt solid ${rule};
             color: ${muted}; background: ${panel}; font-size: 9.4pt; }
ul, ol { margin: 0 0 8pt 0; padding-left: 16pt; }
li { margin-bottom: 3.5pt; }

figure { margin: 12pt 0 14pt 0; page-break-inside: avoid; }
figure svg { width: 100%; height: auto; }
figcaption { font-family: ${font_body}; font-size: 8.2pt; color: ${muted}; margin-top: 5pt;
             line-height: 1.4; }
figcaption .fig-num { font-weight: 700; color: ${ink}; }
.source-note { font-size: 7.6pt; color: ${muted}; border-top: .5pt dotted ${rule}; padding-top: 3pt;
               margin-top: 4pt; }

table.data { width: 100%; border-collapse: collapse; font-family: ${font_body}; font-size: ${table_pt}pt;
             margin: 8pt 0 6pt 0; page-break-inside: auto; }
table.data thead { display: table-header-group; }
table.data th { text-align: left; background: ${accent_soft}; color: ${ink}; font-weight: 700;
                padding: 4pt 5pt; border-bottom: .9pt solid ${accent}; font-size: ${table_pt}pt; }
table.data td { padding: 3.6pt 5pt; border-bottom: .4pt solid ${rule}; vertical-align: top;
                word-break: break-word; }
table.data tr:nth-child(even) td { background: ${panel}; }
.table-wrap { page-break-inside: auto; }
.table-caption { font-size: 8.2pt; color: ${muted}; margin: 2pt 0 8pt 0; }

.callout { background: ${panel}; border: .6pt solid ${rule}; border-left: 3pt solid ${accent};
           padding: 9pt 11pt; margin: 10pt 0; font-size: 9.4pt; }
.references { font-size: 8.6pt; }
.references li { margin-bottom: 5pt; word-break: break-word; }
.footnotes { font-size: 8pt; color: ${muted}; border-top: .5pt solid ${rule}; margin-top: 14pt;
             padding-top: 6pt; }
.toc { margin: 0 0 16pt 0; font-size: 9.2pt; }
.toc li { list-style: none; margin-bottom: 3pt; }
.toc .n { color: ${accent}; font-weight: 700; margin-right: 6pt; }
.page-break { page-break-after: always; }
.drop-cap::first-letter { font-family: ${font_display}; font-size: 2.6em; float: left;
                          line-height: .86; padding: 2pt 4pt 0 0; color: ${accent}; font-weight: 700; }
.muted { color: ${muted}; }
.small { font-size: 8.4pt; }
""")


def css_for(spec: DesignSpec) -> str:
    """CSS siap pakai untuk WeasyPrint maupun pratinjau HTML di browser."""
    f = spec.features
    exec_box = (f"background: {spec.color('accent_soft')}; border: .6pt solid {spec.color('rule')};"
                f" padding: 12pt 14pt; margin: 0 0 14pt 0;"
                if f.get("exec_summary_box") else "margin: 0 0 12pt 0;")
    chip_css = (f"border: .5pt solid {spec.color('rule')}; border-radius: 2pt; padding: .6pt 4pt;"
                if f.get("label_chips") else "")
    cover_bg = spec.color("paper")
    band_height = 0 if not spec.cover.get("band") else (52 if spec.cover.get("layout") == "magazine" else 26)
    h2 = spec.base_size_pt * spec.heading_scale.get("h2", 1.4)
    h3 = spec.base_size_pt * spec.heading_scale.get("h3", 1.12)
    return CSS_TEMPLATE.safe_substitute(
        margin_top=spec.margins_mm.get("top", 22),
        margin_right=spec.margins_mm.get("right", 20),
        margin_bottom=spec.margins_mm.get("bottom", 22),
        margin_left=spec.margins_mm.get("left", 20),
        font_body=spec.font_body,
        font_display=spec.font_display,
        base_size=spec.base_size_pt,
        line_height=spec.line_height,
        ink=spec.color("ink"),
        muted=spec.color("muted"),
        rule=spec.color("rule"),
        paper=spec.color("paper"),
        accent=spec.color("accent"),
        accent_soft=spec.color("accent_soft"),
        panel=spec.color("panel"),
        label_fakta=spec.color("label_fakta"),
        label_interpretasi=spec.color("label_interpretasi"),
        label_hipotesis=spec.color("label_hipotesis"),
        label_keterbatasan=spec.color("label_keterbatasan"),
        footer_text="IERP · Independent Economic Research Platform",
        para_gap=spec.spacing.get("paragraph_after_pt", 7),
        section_gap=spec.spacing.get("section_before_pt", 16),
        block_gap=4,
        cover_pad=spec.spacing.get("cover_pad_pt", 40),
        cover_bg=cover_bg,
        band_height=band_height,
        magazine_band=band_height + 34,
        cover_body_pad=10 if band_height else 0,
        cover_title=spec.base_size_pt * 2.55,
        cover_sub=spec.base_size_pt * 1.28,
        rule_width=38,
        h2_pt=round(h2, 1),
        h3_pt=round(h3, 1),
        table_pt=round(max(7.0, spec.base_size_pt - 2.0), 1),
        exec_box_css=exec_box,
        chip_css=chip_css,
    )


def palette(spec: DesignSpec, index: int) -> str:
    colors = spec.chart_palette or ["#333333"]
    return colors[index % len(colors)]


def specs_table() -> list[dict]:
    """Ringkasan untuk UI pemilihan tema."""
    rows = []
    for theme in THEMES:
        spec = default_spec(theme)
        rows.append({
            "theme": theme, "label": THEME_LABELS[theme], "name": spec.name,
            "tagline": spec.tagline, "accent": spec.color("accent"),
            "paper": spec.color("paper"), "base_size_pt": spec.base_size_pt,
            "cover": spec.cover.get("layout"),
        })
    return rows