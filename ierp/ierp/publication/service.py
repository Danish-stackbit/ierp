"""Orkestrasi Publication Studio: riset selesai -> dokumen siap publikasi.

Alur: bangun model dokumen terstruktur -> Review Editor -> Art Director -> Data
Visualization -> Layout -> render HTML/PDF/DOCX/Markdown -> Quality Reviewer ->
simpan sebagai versi baru. Isi riset tidak pernah diubah oleh tahap desain.
"""
from __future__ import annotations

from pathlib import Path

from ierp import db, verification
from ierp.publication import agents, store
from ierp.publication.model import StructuredDocument, build_document
from ierp.publication.render import (LayoutPlan, render_docx, render_html, render_markdown,
                                     render_pdf)
from ierp.publication.themes import DesignSpec

CLAIM_COLUMNS = [
    "Indikator", "Nilai dilaporkan", "Nilai sumber", "Satuan", "Periode acuan",
    "Tanggal publikasi", "Penyesuaian musiman", "Status laju", "URL sumber", "Status verifikasi",
]


def claims_table(claims: list[dict]) -> dict | None:
    """Tabel verifikasi 10 kolom dari mesin verifikasi (bukan keluaran model AI)."""
    if not claims:
        return None
    rows = []
    for claim in claims:
        rows.append([
            claim.get("indicator") or "-",
            claim.get("reported_value") or "-",
            claim.get("source_value") or "-",
            claim.get("unit") or "-",
            claim.get("reference_period") or "-",
            claim.get("publication_date") or "-",
            claim.get("seasonal_adjustment") or "-",
            claim.get("rate_status") or "-",
            claim.get("source_url") or "-",
            verification.STATUS_LABELS.get(claim.get("status"), claim.get("status") or "-"),
        ])
    return {"columns": list(CLAIM_COLUMNS), "rows": rows}


def load_paper(paper_id: int, path=None) -> dict | None:
    with db.session(path) as conn:
        row = conn.execute("SELECT * FROM research_papers WHERE id=?", (paper_id,)).fetchone()
    return dict(row) if row else None


def render_formats(doc: StructuredDocument, spec: DesignSpec, plan: LayoutPlan,
                   folder: Path) -> dict:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"makalah-{doc.meta.paper_id}-{spec.theme}-v{doc.meta.version}"
    files: dict[str, str] = {}

    markdown = render_markdown(doc, plan)
    md_path = folder / f"{stem}.md"
    md_path.write_text(markdown, encoding="utf-8")
    files["markdown"] = str(md_path)

    html_text = render_html(doc, spec, plan, standalone=True)
    html_path = folder / f"{stem}.html"
    html_path.write_text(html_text, encoding="utf-8")
    files["html"] = str(html_path)

    pdf_path = folder / f"{stem}.pdf"
    pdf_bytes, backend = render_pdf(doc, spec, plan, target=pdf_path)
    files["pdf"] = str(pdf_path) if pdf_bytes else ""
    files["pdf_backend"] = backend

    docx_target = folder / f"{stem}.docx"
    docx_path = render_docx(doc, spec, plan, target=docx_target)
    files["docx"] = str(docx_path) if docx_path else ""
    return files


def _prepare(paper: dict, claims: list[dict], theme: str, use_ai: bool, author: str,
             subtitle: str, publication_date: str, path=None) -> dict:
    doc = build_document(paper, claims=claims, claims_table=claims_table(claims), theme=theme,
                         author=author, subtitle=subtitle, publication_date=publication_date)
    editor = agents.run_editor(doc, use_ai=use_ai, path=path)
    spec, design_notes = agents.run_art_director(doc, theme, use_ai=use_ai, path=path)
    viz_notes = agents.run_data_viz(doc, paper, claims, path=path)
    plan, layout_notes = agents.run_layout(doc, spec, use_ai=use_ai, path=path)
    agents.attach_chart_blocks(doc, plan)
    agent_rows = agents.summarise_agents(editor=editor, spec=spec, design_notes=design_notes,
                                         viz_notes=viz_notes, layout_notes=layout_notes)
    return {
        "doc": doc, "spec": spec, "plan": plan, "editor": editor,
        "design_notes": design_notes, "viz_notes": viz_notes, "layout_notes": layout_notes,
        "agents": agent_rows,
    }


