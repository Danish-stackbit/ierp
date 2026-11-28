"""Lima agen Publication Studio.

Semua agen memakai infrastruktur AI yang sudah ada (``ierp.ai.providers`` dengan
fallback multi-penyedia dan kunci dari environment/Streamlit Secrets). Setiap agen
mempunyai jalur non-AI deterministik, sehingga dokumen tetap bisa dibuat ketika
kuota habis atau tidak ada kunci API.

Peran agen tidak pernah mengubah nilai numerik, definisi indikator, periode acuan,
tanggal publikasi, URL sumber, kesimpulan riset, atau sitasi. Keluaran agen
divalidasi sebelum dipakai; bila gagal validasi, sistem kembali ke hasil deterministik
dan melaporkan alasannya.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ierp import db
from ierp.ai import providers
from ierp.publication import charts, quality
from ierp.publication.model import (NUMBER_RE, Block, Section, StructuredDocument,
                                    fingerprint)
from ierp.publication.render import LayoutPlan, default_layout
from ierp.publication.themes import DesignSpec, default_spec, validate_spec

AGENT_DEFAULTS = {
    "editor": {"profile": "GENERAL_ANALYSIS", "enabled": True,
               "label": "Research Editor", "desc": "Menajamkan bahasa akademik dan konsistensi struktur."},
    "art_director": {"profile": "STRUCTURED_EXTRACTION", "enabled": True,
                     "label": "Art Director", "desc": "Menyusun identitas visual dan spesifikasi desain."},
    "data_viz": {"profile": "STRUCTURED_EXTRACTION", "enabled": True,
                 "label": "Data Visualization", "desc": "Memilih grafik dari nilai basis data nyata."},
    "layout": {"profile": "STRUCTURED_EXTRACTION", "enabled": True,
               "label": "Publication Layout", "desc": "Menyusun komposisi halaman dan penempatan grafik."},
    "quality": {"profile": "STRUCTURED_EXTRACTION", "enabled": True,
                "label": "Quality Reviewer", "desc": "Memeriksa konsistensi isi dan hasil render."},
}

SETTINGS_KEY = "publication_agents"


def _safe_get_setting(key: str, default, path=None):
    """Baca pengaturan tanpa menggagalkan alur bila tabel belum dimigrasi."""
    try:
        return db.get_setting(key, default, path=path)
    except Exception:  # noqa: BLE001 - tabel application_settings belum ada
        return default


def _safe_set_setting(key: str, value, path=None) -> None:
    try:
        db.set_setting(key, value, path=path)
    except Exception:  # noqa: BLE001 - cache gagal ditulis bukan alasan menghentikan render
        pass


def agent_config(path=None) -> dict:
    stored = _safe_get_setting(SETTINGS_KEY, {}, path) or {}
    config = {}
    for name, defaults in AGENT_DEFAULTS.items():
        config[name] = {**defaults, **(stored.get(name, {}) if isinstance(stored, dict) else {})}
    return config


def set_agent_config(name: str, path=None, **fields) -> None:
    stored = _safe_get_setting(SETTINGS_KEY, {}, path) or {}
    stored.setdefault(name, {}).update({k: v for k, v in fields.items() if k in ("profile", "enabled")})
    _safe_set_setting(SETTINGS_KEY, stored, path)


def _json_block(text: str) -> dict | None:
    """Ambil objek JSON dari keluaran model (toleran terhadap pagar kode)."""
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _numbers(text: str) -> list[str]:
    return sorted(NUMBER_RE.findall(text or ""))


def numbers_preserved(before: str, after: str) -> bool:
    """True bila multiset angka pada teks tidak berubah."""
    return _numbers(before) == _numbers(after)


# --------------------------------------------------------------- Research Editor
@dataclass
class EditorialReview:
    notes: list[str] = field(default_factory=list)
    consistency: list[str] = field(default_factory=list)
    suggested_abstract: str = ""
    applied: bool = False
    provider: str = "non-AI"
    model: str = "heuristic"
    used_ai: bool = False
    rejected: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "notes": self.notes, "consistency": self.consistency,
            "suggested_abstract": self.suggested_abstract, "applied": self.applied,
            "provider": self.provider, "model": self.model, "used_ai": self.used_ai,
            "rejected": self.rejected,
        }


def _heuristic_editorial(doc: StructuredDocument) -> EditorialReview:
    notes: list[str] = []
    consistency: list[str] = []
    title_words = {w for w in re.findall(r"[a-zA-Z]{4,}", doc.meta.title.lower())}
    abstract_words = {w for w in re.findall(r"[a-zA-Z]{4,}", doc.abstract.lower())}
    if title_words and abstract_words:
        overlap = len(title_words & abstract_words) / len(title_words)
        if overlap < 0.2:
            consistency.append(
                f"Kata kunci judul hanya tumpang tindih {overlap:.0%} dengan abstrak; "
                "pastikan abstrak benar-benar menyatakan fokus judul."
            )
    abstract_len = len(doc.abstract.split())
    if abstract_len and not 80 <= abstract_len <= 400:
        notes.append(f"Abstrak {abstract_len} kata; kisaran yang lazim 150–300 kata.")
    if doc.key_findings and doc.conclusion and not any(
            k[:40].lower() in doc.conclusion.text.lower() for k in doc.key_findings[:3]):
        consistency.append("Temuan kunci tidak seluruhnya tercermin pada bagian kesimpulan.")
    if doc.meta.keywords:
        missing = [k for k in doc.meta.keywords if k.lower() not in doc.all_text().lower()]
        if missing:
            notes.append("Kata kunci tidak muncul di badan teks: " + ", ".join(missing[:5]))
    labels = len(re.findall(r"\[(?:FAKTA|INTERPRETASI|HIPOTESIS|PROYEKSI)\]", doc.all_text()))
    if labels < 3:
        notes.append(f"Hanya {labels} label bukti pada badan teks; pembaca sulit membedakan fakta dan tafsir.")
    if not notes and not consistency:
        notes.append("Tidak ada masalah bahasa struktural yang terdeteksi oleh pemeriksaan heuristik.")
    return EditorialReview(notes=notes, consistency=consistency)


def run_editor(doc: StructuredDocument, use_ai: bool = True, path=None,
               apply: bool = True) -> EditorialReview:
    review = _heuristic_editorial(doc)
    config = agent_config(path=path)["editor"]
    if not (use_ai and config.get("enabled", True)):
        return review

    abstract = doc.abstract[:4000]
    messages = [
        {"role": "system", "content": (
            "Anda editor akademik bahasa Indonesia. Tugas Anda menajamkan gaya bahasa dan mengecek "
            "konsistensi judul–abstrak–kesimpulan. Anda TIDAK BOLEH menambah, menghapus, atau "
            "mengubah angka, satuan, periode, tanggal, URL, nama lembaga, atau kesimpulan. "
            "Balas hanya dengan JSON.")},
        {"role": "user", "content": (
            "Perbaiki abstrak berikut tanpa mengubah satu pun angka atau klaim. "
            "Kembalikan JSON: {\"abstract\": \"...\", \"notes\": [\"...\"], \"consistency\": [\"...\"]}. "
            "Maksimal 4 catatan singkat masing-masing.\n\n"
            f"JUDUL: {doc.meta.title}\n\nABSTRAK:\n{abstract}\n\n"
            f"KESIMPULAN (jangan diubah):\n{(doc.conclusion.text if doc.conclusion else '')[:2500]}")},
    ]
    result = providers.chat(messages, profile=config["profile"], path=path, category="publication")
    if not result.ok:
        review.notes.append(f"Editor AI tidak tersedia ({result.status}): {result.error[:160]}")
        return review
    payload = _json_block(result.text)
    if not payload:
        review.notes.append("Keluaran editor AI bukan JSON valid; saran AI diabaikan.")
        return review
    review.provider, review.model, review.used_ai = result.provider, result.model, True
    candidate = str(payload.get("abstract") or "").strip()
    if candidate:
        if numbers_preserved(abstract, candidate):
            review.suggested_abstract = candidate
            if apply:
                doc.abstract = candidate
                review.applied = True
        else:
            review.rejected.append(
                "Abstrak usulan AI mengubah angka; usulan ditolak dan abstrak asli dipertahankan.")
    for key in ("notes", "consistency"):
        for item in payload.get(key, [])[:4] if isinstance(payload.get(key), list) else []:
            text = str(item).strip()
            if text:
                (review.notes if key == "notes" else review.consistency).append(text)
    return review


# ----------------------------------------------------------------- Art Director
def run_art_director(doc: StructuredDocument, theme: str = "academic", use_ai: bool = True,
                     refresh: bool = False, path=None) -> tuple[DesignSpec, list[str]]:
    key = f"{doc.meta.paper_id}:{theme}:{fingerprint(doc.meta.title + doc.abstract)}"
    config = agent_config(path=path)["art_director"]
    if not refresh:
        cached = _safe_get_setting(f"design_spec:{key}", None, path)
        if isinstance(cached, dict) and cached.get("spec"):
            return DesignSpec.from_dict(cached["spec"]), [str(n) for n in cached.get("notes", [])]

    spec = default_spec(theme)
    notes = [f"Spesifikasi desain dari preset tema '{theme}' (jalur non-AI)."]
    if use_ai and config.get("enabled", True):
        messages = [
            {"role": "system", "content": (
                "Anda art director publikasi riset ekonomi. Usulkan identitas visual dalam JSON. "
                "Gunakan hanya bidang dan format berikut: {\"theme\": \"academic|institutional|editorial\", "
                "\"name\": str, \"tagline\": str, \"base_size_pt\": number, \"line_height\": number, "
                "\"colors\": {\"ink\":\"#RRGGBB\",\"accent\":\"#RRGGBB\",\"rule\":\"#RRGGBB\","
                "\"panel\":\"#RRGGBB\",\"accent_soft\":\"#RRGGBB\",\"paper\":\"#RRGGBB\"}, "
                "\"chart_palette\": [\"#RRGGBB\"], \"cover\": {\"layout\":\"classic|band|magazine\", "
                "\"kicker\": str}, \"heading_scale\": {\"h2\": number}}.")},
            {"role": "user", "content": (
                f"Tema dasar: {theme}. Judul: {doc.meta.title[:200]}. Kategori: {doc.meta.category}. "
                f"{len(doc.sections)} bagian, {len(doc.charts)} grafik. "
                "Kontras teks harus tetap tinggi (di atas 7:1) dan dokumen harus terbaca di cetak A4.")},
        ]
        result = providers.chat(messages, profile=config["profile"], path=path, category="publication")
        payload = _json_block(result.text) if result.ok else None
        if payload:
            payload.setdefault("theme", theme)
            spec, issues = validate_spec(payload)
            notes.append(f"Usulan desain AI ({result.provider}/{result.model}) divalidasi.")
            notes.extend(issues)
        else:
            notes.append("Art Director AI tidak tersedia; preset tema dipakai.")
    _safe_set_setting(f"design_spec:{key}", {"spec": spec.to_dict(), "notes": notes}, path)
    return spec, notes


# -------------------------------------------------------- Data Visualization Agent
def run_data_viz(doc: StructuredDocument, paper: dict, claims: list[dict],
                 path=None) -> list[str]:
    doc.charts = charts.build_charts(paper, claims, path=path)
    notes = [f"{len(doc.charts)} grafik dibangun langsung dari nilai basis data; "
             "tidak ada angka yang dihasilkan model AI."]
    for chart in doc.charts:
        notes.append(f"· {chart['title']} ({chart['data_points']} titik, satuan {chart['unit'] or '-'})")
    if not doc.charts:
        notes.append("Tidak ada cukup data tersimpan untuk membuat grafik; dokumen dibuat tanpa grafik.")
    return notes


# ------------------------------------------------------- Publication Layout Agent
def run_layout(doc: StructuredDocument, spec: DesignSpec, use_ai: bool = True,
               path=None) -> tuple[LayoutPlan, list[str]]:
    plan = default_layout(doc, spec)
    notes = list(plan.notes)
    config = agent_config(path=path)["layout"]
    if not (use_ai and config.get("enabled", True) and doc.charts):
        return plan, notes
    numbers = {s.number: s.title for s in doc.sections if s.number}
    messages = [
        {"role": "system", "content": (
            "Anda perancang tata letak dokumen. Pilih penempatan grafik pada bagian yang relevan "
            "secara topikal. Balas JSON: {\"chart_placement\": {\"<chart_id>\": \"<nomor bagian>\"}, "
            "\"toc\": true|false}. Jangan mengubah isi atau urutan isi riset.")},
        {"role": "user", "content": (
            f"Bagian: {json.dumps(numbers, ensure_ascii=False)}\n"
            f"Grafik: {json.dumps([{'id': c['id'], 'title': c['title']} for c in doc.charts], ensure_ascii=False)}")},
    ]
    result = providers.chat(messages, profile=config["profile"], path=path, category="publication")
    payload = _json_block(result.text) if result.ok else None
    if not payload:
        notes.append("Layout Agent AI tidak tersedia; komposisi deterministik dipakai.")
        return plan, notes
    placement = payload.get("chart_placement")
    chart_ids = {c["id"] for c in doc.charts}
    if isinstance(placement, dict):
        valid = {k: str(v) for k, v in placement.items()
                 if k in chart_ids and str(v) in numbers | {"end"}}
        if valid:
            plan.chart_placement.update(valid)
            notes.append(f"Penempatan grafik dari AI untuk {len(valid)} grafik divalidasi.")
        rejected = sorted(set(placement) - set(valid))
        if rejected:
            notes.append("Penempatan grafik ditolak (bagian tidak dikenal): " + ", ".join(rejected[:4]))
    if isinstance(payload.get("toc"), bool):
        plan.toc = bool(payload["toc"])
    return plan, notes


# --------------------------------------------------------- Quality Reviewer Agent
def run_quality(doc: StructuredDocument, claims: list[dict], paper: dict,
                outputs: dict | None = None, path=None) -> dict:
    report = quality.evaluate(doc, claims, paper, outputs=outputs, path=path)
    report["agent"] = "Quality Reviewer (deterministik)"
    report["notes"] = [
        f"{report['summary']['pass']} lulus · {report['summary']['warn']} perhatian · "
        f"{report['summary']['fail']} gagal",
    ]
    if report["blocking"]:
        report["notes"].append("Temuan GAGAL harus diselesaikan manusia sebelum publikasi.")
    return report


def attach_chart_blocks(doc: StructuredDocument, plan: LayoutPlan) -> None:
    """Sisipkan blok grafik ke bagian sesuai rencana tata letak (tanpa mengubah teks)."""
    by_id = {c["id"]: c for c in doc.charts}
    for section in doc.sections:
        for chart_id, target in plan.chart_placement.items():
            if target != section.number or chart_id not in by_id:
                continue
            if any(b.kind == "chart" and b.chart_id == chart_id for b in section.blocks):
                continue
            section.blocks.append(Block(kind="chart", chart_id=chart_id,
                                        caption=by_id[chart_id].get("title", "")))


def summarise_agents(editor: EditorialReview | None = None, spec: DesignSpec | None = None,
                     design_notes: list[str] | None = None, viz_notes: list[str] | None = None,
                     layout_notes: list[str] | None = None, report: dict | None = None) -> list[dict]:
    rows = []
    if editor:
        rows.append({"agent": "Research Editor", "mode": "AI" if editor.used_ai else "non-AI",
                     "detail": (editor.notes[0] if editor.notes else "-")})
    if spec:
        rows.append({"agent": "Art Director", "mode": "AI/preset",
                     "detail": f"{spec.name} · {spec.tagline}"})
    if viz_notes:
        rows.append({"agent": "Data Visualization", "mode": "deterministik", "detail": viz_notes[0]})
    if layout_notes:
        rows.append({"agent": "Publication Layout", "mode": "deterministik/AI", "detail": layout_notes[0]})
    if report:
        rows.append({"agent": "Quality Reviewer", "mode": "deterministik",
                     "detail": report.get("notes", ["-"])[0]})
    return rows