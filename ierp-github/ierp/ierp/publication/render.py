"""Renderer dokumen: HTML, PDF (WeasyPrint atau ReportLab), DOCX, dan Markdown.

Semua renderer membaca ``StructuredDocument`` + ``DesignSpec`` + ``LayoutPlan`` yang
sama, sehingga isi riset tidak pernah berubah ketika desain diganti.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import html
import io
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ierp import config
from ierp.publication import charts
from ierp.publication.model import Block, Section, StructuredDocument
from ierp.publication.themes import DesignSpec, css_for, palette

MONTHS_ID = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
             "September", "Oktober", "November", "Desember"]


# --------------------------------------------------------------------- tata letak
@dataclass
class LayoutPlan:
    """Hasil Publication Layout Agent: komposisi halaman yang eksplisit."""

    cover: dict = field(default_factory=dict)
    toc: bool = False
    chart_placement: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LayoutPlan":
        data = data or {}
        return cls(
            cover=dict(data.get("cover", {})),
            toc=bool(data.get("toc", False)),
            chart_placement=dict(data.get("chart_placement", {})),
            headers=dict(data.get("headers", {})),
            notes=[str(n) for n in data.get("notes", [])],
        )


def default_layout(doc: StructuredDocument, spec: DesignSpec) -> LayoutPlan:
    """Komposisi deterministik dari struktur dokumen (tanpa AI)."""
    numbers = [s.number for s in doc.sections if s.number]
    placement: dict[str, str] = {}
    targets = []
    for candidate in ("10", "13", "9", "12", "14", "11", "5", "4"):
        if candidate in numbers:
            targets.append(candidate)
    if not targets:
        targets = numbers[:2] or ["end"]
    for idx, chart in enumerate(doc.charts):
        placement[chart["id"]] = targets[idx % len(targets)]
    meta = doc.meta
    return LayoutPlan(
        cover={
            "kicker": spec.cover.get("kicker", "RESEARCH PAPER"),
            "show_subtitle": bool(meta.subtitle),
            "meta_rows": _cover_meta_rows(doc),
            "layout": spec.cover.get("layout", "classic"),
        },
        toc=bool(numbers) and len(doc.sections) >= 5 and spec.theme in ("institutional", "editorial"),
        chart_placement=placement,
        headers={
            "running_title": _short_title(meta.title),
            "footer": "IERP · Independent Economic Research Platform",
        },
        notes=["Komposisi halaman dihasilkan dari struktur dokumen (mode layout non-AI)."],
    )


def _short_title(title: str, limit: int = 74) -> str:
    title = re.sub(r"\s+", " ", title or "").strip()
    return title if len(title) <= limit else title[: limit - 1] + "…"


def _cover_meta_rows(doc: StructuredDocument) -> list[list[str]]:
    meta = doc.meta
    rows = [["Penulis", meta.author], ["Afiliasi", meta.affiliation]]
    if meta.category:
        rows.append(["Kategori", meta.category])
    if meta.publication_date:
        rows.append(["Tanggal publikasi", _long_date(meta.publication_date)])
    if meta.keywords:
        rows.append(["Kata kunci", ", ".join(meta.keywords[:8])])
    rows.append(["Versi dokumen", f"v{meta.version}"])
    prov = doc.provenance or {}
    if prov.get("provider"):
        rows.append(["Model riset", f"{prov.get('provider')} / {prov.get('model')}"])
    if prov.get("claims_total"):
        rows.append(["Klaim terverifikasi mesin", str(prov.get("claims_total"))])
    return rows


def _long_date(value: str) -> str:
    try:
        parsed = dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value)
    return f"{parsed.day} {MONTHS_ID[parsed.month - 1]} {parsed.year}"


# ------------------------------------------------------------------ inline Markdown
def md_inline(text: str) -> str:
    """Escape HTML lalu terapkan penekanan Markdown sederhana; URL menjadi tautan."""
    text = html.escape(text or "")
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"`([^`]+?)`", r"<code>\1</code>", text)
    def _link(match: re.Match) -> str:
        url = match.group(1).rstrip('.,;:)')
        return f'<a href="{url}">{url}</a>'

    text = re.sub(r"(https?://[^\s<]+)", _link, text)
    return text


def _label_html(label: str) -> str:
    if not label:
        return ""
    key = label.lower()
    return f'<span class="label label--{key}">{html.escape(label)}</span> '


# ---------------------------------------------------------------------- HTML
def _render_block(block: Block, spec: DesignSpec, figure_no: dict) -> str:
    if block.kind == "paragraph":
        classes = ' class="drop-cap"' if spec.features.get("drop_cap") and figure_no.get("lead") else ""
        figure_no["lead"] = False
        return f"<p{classes}>{_label_html(block.label)}{md_inline(block.text)}</p>"
    if block.kind == "heading":
        level = min(max(block.level, 3), 4)
        return f"<h{level}>{md_inline(block.text)}</h{level}>"
    if block.kind == "list":
        items = "".join(f"<li>{md_inline(i)}</li>" for i in block.items)
        return f"<ul>{items}</ul>"
    if block.kind == "quote":
        return f"<blockquote>{md_inline(block.text)}</blockquote>"
    if block.kind == "pagebreak":
        return '<div class="page-break"></div>'
    if block.kind == "table" and block.table:
        return render_table_html(block.table, spec, block.caption, block.source_note,
                                 block.number or _next_number(figure_no, "table"))
    return f"<p>{md_inline(block.text)}</p>"


def _next_number(state: dict, key: str) -> int:
    state[key] = int(state.get(key, 0)) + 1
    return state[key]


def render_table_html(table: dict, spec: DesignSpec, caption: str = "", source_note: str = "",
                      number: int | None = None) -> str:
    columns = [str(c) for c in table.get("columns", [])]
    rows = table.get("rows", [])
    if not columns:
        return ""
    num = f'<span class="fig-num">Tabel {number or ""}.</span> ' if number else ""
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in columns)
    body = []
    for row in rows:
        cells = "".join(f"<td>{md_inline(str(c))}</td>" for c in row)
        body.append(f"<tr>{cells}</tr>")
    caption_html = ""
    if caption or number:
        caption_html = f'<div class="table-caption">{num}{md_inline(caption)}</div>'
    note = f'<div class="source-note">{md_inline(source_note)}</div>' if source_note else ""
    return (f'<div class="table-wrap">{caption_html}<table class="data"><thead><tr>{head}</tr>'
            f'</thead><tbody>{"".join(body)}</tbody></table>{note}</div>')


def render_chart_html(chart: dict, spec: DesignSpec, number: int) -> str:
    colors = {
        "ink": spec.color("ink"), "muted": spec.color("muted"), "rule": spec.color("rule"),
        "panel": spec.color("paper"), "accent": spec.color("accent"),
        "palette": spec.chart_palette or [spec.color("accent")],
    }
    svg = charts.to_svg(chart, **colors)
    caption = f'<span class="fig-num">Grafik {number}.</span> {html.escape(chart.get("title", ""))}'
    note = html.escape(chart.get("source_note", ""))
    return (f'<figure>{svg}<figcaption>{caption}<div class="source-note">{note}</div>'
            f'</figcaption></figure>')


def _cover_html(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan) -> str:
    meta = doc.meta
    cover = plan.cover or {}
    band = spec.cover.get("band")
    band_class = "cover-band cover-band--magazine" if spec.cover.get("layout") == "magazine" else "cover-band"
    band_html = f'<div class="{band_class}"></div>' if band else ""
    rows = cover.get("meta_rows") or _cover_meta_rows(doc)
    meta_html = "".join(
        f'<div class="row"><div class="k">{html.escape(str(k))}</div>'
        f'<div class="v">{html.escape(str(v))}</div></div>' for k, v in rows
    )
    subtitle = (f'<p class="cover-subtitle">{html.escape(meta.subtitle)}</p>'
                if meta.subtitle else "")
    rule = '<hr class="cover-rule">' if spec.cover.get("rule") else ""
    return (
        f'<section class="cover">{band_html}<div class="cover-body">'
        f'<div class="kicker">{html.escape(cover.get("kicker", "RESEARCH PAPER"))}</div>'
        f'<h1 class="cover-title">{html.escape(meta.title)}</h1>'
        f'{subtitle}{rule}'
        f'<div class="cover-meta">{meta_html}</div>'
        f'</div><div class="cover-footer">{html.escape(meta.affiliation)} · '
        f'Dokumen ini dihasilkan IERP dan wajib ditinjau manusia sebelum terbit.'
        f'</div></section>'
    )


def render_html(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan | None = None,
                standalone: bool = True) -> str:
    plan = plan or default_layout(doc, spec)
    numbers = {"table": 0, "chart": 0, "lead": 1}
    sections_html: list[str] = []
    placed: set[str] = set()

    for section in doc.sections:
        blocks = []
        for block in section.blocks:
            if block.kind == "table":
                numbers["table"] += 1
                blocks.append(render_table_html(block.table or {}, spec, block.caption,
                                                block.source_note, numbers["table"]))
            else:
                blocks.append(_render_block(block, spec, numbers))
        for chart in doc.charts:
            if plan.chart_placement.get(chart["id"]) == section.number and chart["id"] not in placed:
                numbers["chart"] += 1
                blocks.append(render_chart_html(chart, spec, numbers["chart"]))
                placed.add(chart["id"])
        num = f'<span class="num">{html.escape(section.number)}</span>' if section.number else ""
        sections_html.append(
            f'<section class="section"><h2 class="section-title">{num}{html.escape(section.title)}</h2>'
            f'{"".join(blocks)}</section>'
        )

    leftovers = [c for c in doc.charts if c["id"] not in placed]
    if leftovers:
        extra = []
        for chart in leftovers:
            numbers["chart"] += 1
            extra.append(render_chart_html(chart, spec, numbers["chart"]))
        sections_html.append(f'<section class="section"><h2 class="section-title">'
                             f'<span class="num">A</span>Visualisasi Data</h2>{"".join(extra)}</section>')

    front = []
    if doc.abstract:
        front.append(f'<section class="abstract"><h2>Abstrak</h2><p>{md_inline(doc.abstract)}</p></section>')
    if doc.executive_summary and spec.features.get("exec_summary_box"):
        items = "".join(f"<p>{md_inline(p)}</p>" for p in doc.executive_summary)
        front.append(f'<section class="exec"><h2>Ringkasan Eksekutif</h2>{items}</section>')
    elif doc.executive_summary:
        items = "".join(f"<p>{md_inline(p)}</p>" for p in doc.executive_summary)
        front.append(f'<section class="exec"><h2>Ringkasan Eksekutif</h2>{items}</section>')
    if doc.key_findings:
        items = "".join(f"<li>{md_inline(k)}</li>" for k in doc.key_findings)
        front.append(f'<section class="findings"><h2>Temuan Kunci</h2><ol>{items}</ol></section>')
    if doc.research_questions:
        items = "".join(f"<li>{md_inline(q)}</li>" for q in doc.research_questions)
        front.append(f'<section class="rq"><h2>Pertanyaan Penelitian</h2><ol>{items}</ol></section>')
    if doc.methodology:
        items = "".join(f"<p>{md_inline(p)}</p>" for p in doc.methodology)
        front.append(f'<section class="method"><h2>Metodologi</h2>{items}</section>')

    toc_html = ""
    if plan.toc:
        entries = "".join(
            f'<li><span class="n">{html.escape(s.number or "•")}</span>{html.escape(s.title)}</li>'
            for s in doc.sections
        )
        toc_html = f'<section class="toc"><h2 class="section-title">Daftar Isi</h2><ul>{entries}</ul></section>'

    tail = []
    if doc.limitations:
        tail.append(_render_section_simple(doc.limitations, spec, numbers))
    if doc.conclusion:
        tail.append(_render_section_simple(doc.conclusion, spec, numbers))
    for appendix in doc.appendices:
        tail.append(_render_section_simple(appendix, spec, numbers))
    references = ""
    if doc.references:
        items = "".join(f"<li>{md_inline(r)}</li>" for r in doc.references)
        references = ('<section class="section references"><h2 class="section-title">'
                      '<span class="num">R</span>Referensi</h2>'
                      f'<ul style="list-style:none;padding-left:0">{items}</ul></section>')
    footnotes = ""
    if doc.footnotes:
        items = "".join(f"<p>{md_inline(f)}</p>" for f in doc.footnotes)
        footnotes = f'<section class="footnotes">{items}</section>'
    warnings_html = ""
    if doc.warnings:
        items = "".join(f"<li>{md_inline(w)}</li>" for w in doc.warnings[:8])
        warnings_html = (f'<section class="callout"><strong>Peringatan kualitas dari mesin IERP</strong>'
                         f'<ul>{items}</ul></section>')

    body = "".join([_cover_html(doc, spec, plan), toc_html, warnings_html,
                    "".join(front), "".join(sections_html), "".join(tail), references, footnotes])
    css = css_for(spec)
    if not standalone:
        return f"<style>{css}</style>{body}"
    return (
        '<!DOCTYPE html><html lang="id"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(doc.meta.title)}</title>'
        f'<style>{css}</style>'
        '<style>body{background:#e9e6e0;padding:24px}'
        '.sheet{background:var(--paper,#fff);max-width:820px;margin:0 auto;padding:0;'
        'box-shadow:0 10px 40px rgba(0,0,0,.16)}@media print{body{padding:0;background:#fff}'
        '.sheet{box-shadow:none;max-width:none}}</style>'
        f'</head><body><div class="sheet">{body}</div></body></html>'
    )


def _render_section_simple(section: Section, spec: DesignSpec, numbers: dict) -> str:
    blocks = []
    for block in section.blocks:
        if block.kind == "table":
            numbers["table"] += 1
            blocks.append(render_table_html(block.table or {}, spec, block.caption,
                                            block.source_note, numbers["table"]))
        else:
            blocks.append(_render_block(block, spec, numbers))
    num = f'<span class="num">{html.escape(section.number)}</span>' if section.number else ""
    return (f'<section class="section"><h2 class="section-title">{num}{html.escape(section.title)}</h2>'
            f'{"".join(blocks)}</section>')


# ----------------------------------------------------------------------- PDF
_PDF_BACKEND: str | None = None


def pdf_backend() -> str:
    """Backend PDF yang benar-benar tersedia: 'weasyprint', 'reportlab', atau 'none'.

    WeasyPrint membutuhkan pustaka sistem (pango/gobject). Bila tidak tersedia, IERP
    memakai ReportLab yang murni Python agar PDF tetap bisa dibuat di Windows tanpa
    instalasi tambahan.
    """
    global _PDF_BACKEND
    if _PDF_BACKEND is not None:
        return _PDF_BACKEND
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            import weasyprint  # noqa: F401

            _PDF_BACKEND = "weasyprint"
            return _PDF_BACKEND
        except Exception:  # ImportError atau pustaka sistem tidak lengkap
            pass
        try:
            import reportlab  # noqa: F401

            _PDF_BACKEND = "reportlab"
        except ImportError:
            _PDF_BACKEND = "none"
    return _PDF_BACKEND


def render_pdf(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan | None = None,
               target: Path | None = None) -> tuple[bytes | None, str]:
    """Hasilkan PDF. Mengembalikan (bytes, pesan status/backend)."""
    plan = plan or default_layout(doc, spec)
    backend = pdf_backend()
    if backend == "weasyprint":
        try:
            from weasyprint import HTML

            html_text = render_html(doc, spec, plan, standalone=True)
            data = HTML(string=html_text, base_url=str(config.ROOT)).write_pdf()
            if target:
                Path(target).parent.mkdir(parents=True, exist_ok=True)
                Path(target).write_bytes(data)
            return data, "weasyprint"
        except Exception as exc:  # noqa: BLE001 - jatuh ke backend kedua
            fallback_error = f"WeasyPrint gagal ({exc}); memakai ReportLab."
        else:
            fallback_error = ""
    else:
        fallback_error = ""
    if backend in ("reportlab", "weasyprint"):
        data = _render_pdf_reportlab(doc, spec, plan)
        if data and target:
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_bytes(data)
        message = "reportlab" + (f" — {fallback_error}" if fallback_error else "")
        return data, message
    return None, "tidak ada backend PDF (pasang weasyprint atau reportlab)"


def _pdf_styles(spec: DesignSpec):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT, TA_CENTER

    # Judul memakai keluarga tampilan tema; badan teks mengikuti font_body tema,
    # sehingga tema institutional/editorial tetap sans-serif di PDF.
    serif, bold, italic = (
        ("Times-Roman", "Times-Bold", "Times-Italic") if spec.font_family_pdf == "serif"
        else ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique")
    )
    body_is_sans = spec.font_body.strip().startswith("'Inter'")
    body_font, body_bold, body_italic = (
        ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique") if body_is_sans
        else ("Times-Roman", "Times-Bold", "Times-Italic")
    )
    ink = colors.HexColor(spec.color("ink"))
    muted = colors.HexColor(spec.color("muted"))
    accent = colors.HexColor(spec.color("accent"))
    base = spec.base_size_pt
    return {
        "body": ParagraphStyle("body", fontName=body_font, fontSize=base, leading=base * spec.line_height,
                               alignment=TA_JUSTIFY, textColor=ink, spaceAfter=spec.spacing.get("paragraph_after_pt", 6)),
        "body_left": ParagraphStyle("body_left", fontName=body_font, fontSize=base,
                                    leading=base * spec.line_height, alignment=TA_LEFT,
                                    textColor=ink, spaceAfter=spec.spacing.get("paragraph_after_pt", 6)),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=base * spec.heading_scale.get("h2", 1.4),
                             leading=base * spec.heading_scale.get("h2", 1.4) * 1.2, textColor=ink,
                             spaceBefore=spec.spacing.get("section_before_pt", 14), spaceAfter=7),
        "h3": ParagraphStyle("h3", fontName=bold, fontSize=base * spec.heading_scale.get("h3", 1.12),
                             leading=base * 1.4, textColor=ink, spaceBefore=9, spaceAfter=4),
        "cover_title": ParagraphStyle("cover_title", fontName=bold, fontSize=base * 2.5,
                                      leading=base * 2.8, textColor=ink, spaceAfter=12),
        "cover_sub": ParagraphStyle("cover_sub", fontName=body_italic, fontSize=base * 1.25,
                                    leading=base * 1.6, textColor=muted, spaceAfter=14),
        "kicker": ParagraphStyle("kicker", fontName=bold, fontSize=base * 0.78, textColor=accent,
                                 spaceAfter=10),
        "meta_key": ParagraphStyle("meta_key", fontName=body_font, fontSize=base * 0.86, textColor=muted),
        "meta_val": ParagraphStyle("meta_val", fontName=body_font, fontSize=base * 0.9, textColor=ink),
        "caption": ParagraphStyle("caption", fontName=body_font, fontSize=base * 0.78, leading=base * 1.15,
                                  textColor=muted, spaceAfter=3, alignment=TA_LEFT),
        "small": ParagraphStyle("small", fontName=body_font, fontSize=base * 0.74, leading=base * 1.1,
                                textColor=muted, alignment=TA_LEFT),
        "cell": ParagraphStyle("cell", fontName=body_font, fontSize=max(6.5, base - 2.4),
                               leading=max(8, base - 1.2), textColor=ink, alignment=TA_LEFT),
        "cell_head": ParagraphStyle("cell_head", fontName=body_bold, fontSize=max(6.8, base - 2.2),
                                    leading=max(8.4, base - 1.0), textColor=ink, alignment=TA_LEFT),
        "ref": ParagraphStyle("ref", fontName=body_font, fontSize=base * 0.82, leading=base * 1.16,
                              textColor=ink, alignment=TA_LEFT, spaceAfter=4, wordWrap="CJK"),
        "bullet": ParagraphStyle("bullet", fontName=body_font, fontSize=base, leading=base * spec.line_height,
                                 textColor=ink, leftIndent=12, bulletIndent=2, spaceAfter=3),
        "colors": {"ink": ink, "muted": muted, "accent": accent,
                   "rule": colors.HexColor(spec.color("rule")),
                   "panel": colors.HexColor(spec.color("panel")),
                   "accent_soft": colors.HexColor(spec.color("accent_soft"))},
    }


def _inline_markup(text: str) -> str:
    """Ubah penekanan Markdown menjadi markup ReportLab (aman untuk XML)."""
    text = html.escape(text or "", quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<i>\1</i>", text)
    return text


def _render_pdf_reportlab(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan) -> bytes | None:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                        Spacer, Table, TableStyle)
    except ImportError:  # pragma: no cover
        return None
    styles = _pdf_styles(spec)
    buffer = io.BytesIO()
    margins = spec.margins_mm
    running = _short_title(doc.meta.title, 70)
    page_state = {"first": True, "band": spec.cover.get("band", False),
                  "accent": colors.HexColor(spec.color("accent")),
                  "paper": colors.HexColor(spec.color("paper")),
                  "muted": colors.HexColor(spec.color("muted")),
                  "footer_left": "IERP · Independent Economic Research Platform",
                  "footer_right": "Belum ditelaah sejawat — tinjauan manusia diperlukan"}

    def decorate(canvas, document):
        canvas.saveState()
        if page_state["first"]:
            if page_state["band"]:
                height = (52 if spec.cover.get("layout") == "magazine" else 26) * mm
                canvas.setFillColor(page_state["accent"])
                canvas.rect(0, A4[1] - height, A4[0], height, stroke=0, fill=1)
            # Kaki halaman sampul: garis aksen + identitas institusi.
            canvas.setStrokeColor(styles["colors"]["rule"])
            canvas.setLineWidth(0.6)
            canvas.line(margins["left"] * mm, 26 * mm, A4[0] - margins["right"] * mm, 26 * mm)
            canvas.setFillColor(page_state["muted"])
            canvas.setFont("Helvetica", 7.4)
            canvas.drawString(margins["left"] * mm, 20 * mm, page_state["footer_left"])
            canvas.drawRightString(A4[0] - margins["right"] * mm, 20 * mm,
                                   page_state["footer_right"])
            page_state["first"] = False
        else:
            canvas.setFont("Helvetica", 7.4)
            canvas.setFillColor(page_state["muted"])
            canvas.drawString(margins["left"] * mm, A4[1] - 12 * mm, running)
            canvas.drawRightString(A4[0] - margins["right"] * mm, 12 * mm,
                                   f"Halaman {document.page}")
            canvas.setStrokeColor(styles["colors"]["rule"])
            canvas.setLineWidth(0.5)
            canvas.line(margins["left"] * mm, A4[1] - 14 * mm,
                        A4[0] - margins["right"] * mm, A4[1] - 14 * mm)
        canvas.restoreState()

    story = []
    cover = plan.cover or {}
    if spec.cover.get("band"):
        # Beri ruang agar judul dan kicker tidak menimpa pita warna sampul.
        band_mm = 52 if spec.cover.get("layout") == "magazine" else 26
        story.append(Spacer(1, max(0, band_mm - margins["top"] + 8) * mm))
    story.append(Paragraph(html.escape(cover.get("kicker", "RESEARCH PAPER")), styles["kicker"]))
    story.append(Paragraph(html.escape(doc.meta.title), styles["cover_title"]))
    if doc.meta.subtitle:
        story.append(Paragraph(html.escape(doc.meta.subtitle), styles["cover_sub"]))
    if spec.cover.get("rule"):
        from reportlab.platypus import HRFlowable

        story.append(HRFlowable(width="38%", thickness=1.4, color=styles["colors"]["accent"],
                                spaceBefore=2, spaceAfter=12, hAlign="LEFT"))
    story.append(Spacer(1, 4))
    rows = [[Paragraph(html.escape(str(k)), styles["meta_key"]),
             Paragraph(html.escape(str(v)), styles["meta_val"])]
            for k, v in (cover.get("meta_rows") or _cover_meta_rows(doc))]
    meta_table = Table(rows, colWidths=[42 * mm, 100 * mm])
    meta_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, styles["colors"]["rule"]),
    ]))
    story.append(meta_table)
    story.append(PageBreak())

    def heading(text: str, number: str = "") -> None:
        label = f"{number}. {text}" if number else text
        story.append(Paragraph(html.escape(label), styles["h2"]))

    def add_blocks(section: Section) -> None:
        for block in section.blocks:
            if block.kind == "paragraph":
                prefix = f"<b>[{block.label}]</b> " if block.label else ""
                story.append(Paragraph(prefix + _inline_markup(block.text), styles["body"]))
            elif block.kind == "heading":
                story.append(Paragraph(_inline_markup(block.text), styles["h3"]))
            elif block.kind == "list":
                for item in block.items:
                    story.append(Paragraph(_inline_markup(item), styles["bullet"], bulletText="•"))
                story.append(Spacer(1, 2))
            elif block.kind == "quote":
                story.append(Paragraph(_inline_markup(block.text), styles["small"]))
            elif block.kind == "table" and block.table:
                story.extend(_pdf_table(block.table, styles, block.caption))
            elif block.kind == "pagebreak":
                story.append(PageBreak())

    def add_chart(chart: dict, number: int) -> None:
        drawing = charts.to_reportlab(
            chart, width=470, height=225, ink=spec.color("ink"), muted=spec.color("muted"),
            rule=spec.color("rule"), panel=spec.color("paper"), accent=spec.color("accent"),
            palette=spec.chart_palette,
        )
        if drawing is not None:
            caption = (f'<b>Grafik {number}.</b> {html.escape(chart.get("title", ""))} — '
                       f'{html.escape(chart.get("source_note", ""))}')
            story.append(KeepTogether([drawing, Paragraph(caption, styles["caption"])]))
            story.append(Spacer(1, 8))

    if doc.abstract:
        heading("Abstrak")
        story.append(Paragraph(_inline_markup(doc.abstract), styles["body"]))
    if doc.executive_summary:
        heading("Ringkasan Eksekutif")
        for para in doc.executive_summary:
            story.append(Paragraph(_inline_markup(para), styles["body"]))
    if doc.key_findings:
        heading("Temuan Kunci")
        for idx, finding in enumerate(doc.key_findings, start=1):
            story.append(Paragraph(f"{idx}. {_inline_markup(finding)}", styles["bullet"]))
    if doc.research_questions:
        heading("Pertanyaan Penelitian")
        for idx, question in enumerate(doc.research_questions, start=1):
            story.append(Paragraph(f"{idx}. {_inline_markup(question)}", styles["bullet"]))
    if doc.methodology:
        heading("Metodologi")
        for para in doc.methodology:
            story.append(Paragraph(_inline_markup(para), styles["body"]))

    placed: set[str] = set()
    chart_no = 0
    for section in doc.sections:
        heading(section.title, section.number)
        add_blocks(section)
        for chart in doc.charts:
            if plan.chart_placement.get(chart["id"]) == section.number and chart["id"] not in placed:
                chart_no += 1
                add_chart(chart, chart_no)
                placed.add(chart["id"])
    leftover = [c for c in doc.charts if c["id"] not in placed]
    if leftover:
        heading("Visualisasi Data", "A")
        for chart in leftover:
            chart_no += 1
            add_chart(chart, chart_no)
    for section in [doc.limitations, doc.conclusion, *doc.appendices]:
        if section:
            heading(section.title, section.number)
            add_blocks(section)
    if doc.references:
        heading("Referensi", "R")
        for ref in doc.references:
            story.append(Paragraph(_inline_markup(ref), styles["ref"]))
    if doc.footnotes:
        for note in doc.footnotes:
            story.append(Paragraph(_inline_markup(note), styles["small"]))

    pdf = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=margins["left"] * mm, rightMargin=margins["right"] * mm,
        topMargin=margins["top"] * mm, bottomMargin=margins["bottom"] * mm,
        title=doc.meta.title, author=doc.meta.author, subject=doc.meta.category or "IERP",
        creator="IERP Publication Studio",
    )
    pdf.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()


def _pdf_table(table: dict, styles: dict, caption: str = ""):
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    columns = [str(c) for c in table.get("columns", [])]
    rows = table.get("rows", [])
    if not columns:
        return []
    data = [[Paragraph(html.escape(c), styles["cell_head"]) for c in columns]]
    for row in rows[:60]:
        data.append([Paragraph(_inline_markup(str(c)), styles["cell"]) for c in row])
    avail = 170 * mm
    widths = [avail / len(columns)] * len(columns)
    grid = Table(data, colWidths=widths, repeatRows=1)
    grid.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), styles["colors"]["accent_soft"]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, styles["colors"]["accent"]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, styles["colors"]["rule"]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    parts = [grid]
    if caption:
        parts.append(Paragraph(html.escape(caption), styles["caption"]))
    if len(rows) > 60:
        parts.append(Paragraph(f"Tabel dipotong pada 60 baris dari {len(rows)} baris; "
                               "lihat berkas HTML/JSON untuk data lengkap.", styles["small"]))
    parts.append(Spacer(1, 6))
    return parts


# ----------------------------------------------------------------------- DOCX
def render_docx(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan | None = None,
                target: Path | None = None) -> Path | None:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, RGBColor
    except ImportError:  # pragma: no cover
        return None
    plan = plan or default_layout(doc, spec)
    document = Document()
    styles = document.styles
    serif = spec.font_family_pdf == "serif"
    body_font = "Georgia" if serif else "Calibri"
    styles["Normal"].font.name = body_font
    styles["Normal"].font.size = Pt(spec.base_size_pt)
    for name in ("Heading 1", "Heading 2", "Heading 3"):
        styles[name].font.name = body_font
        styles[name].font.color.rgb = RGBColor.from_string(spec.color("ink").lstrip("#").upper())

    def para(text: str, style: str | None = None, size: float | None = None, bold: bool = False,
             align=None):
        paragraph = document.add_paragraph(style=style)
        run = paragraph.add_run(text)
        run.bold = bold
        if size:
            run.font.size = Pt(size)
        if align is not None:
            paragraph.alignment = align
        return paragraph

    cover = plan.cover or {}
    para(cover.get("kicker", "RESEARCH PAPER"), size=8, bold=True)
    para(doc.meta.title, size=spec.base_size_pt * 2.1, bold=True)
    if doc.meta.subtitle:
        para(doc.meta.subtitle, size=spec.base_size_pt * 1.2)
    for key, value in (cover.get("meta_rows") or _cover_meta_rows(doc)):
        para(f"{key}: {value}", size=spec.base_size_pt * 0.9)
    para("Dokumen dihasilkan IERP dan belum ditelaah sejawat. Tinjauan manusia wajib sebelum publikasi.",
         size=8)
    document.add_page_break()

    def emit_section(section: Section) -> None:
        document.add_heading(f"{section.number}. {section.title}" if section.number else section.title,
                             level=1)
        for block in section.blocks:
            if block.kind == "paragraph":
                text = f"[{block.label}] {block.text}" if block.label else block.text
                para(text)
            elif block.kind == "heading":
                document.add_heading(block.text, level=2)
            elif block.kind == "list":
                for item in block.items:
                    document.add_paragraph(item, style="List Bullet")
            elif block.kind == "quote":
                document.add_paragraph(block.text, style="Intense Quote")
            elif block.kind == "table" and block.table:
                _docx_table(document, block.table)
                if block.caption:
                    para(block.caption, size=8)
            elif block.kind == "pagebreak":
                document.add_page_break()

    if doc.abstract:
        document.add_heading("Abstrak", level=1)
        para(doc.abstract)
    if doc.executive_summary:
        document.add_heading("Ringkasan Eksekutif", level=1)
        for item in doc.executive_summary:
            para(item)
    if doc.key_findings:
        document.add_heading("Temuan Kunci", level=1)
        for item in doc.key_findings:
            document.add_paragraph(item, style="List Number")
    if doc.research_questions:
        document.add_heading("Pertanyaan Penelitian", level=1)
        for item in doc.research_questions:
            document.add_paragraph(item, style="List Number")
    if doc.methodology:
        document.add_heading("Metodologi", level=1)
        for item in doc.methodology:
            para(item)

    placed: set[str] = set()
    chart_no = 0
    for section in doc.sections:
        emit_section(section)
        for chart in doc.charts:
            if plan.chart_placement.get(chart["id"]) == section.number and chart["id"] not in placed:
                chart_no += 1
                _docx_chart(document, chart, chart_no)
                placed.add(chart["id"])
    leftover = [c for c in doc.charts if c["id"] not in placed]
    if leftover:
        document.add_heading("A. Visualisasi Data", level=1)
        for chart in leftover:
            chart_no += 1
            _docx_chart(document, chart, chart_no)
    for section in [doc.limitations, doc.conclusion, *doc.appendices]:
        if section:
            emit_section(section)
    if doc.references:
        document.add_heading("R. Referensi", level=1)
        for ref in doc.references:
            para(ref, size=spec.base_size_pt * 0.85)
    if doc.footnotes:
        for note in doc.footnotes:
            para(note, size=8)

    if target:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        document.save(str(target))
        return Path(target)
    return None


def _docx_table(document, table: dict) -> None:
    columns = [str(c) for c in table.get("columns", [])]
    rows = table.get("rows", [])
    if not columns:
        return
    grid = document.add_table(rows=1, cols=len(columns))
    grid.style = "Table Grid"
    for idx, name in enumerate(columns):
        cell = grid.rows[0].cells[idx]
        cell.text = ""
        run = cell.paragraphs[0].add_run(name)
        run.bold = True
    for row in rows:
        cells = grid.add_row().cells
        for idx, value in enumerate(row[: len(columns)]):
            cells[idx].text = str(value)


def _docx_chart(document, chart: dict, number: int) -> None:
    """Sisipkan grafik sebagai gambar (bila kaleido ada) atau tabel data pengganti."""
    embedded = False
    try:  # pragma: no cover - kaleido opsional
        from plotly.io import to_image

        fig = charts.plotly_figure(chart)
        if fig is not None:
            png = to_image(fig, format="png", width=900, height=420, scale=2)
            document.add_picture(io.BytesIO(png))
            embedded = True
    except Exception:  # noqa: BLE001 - tanpa kaleido, pakai tabel data
        embedded = False
    if not embedded:
        document.add_paragraph(f"Grafik {number}: {chart.get('title', '')}", style="Intense Quote")
        table = chart.get("table") or {}
        _docx_table(document, table)
        document.add_paragraph(f"Sumber: {chart.get('source_note', '')}", style=None)
    caption = document.add_paragraph(f"Grafik {number}. {chart.get('title', '')}")
    caption.runs[0].italic = True


# ------------------------------------------------------------------- Markdown
def render_markdown(doc: StructuredDocument, plan: LayoutPlan | None = None) -> str:
    """Markdown terstruktur (sumber teks, bukan tata letak halaman)."""
    plan = plan or LayoutPlan()
    lines = [f"# {doc.meta.title}", ""]
    if doc.meta.subtitle:
        lines += [f"*{doc.meta.subtitle}*", ""]
    lines += [f"**Penulis:** {doc.meta.author}  ",
              f"**Afiliasi:** {doc.meta.affiliation}  ",
              f"**Tanggal publikasi:** {_long_date(doc.meta.publication_date)}  "]
    if doc.meta.keywords:
        lines.append(f"**Kata kunci:** {', '.join(doc.meta.keywords)}")
    lines.append("")
    if doc.abstract:
        lines += ["## Abstrak", "", doc.abstract, ""]
    if doc.executive_summary:
        lines += ["## Ringkasan Eksekutif", ""]
        lines += [f"{p}\n" for p in doc.executive_summary]
    if doc.key_findings:
        lines += ["## Temuan Kunci", ""]
        lines += [f"{i}. {k}" for i, k in enumerate(doc.key_findings, start=1)]
        lines.append("")
    if doc.research_questions:
        lines += ["## Pertanyaan Penelitian", ""]
        lines += [f"{i}. {q}" for i, q in enumerate(doc.research_questions, start=1)]
        lines.append("")
    if doc.methodology:
        lines += ["## Metodologi", ""]
        lines += [f"{m}\n" for m in doc.methodology]

    numbers = {"table": 0, "chart": 0}
    placed: set[str] = set()

    def emit_blocks(section: Section) -> None:
        nonlocal lines
        for block in section.blocks:
            if block.kind == "paragraph":
                prefix = f"[{block.label}] " if block.label else ""
                lines.extend([prefix + block.text, ""])
            elif block.kind == "heading":
                lines.extend([f"### {block.text}", ""])
            elif block.kind == "list":
                lines += [f"- {item}" for item in block.items]
                lines.append("")
            elif block.kind == "quote":
                lines.extend([f"> {block.text}", ""])
            elif block.kind == "table" and block.table:
                numbers["table"] += 1
                lines += [f"**Tabel {numbers['table']}. {block.caption or section.title}**", ""]
                lines += _md_table(block.table)
                lines.append("")

    for section in doc.sections:
        lines += [f"## {section.number}. {section.title}" if section.number else f"## {section.title}", ""]
        emit_blocks(section)
        for chart in doc.charts:
            if plan.chart_placement.get(chart["id"]) == section.number and chart["id"] not in placed:
                numbers["chart"] += 1
                lines += _md_chart(chart, numbers["chart"])
                placed.add(chart["id"])
    leftover = [c for c in doc.charts if c["id"] not in placed]
    if leftover:
        lines += ["## A. Visualisasi Data", ""]
        for chart in leftover:
            numbers["chart"] += 1
            lines += _md_chart(chart, numbers["chart"])
    for section in [doc.limitations, doc.conclusion, *doc.appendices]:
        if section:
            lines += [f"## {section.number}. {section.title}" if section.number else f"## {section.title}", ""]
            emit_blocks(section)
    if doc.references:
        lines += ["## Referensi", ""]
        lines += [f"- {ref}" for ref in doc.references]
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _md_table(table: dict) -> list[str]:
    columns = [str(c) for c in table.get("columns", [])]
    if not columns:
        return []
    rows = ["| " + " | ".join(columns) + " |", "|" + "|".join(["---"] * len(columns)) + "|"]
    for row in table.get("rows", []):
        cells = [str(c).replace("|", "/") for c in row]
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def _md_chart(chart: dict, number: int) -> list[str]:
    lines = [f"**Grafik {number}. {chart.get('title', '')}**", "",
             f"*Satuan:* {chart.get('unit') or '-'} · *Periode:* {chart.get('period') or '-'}", ""]
    lines += _md_table(chart.get("table") or {})
    lines += ["", f"*{chart.get('source_note', '')}*", ""]
    return lines