def create_publication(paper_id: int, theme: str = "academic", use_ai: bool = True,
                       author: str = "", subtitle: str = "", publication_date: str = "",
                       reviewer: str = "", path=None) -> dict:
    paper = load_paper(paper_id, path=path)
    if not paper:
        raise ValueError(f"Makalah id {paper_id} tidak ditemukan")
    claims = verification.claims_for_paper(paper_id, path=path)
    prepared = _prepare(paper, claims, theme, use_ai, author, subtitle, publication_date, path=path)
    doc, spec, plan = prepared["doc"], prepared["spec"], prepared["plan"]

    version = store.next_version(paper_id, path=path)
    doc.meta.version = version
    pub_id = store.insert(
        paper_id=paper_id, theme=spec.theme, version=version, title=doc.meta.title,
        subtitle=doc.meta.subtitle, author=doc.meta.author, meta=doc.meta.to_dict(),
        doc=doc.to_dict(), design=spec.to_dict(), layout=plan.to_dict(),
        agents=prepared["agents"], path=path,
    )

    folder = store.publication_dir(pub_id, version)
    files = render_formats(doc, spec, plan, folder)
    report = agents.run_quality(doc, claims, paper, outputs=files, path=path)
    prepared["agents"].append(agents.summarise_agents(report=report)[0])

    store.update(pub_id, path=path, doc_json=doc.to_dict(), files_json=files,
                 quality_json=report, agents_json=prepared["agents"],
                 title=doc.meta.title, subtitle=doc.meta.subtitle, author=doc.meta.author)
    return {
        "id": pub_id, "paper_id": paper_id, "version": version, "theme": spec.theme,
        "files": files, "quality": report, "agents": prepared["agents"],
        "editor": prepared["editor"].to_dict(), "design_notes": prepared["design_notes"],
        "viz_notes": prepared["viz_notes"], "layout_notes": prepared["layout_notes"],
        "claims": len(claims), "doc": doc.to_dict(),
    }


def regenerate_design(pub_id: int, theme: str | None = None, use_ai: bool = True,
                      path=None) -> dict:
    """Buat versi desain baru dari isi riset yang sama (tanpa menghasilkan ulang riset)."""
    record = store.get(pub_id, path=path)
    if not record:
        raise ValueError(f"Publikasi id {pub_id} tidak ditemukan")
    doc = StructuredDocument.from_dict(record["doc"])
    spec, design_notes = agents.run_art_director(doc, theme or record["theme"], use_ai=use_ai,
                                                 refresh=True, path=path)
    paper = load_paper(record["paper_id"], path=path) or {}
    claims = verification.claims_for_paper(record["paper_id"], path=path)
    # Grafik selalu dibangun ulang dari nilai basis data (bukan dari teks), lalu blok
    # grafik lama dilepas agar tidak terduplikasi. Isi riset tidak disentuh.
    for section in doc.sections:
        section.blocks = [block for block in section.blocks if block.kind != "chart"]
    agents.run_data_viz(doc, paper, claims, path=path)
    plan, layout_notes = agents.run_layout(doc, spec, use_ai=use_ai, path=path)
    agents.attach_chart_blocks(doc, plan)

    doc.meta.theme = spec.theme
    version = store.next_version(record["paper_id"], path=path)
    doc.meta.version = version
    new_id = store.insert(
        paper_id=record["paper_id"], theme=spec.theme, version=version, title=doc.meta.title,
        subtitle=doc.meta.subtitle, author=doc.meta.author, meta=doc.meta.to_dict(),
        doc=doc.to_dict(), design=spec.to_dict(), layout=plan.to_dict(),
        agents=[{"agent": "Art Director", "mode": "regenerasi desain",
                 "detail": "Isi riset tidak dihasilkan ulang."}], path=path,
    )
    folder = store.publication_dir(new_id, version)
    files = render_formats(doc, spec, plan, folder)
    report = agents.run_quality(doc, claims, paper, outputs=files, path=path)
    store.update(new_id, path=path, files_json=files, quality_json=report)
    return {"id": new_id, "version": version, "theme": spec.theme, "files": files,
            "quality": report, "design_notes": design_notes, "layout_notes": layout_notes}


