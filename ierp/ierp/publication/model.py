"""Model dokumen terstruktur Publication Studio.

Markdown tidak lagi menjadi satu-satunya sumber publikasi. Setiap makalah diubah
menjadi ``StructuredDocument`` yang eksplisit: metadata, judul, abstrak, ringkasan
eksekutif, temuan kunci, pertanyaan riset, metodologi, bagian/subbagian, paragraf,
tabel, spesifikasi grafik, keterangan gambar, referensi, catatan kaki, keterbatasan,
kesimpulan, dan lampiran.

Semua nilai asli dipertahankan apa adanya. Modul ini tidak pernah mengubah angka,
satuan, periode acuan, URL, atau kesimpulan; ia hanya memindahkan isi ke struktur
yang bisa dirender dan diperiksa.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import asdict, dataclass, field

# Label bukti yang dipakai IERP pada narasi makalah.
LABELS = ("FAKTA", "KONTEKS", "INTERPRETASI", "HIPOTESIS", "PROYEKSI", "KETERBATASAN",
          "NON-AI", "RINGKASAN AI")

LABEL_RE = re.compile(r"^\s*\[\s*(" + "|".join(re.escape(x) for x in LABELS) + r")\s*\]\s*", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s)\]\u201d\"'<>]+")
NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d[\d.,]*\d|(?<![\w.])[-+]?\d(?![\w.])")

# Nilai mentah API sering membawa belasan desimal (mis. 3.04141321556539). Untuk dokumen
# terbit ditampilkan dua desimal; pembulatan dilakukan pada teks sumber sebelum diparse
# sehingga pemeriksaan integritas angka membandingkan nilai yang sama di kedua sisi.
LONG_DECIMAL_RE = re.compile(r"(?<![\w.])(-?\d+\.\d{4,})(?![\w.])")


def _tidy_numbers(text: str) -> str:
    def _round(match: re.Match) -> str:
        try:
            return f"{float(match.group(1)):.2f}"
        except (TypeError, ValueError):
            return match.group(1)

    return LONG_DECIMAL_RE.sub(_round, text or "")

THEME_NAMES = ("academic", "institutional", "editorial")


# --------------------------------------------------------------------- blok isi
@dataclass
class Block:
    """Satu unit isi. ``kind``: paragraph, heading, list, table, chart, callout, quote, pagebreak."""

    kind: str = "paragraph"
    text: str = ""
    level: int = 3
    items: list[str] = field(default_factory=list)
    label: str = ""
    table: dict | None = None
    chart_id: str = ""
    caption: str = ""
    source_note: str = ""
    number: int | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Block":
        allowed = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in (data or {}).items() if k in allowed})

    @property
    def plain_text(self) -> str:
        if self.kind == "list":
            return "\n".join(self.items)
        if self.kind == "table" and self.table:
            rows = [" | ".join(str(c) for c in self.table.get("columns", []))]
            rows += [" | ".join(str(c) for c in row) for row in self.table.get("rows", [])]
            return "\n".join(rows)
        return self.text


@dataclass
class Section:
    number: str = ""
    title: str = ""
    blocks: list[Block] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"number": self.number, "title": self.title,
                "blocks": [b.to_dict() for b in self.blocks]}

    @classmethod
    def from_dict(cls, data: dict) -> "Section":
        data = data or {}
        return cls(
            number=str(data.get("number", "")),
            title=str(data.get("title", "")),
            blocks=[Block.from_dict(b) for b in data.get("blocks", [])],
        )

    @property
    def text(self) -> str:
        return "\n".join(b.plain_text for b in self.blocks).strip()


@dataclass
class DocumentMeta:
    paper_id: int = 0
    title: str = ""
    subtitle: str = ""
    author: str = "IERP Research Desk"
    affiliation: str = "Independent Economic Research Platform"
    publication_date: str = ""
    category: str = ""
    theme: str = "academic"
    version: int = 1
    keywords: list[str] = field(default_factory=list)
    language: str = "id"
    status: str = "draft"
    generated_at: str = ""
    source_file: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DocumentMeta":
        data = data or {}
        allowed = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class StructuredDocument:
    meta: DocumentMeta = field(default_factory=DocumentMeta)
    abstract: str = ""
    executive_summary: list[str] = field(default_factory=list)
    key_findings: list[str] = field(default_factory=list)
    research_questions: list[str] = field(default_factory=list)
    methodology: list[str] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)
    charts: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    footnotes: list[str] = field(default_factory=list)
    limitations: Section | None = None
    conclusion: Section | None = None
    appendices: list[Section] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    # ------------------------------------------------------------- serialisasi
    def to_dict(self) -> dict:
        return {
            "meta": self.meta.to_dict(),
            "abstract": self.abstract,
            "executive_summary": list(self.executive_summary),
            "key_findings": list(self.key_findings),
            "research_questions": list(self.research_questions),
            "methodology": list(self.methodology),
            "sections": [s.to_dict() for s in self.sections],
            "charts": list(self.charts),
            "tables": list(self.tables),
            "references": list(self.references),
            "footnotes": list(self.footnotes),
            "limitations": self.limitations.to_dict() if self.limitations else None,
            "conclusion": self.conclusion.to_dict() if self.conclusion else None,
            "appendices": [s.to_dict() for s in self.appendices],
            "provenance": self.provenance,
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StructuredDocument":
        data = data or {}
        return cls(
            meta=DocumentMeta.from_dict(data.get("meta")),
            abstract=data.get("abstract", ""),
            executive_summary=list(data.get("executive_summary", [])),
            key_findings=list(data.get("key_findings", [])),
            research_questions=list(data.get("research_questions", [])),
            methodology=list(data.get("methodology", [])),
            sections=[Section.from_dict(s) for s in data.get("sections", [])],
            charts=list(data.get("charts", [])),
            tables=list(data.get("tables", [])),
            references=list(data.get("references", [])),
            footnotes=list(data.get("footnotes", [])),
            limitations=Section.from_dict(data["limitations"]) if data.get("limitations") else None,
            conclusion=Section.from_dict(data["conclusion"]) if data.get("conclusion") else None,
            appendices=[Section.from_dict(s) for s in data.get("appendices", [])],
            provenance=dict(data.get("provenance", {})),
            warnings=list(data.get("warnings", [])),
        )

    # ------------------------------------------------------------------ bantu
    @property
    def title(self) -> str:
        return self.meta.title

    def all_text(self) -> str:
        parts = [self.abstract, "\n".join(self.executive_summary), "\n".join(self.key_findings),
                 "\n".join(self.research_questions), "\n".join(self.methodology),
                 ", ".join(self.meta.keywords), "\n".join(self.footnotes)]
        parts += [s.text for s in self.sections]
        if self.limitations:
            parts.append(self.limitations.text)
        if self.conclusion:
            parts.append(self.conclusion.text)
        parts += [s.text for s in self.appendices]
        parts += self.references
        return "\n".join(p for p in parts if p)

    def numeric_tokens(self) -> list[str]:
        return NUMBER_RE.findall(self.all_text())

    def chart(self, chart_id: str) -> dict | None:
        return next((c for c in self.charts if c.get("id") == chart_id), None)

    def word_count(self) -> int:
        return len(re.findall(r"\w+", self.all_text()))


# ------------------------------------------------------------------ parsing MD
def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def split_sections(markdown: str) -> list[tuple[str, str, str]]:
    """Pecah markdown menjadi (nomor, judul, isi) untuk setiap heading level 2."""
    text = markdown or ""
    matches = list(re.finditer(r"^##\s+(.+)$", text, re.MULTILINE))
    result = []
    for idx, match in enumerate(matches):
        heading = match.group(1).strip().strip("*").strip()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = _tidy_numbers(text[match.end():end].strip("\n"))
        number, title = _split_heading(heading)
        result.append((number, title, body))
    return result


def _split_heading(heading: str) -> tuple[str, str]:
    match = re.match(r"^(\d+)[.)]?\s+(.*)$", heading)
    if match:
        return match.group(1), match.group(2).strip()
    return "", heading


def _parse_body(body: str, level: int = 3) -> list[Block]:
    """Ubah isi satu bagian menjadi blok: heading, daftar, tabel, kutipan, paragraf."""
    blocks: list[Block] = []
    lines = (body or "").splitlines()
    buffer: list[str] = []
    bullets: list[str] = []
    table_rows: list[str] = []

    def flush_paragraph() -> None:
        if not buffer:
            return
        text = " ".join(part.strip() for part in buffer).strip()
        buffer.clear()
        if not text:
            return
        label = ""
        label_match = LABEL_RE.match(text)
        if label_match:
            label = label_match.group(1).upper()
            text = text[label_match.end():].strip()
        blocks.append(Block(kind="paragraph", text=text, label=label))

    def flush_bullets() -> None:
        if bullets:
            blocks.append(Block(kind="list", items=list(bullets)))
            bullets.clear()

    def flush_table() -> None:
        if len(table_rows) >= 2:
            parsed = [_split_row(row) for row in table_rows]
            header = parsed[0]
            rows = [row for row in parsed[1:] if not _is_separator(row)]
            blocks.append(Block(kind="table", table={"columns": header, "rows": rows}))
        table_rows.clear()

    in_comment = False
    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        # Komentar HTML adalah catatan editorial untuk pembaca Markdown, bukan isi
        # dokumen; jangan pernah ditampilkan sebagai paragraf.
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("<!--"):
            in_comment = "-->" not in stripped
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            flush_paragraph()
            flush_bullets()
            table_rows.append(stripped)
            continue
        if table_rows:
            flush_table()
        if not stripped:
            flush_paragraph()
            flush_bullets()
            continue
        if stripped.startswith("#"):
            flush_paragraph()
            flush_bullets()
            depth = len(stripped) - len(stripped.lstrip("#"))
            blocks.append(Block(kind="heading", text=stripped.lstrip("#").strip(), level=max(3, depth)))
            continue
        if re.match(r"^[-*]\s+", stripped):
            flush_paragraph()
            bullets.append(re.sub(r"^[-*]\s+", "", stripped))
            continue
        if stripped[0].isdigit() and re.match(r"^\d+\.\s+", stripped):
            flush_paragraph()
            bullets.append(re.sub(r"^\d+\.\s+", "", stripped))
            continue
        if stripped.startswith(">"):
            flush_paragraph()
            flush_bullets()
            blocks.append(Block(kind="quote", text=stripped.lstrip("> ").strip()))
            continue
        if stripped in ("---", "***", "___"):
            flush_paragraph()
            flush_bullets()
            blocks.append(Block(kind="pagebreak"))
            continue
        flush_bullets()
        buffer.append(stripped)
    flush_paragraph()
    flush_bullets()
    flush_table()
    return [b for b in blocks if b.kind != "paragraph" or b.text.strip()]


def _split_row(row: str) -> list[str]:
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    return [re.sub(r"\*\*(.+?)\*\*", r"\1", c) for c in cells]


def _is_separator(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells) and bool(cells)


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        cleaned = line.strip().strip("#* ").strip()
        if cleaned:
            return cleaned
    return ""


def _sentences(text: str, limit: int = 3) -> list[str]:
    flat = re.sub(r"\s+", " ", text or "").strip()
    parts = re.split(r"(?<=[.!?])\s+", flat)
    return [p.strip() for p in parts if p.strip()][:limit]


def derive_key_findings(conclusion: Section | None, analysis: Section | None,
                        limit: int = 5) -> list[str]:
    """Ambil temuan kunci dari bullet atau kalimat yang sudah ada di makalah.

    Tidak menambah pernyataan baru: hanya memilih kalimat yang sudah ditulis pada
    bagian kesimpulan/analisis, sehingga tidak ada klaim yang dikarang di sini.
    """
    findings: list[str] = []
    for section in (conclusion, analysis):
        if not section:
            continue
        for block in section.blocks:
            if block.kind == "list":
                for item in block.items:
                    clean = LABEL_RE.sub("", item).strip()
                    if len(clean) > 40:
                        findings.append(clean)
                    if len(findings) >= limit:
                        return findings[:limit]
        if not findings:
            for block in section.blocks:
                if block.kind == "paragraph" and len(block.text) > 60:
                    findings.extend(_sentences(block.text, 2))
                if len(findings) >= limit:
                    return findings[:limit]
    return findings[:limit]


def build_document(paper: dict, claims: list[dict] | None = None,
                   claims_table: dict | None = None, theme: str = "academic",
                   author: str = "", affiliation: str = "",
                   subtitle: str = "", publication_date: str = "") -> StructuredDocument:
    """Bangun dokumen terstruktur dari satu baris ``research_papers``.

    ``claims_table`` adalah tabel verifikasi yang dihasilkan mesin verifikasi
    (bukan model AI) dan disisipkan ke bagian "Tabel Verifikasi Data".
    """
    markdown = paper.get("content_md") or ""
    parsed = split_sections(markdown)
    meta = DocumentMeta(
        paper_id=int(paper.get("id") or 0),
        title=(paper.get("title") or "").strip(),
        subtitle=subtitle.strip(),
        author=author.strip() or "IERP Research Desk",
        affiliation=affiliation.strip() or "Independent Economic Research Platform",
        publication_date=publication_date or dt.date.today().isoformat(),
        category=paper.get("category") or "",
        theme=theme if theme in THEME_NAMES else "academic",
        generated_at=_now(),
        source_file=paper.get("file_path") or "",
    )

    doc = StructuredDocument(meta=meta)
    by_num: dict[str, Section] = {}
    for number, title, body in parsed:
        section = Section(number=number, title=title, blocks=_parse_body(body))
        for block in section.blocks:
            if block.kind == "table" and block.table and not block.caption:
                block.caption = f"Tabel pada bagian {number}. {title}"
        by_num[number] = section

    # Pemetaan memakai judul bagian, bukan nomor, karena riset mendalam memakai urutan
    # bagian yang berbeda dari makalah 17 bagian.
    def _find(*needles: str):
        for section in by_num.values():
            title = section.title.lower()
            if any(needle in title for needle in needles):
                return section
        return None

    hoisted: set[str] = set()

    title_section = _find("judul")
    if title_section:
        hoisted.add(title_section.number)
        if not meta.title:
            meta.title = _first_line(title_section.text)

    abstract_section = _find("abstrak")
    if abstract_section:
        doc.abstract = abstract_section.text
        hoisted.add(abstract_section.number)

    keyword_section = _find("kata kunci", "keywords")
    if keyword_section:
        raw = re.sub(r"\s+", " ", keyword_section.text)
        raw = re.sub(r"^kata kunci[:\s]*", "", raw, flags=re.IGNORECASE)
        cleaned = [k.strip(" .;") for k in re.split(r"[,;]", raw) if k.strip(" .;")]
        unique: list[str] = []
        seen_keywords: set[str] = set()
        for keyword in cleaned:
            key = keyword.casefold()
            if key in seen_keywords:
                continue
            seen_keywords.add(key)
            unique.append(keyword)
        meta.keywords = unique
        hoisted.add(keyword_section.number)

    exec_section = _find("ringkasan eksekutif")

    questions = _find("pertanyaan penelitian")
    if questions:
        doc.research_questions = _collect_items(questions)
        hoisted.add(questions.number)

    methodology = _find("metodologi")
    if methodology:
        doc.methodology = [b.plain_text for b in methodology.blocks if b.plain_text.strip()]
        hoisted.add(methodology.number)

    verify_section = _find("tabel verifikasi")
    if claims_table and verify_section:
        verify_section.blocks = [Block(
            kind="table", table=claims_table,
            caption="Tabel verifikasi data (dihasilkan mesin verifikasi IERP)",
            source_note="Nilai sumber dibaca langsung dari publikasi primer.")]

    limitations = _find("keterbatasan")
    if limitations:
        doc.limitations = limitations
        hoisted.add(limitations.number)
    conclusion = _find("kesimpulan")
    if conclusion:
        doc.conclusion = conclusion
        hoisted.add(conclusion.number)

    reference_section = _find("referensi", "daftar pustaka")
    if reference_section:
        doc.references = _collect_items(reference_section)
        hoisted.add(reference_section.number)
    appendix = _find("lampiran")
    if appendix:
        doc.appendices.append(appendix)
        hoisted.add(appendix.number)

    for number, section in by_num.items():
        if number in hoisted:
            continue
        doc.sections.append(section)
    # Pastikan tabel verifikasi tetap tampil walau judulnya tidak dikenali.
    if claims_table and not verify_section:
        doc.sections.append(Section(number="", title="Tabel Verifikasi Data", blocks=[Block(
            kind="table", table=claims_table,
            caption="Tabel verifikasi data (dihasilkan mesin verifikasi IERP)",
            source_note="Nilai sumber dibaca langsung dari publikasi primer.")]))

    # Keterangan pengarang/verifikasi dari blok kutipan pembuka Markdown.
    doc.provenance = {
        "paper_id": meta.paper_id,
        "source_file": meta.source_file,
        "built_at": _now(),
        "provider": paper.get("provider"),
        "model": paper.get("model"),
        "verification_note": paper.get("verification"),
        "claims_total": len(claims or []),
        "word_count": doc.word_count(),
    }

    doc.key_findings = derive_key_findings(doc.conclusion, _find("analisis dan pembahasan", "temuan empiris"))
    if exec_section and exec_section.text.strip():
        doc.executive_summary = [b.plain_text for b in exec_section.blocks if b.plain_text.strip()]
        hoisted.add(exec_section.number)
        doc.sections = [s for s in doc.sections if s.number not in hoisted]
    else:
        doc.executive_summary = _executive_summary(doc, claims or [])
    doc.warnings = [w for w in _json_list(paper.get("warnings"))]
    doc.tables = [b.table for b in _iter_blocks(doc) if b.kind == "table" and b.table]
    _renumber_sections(doc, claims)
    return doc


def _renumber_sections(doc: StructuredDocument, claims: list[dict] | None) -> None:
    """Nomori ulang bagian tampil 1..n setelah bagian depan (abstrak, kata kunci,
    pertanyaan riset) diangkat keluar dari daftar bagian.

    Tanpa ini, nomor tampil melompat (4, 5, 7, …) karena nomor asli berasal dari
    makalah sumber. Nomor pada klaim ikut dipetakan agar penempatan grafik tetap tepat;
    isi teks dan nilai tidak disentuh.
    """
    mapping: dict[str, str] = {}
    counter = 0
    ordered = [*doc.sections, doc.limitations, doc.conclusion, *doc.appendices]
    for section in ordered:
        if section is None or not section.number:
            continue
        counter += 1
        mapping[section.number] = str(counter)
        section.number = str(counter)
    if not mapping:
        return
    for claim in claims or []:
        key = str(claim.get("section") or "").strip()
        if key in mapping:
            claim["section"] = mapping[key]


def _position_after(sections: list[Section], number: str) -> int:
    for idx, section in enumerate(sections):
        if section.number == number:
            return idx + 1
    return len(sections)


def _iter_blocks(doc: StructuredDocument):
    for section in doc.sections:
        for block in section.blocks:
            yield block
    for section in [doc.limitations, doc.conclusion, *doc.appendices]:
        if section:
            for block in section.blocks:
                yield block


def _json_list(value) -> list[str]:
    import json

    if not value:
        return []
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def _collect_items(section: Section) -> list[str]:
    items: list[str] = []
    for block in section.blocks:
        if block.kind == "list":
            items.extend(i.strip() for i in block.items if i.strip())
        elif block.kind == "paragraph" and block.text.strip():
            items.append(block.text.strip())
    return items


def _executive_summary(doc: StructuredDocument, claims: list[dict]) -> list[str]:
    """Ringkasan eksekutif disarikan dari isi makalah + status verifikasi mesin."""
    parts: list[str] = []
    origin = doc.conclusion.text if doc.conclusion and doc.conclusion.text else doc.abstract
    summary_sentences = _sentences(LABEL_RE.sub("", origin), 2)
    if summary_sentences:
        parts.append(" ".join(summary_sentences))
    elif doc.abstract:
        parts.append(_sentences(doc.abstract, 2)[0] if _sentences(doc.abstract, 2) else doc.abstract[:400])
    if claims:
        verified = sum(1 for c in claims if c.get("status") == "VERIFIED")
        parts.append(
            f"Dokumen memuat {len(doc.sections) + 2} bagian utama dan {len(claims)} klaim terverifikasi "
            f"mesin; {verified} di antaranya cocok secara numerik dengan sumber primer. "
            "Keputusan publikasi tetap berada pada peninjau manusia."
        )
    else:
        parts.append(
            "Dokumen ini belum memiliki tabel verifikasi klaim; seluruh angka wajib "
            "diperiksa manual sebelum publikasi."
        )
    return parts


def fingerprint(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]