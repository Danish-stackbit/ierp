"""Penyimpanan publikasi: tabel ``publications`` dan berkas hasil render.

Versi lama tidak pernah ditimpa. Setiap regenerasi desain menghasilkan baris baru
dengan nomor versi lebih tinggi untuk makalah yang sama.
"""
from __future__ import annotations

import json
from pathlib import Path

from ierp import config, db


def _loads(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def publication_dir(pub_id: int, version: int) -> Path:
    folder = config.EXPORT_DIR / "publications" / f"pub-{pub_id}-v{int(version)}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def insert(paper_id: int, theme: str, version: int, title: str, subtitle: str, author: str,
           meta: dict, doc: dict, design: dict, layout: dict, agents: dict, path=None) -> int:
    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO publications(paper_id, theme, version, status, title, subtitle, author,
               meta_json, doc_json, design_json, layout_json, agents_json, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (paper_id, theme, version, "draft", title, subtitle, author,
             json.dumps(meta, ensure_ascii=False), json.dumps(doc, ensure_ascii=False),
             json.dumps(design, ensure_ascii=False), json.dumps(layout, ensure_ascii=False),
             json.dumps(agents, ensure_ascii=False), db.now_iso(), db.now_iso()),
        )
        pub_id = int(cursor.lastrowid)
    return pub_id


def update(pub_id: int, path=None, **fields) -> None:
    allowed = {"theme", "status", "title", "subtitle", "author", "meta_json", "doc_json",
               "design_json", "layout_json", "quality_json", "agents_json", "files_json",
               "approved_at", "approved_by", "review_note"}
    sets, values = [], []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key}=?")
            values.append(json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value)
    if not sets:
        return
    sets.append("updated_at=?")
    values.extend([db.now_iso(), pub_id])
    with db.session(path) as conn:
        conn.execute(f"UPDATE publications SET {', '.join(sets)} WHERE id=?", values)


def get(pub_id: int, path=None) -> dict | None:
    with db.session(path) as conn:
        row = conn.execute("SELECT * FROM publications WHERE id=?", (pub_id,)).fetchone()
    return _decode(row) if row else None


def _decode(row) -> dict:
    record = dict(row)
    for key in ("meta_json", "doc_json", "design_json", "layout_json", "quality_json",
                "agents_json", "files_json"):
        record[key.replace("_json", "")] = _loads(record.get(key), {} if key != "files_json" else {})
    return record


def list_all(limit: int = 200, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM publications ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_decode(r) for r in rows]


def for_paper(paper_id: int, path=None) -> list[dict]:
    with db.session(path) as conn:
        rows = conn.execute("SELECT * FROM publications WHERE paper_id=? ORDER BY version DESC, id DESC",
                            (paper_id,)).fetchall()
    return [_decode(r) for r in rows]


def next_version(paper_id: int, path=None) -> int:
    with db.session(path) as conn:
        row = conn.execute("SELECT max(version) v FROM publications WHERE paper_id=?",
                           (paper_id,)).fetchone()
    return int(row["v"] or 0) + 1


def approve(pub_id: int, decision: str, reviewer: str = "peninjau manusia", note: str = "",
            path=None) -> dict:
    """Setujui atau tolak dokumen. Keputusan manusia selalu tercatat dengan waktu."""
    if decision not in ("approved", "rejected", "draft"):
        raise ValueError("Keputusan harus approved, rejected, atau draft")
    update(pub_id, path=path, status=decision,
           approved_at=db.now_iso() if decision != "draft" else None,
           approved_by=reviewer if decision != "draft" else None,
           review_note=note)
    return get(pub_id, path=path) or {}


def stats(path=None) -> dict:
    with db.session(path) as conn:
        rows = conn.execute("SELECT status, count(*) c FROM publications GROUP BY status").fetchall()
    return {row["status"]: row["c"] for row in rows}