def update_metadata(pub_id: int, title: str = "", subtitle: str = "", author: str = "",
                    publication_date: str = "", path=None) -> dict:
    record = store.get(pub_id, path=path)
    if not record:
        raise ValueError(f"Publikasi id {pub_id} tidak ditemukan")
    doc = StructuredDocument.from_dict(record["doc"])
    if title.strip():
        doc.meta.title = title.strip()
    if subtitle.strip() or subtitle == "":
        doc.meta.subtitle = subtitle.strip()
    if author.strip():
        doc.meta.author = author.strip()
    if publication_date.strip():
        doc.meta.publication_date = publication_date.strip()
    spec = DesignSpec.from_dict(record["design"])
    stored_plan = LayoutPlan.from_dict(record["layout"]) if record.get("layout") else None
    from ierp.publication.render import default_layout

    # Susun ulang rencana halaman agar baris metadata pada sampul ikut berubah,
    # sambil mempertahankan penempatan grafik dan pilihan daftar isi sebelumnya.
    plan = default_layout(doc, spec)
    if stored_plan:
        plan.toc = stored_plan.toc
        plan.chart_placement = stored_plan.chart_placement or plan.chart_placement
    files = render_formats(doc, spec, plan, Path(record["files"].get("html", "")).parent
                           if record["files"].get("html") else store.publication_dir(pub_id, record["version"]))
    report = agents.run_quality(doc, verification.claims_for_paper(record["paper_id"], path=path),
                                load_paper(record["paper_id"], path=path) or {}, outputs=files, path=path)
    store.update(pub_id, path=path, doc_json=doc.to_dict(), meta_json=doc.meta.to_dict(),
                 title=doc.meta.title, subtitle=doc.meta.subtitle, author=doc.meta.author,
                 files_json=files, quality_json=report)
    return {"id": pub_id, "files": files, "quality": report}


def rerender(pub_id: int, path=None) -> dict:
    """Render ulang berkas dari model tersimpan (tanpa memanggil AI)."""
    record = store.get(pub_id, path=path)
    if not record:
        raise ValueError(f"Publikasi id {pub_id} tidak ditemukan")
    doc = StructuredDocument.from_dict(record["doc"])
    spec = DesignSpec.from_dict(record["design"])
    plan = LayoutPlan.from_dict(record["layout"])
    folder = store.publication_dir(pub_id, record["version"])
    files = render_formats(doc, spec, plan, folder)
    store.update(pub_id, path=path, files_json=files)
    return {"id": pub_id, "files": files}


def approve(pub_id: int, decision: str, reviewer: str = "peninjau manusia", note: str = "",
            path=None) -> dict:
    record = store.get(pub_id, path=path)
    if not record:
        raise ValueError(f"Publikasi id {pub_id} tidak ditemukan")
    quality = record.get("quality") or {}
    if decision == "approved" and quality.get("blocking"):
        raise ValueError("Dokumen memiliki temuan GAGAL pada laporan kualitas; "
                         "perbaiki lebih dahulu atau tolak dokumen.")
    updated = store.approve(pub_id, decision, reviewer=reviewer, note=note, path=path)
    with db.session(path) as conn:
        conn.execute(
            "INSERT INTO research_notes(analysis_id, paper_id, body, created_at) VALUES(?,?,?,?)",
            (None, record["paper_id"],
             f"[Publication Studio #{pub_id} v{record['version']}] keputusan: {decision} oleh "
             f"{reviewer}. Catatan: {note or '-'}", db.now_iso()),
        )
        conn.commit()
    return updated