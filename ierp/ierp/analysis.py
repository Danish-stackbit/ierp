"""Alur analisis berita dan pembuatan makalah riset (AI dengan fallback non-AI).

Setiap keluaran menyimpan jejak audit: artikel yang dipakai, indikator beserta sumbernya,
profil model, percobaan penyedia, peringatan, dan lokasi berkas Markdown.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from ierp import db, econ, reports
from ierp import verification as verifier
from ierp.ai import prompts, providers


def _article_dict(row) -> dict:
    return dict(row)


def _disclaimer() -> str:
    return reports.DISCLAIMER


def _provenance(provider: str, model: str, verification: str, sources: list[str]) -> str:
    lines = [
        f"> **Model:** {provider} / {model}",
        f"> **Status verifikasi:** {verification}",
        f"> **Dibuat:** {db.now_iso()}",
    ]
    if sources:
        lines.append("> **Sumber:** " + "; ".join(sources))
    return "\n".join(lines) + "\n\n" + _disclaimer() + "\n\n"


def _news_evidence(article: dict) -> dict:
    return {
        "id": article.get("id"),
        "title": article.get("title"),
        "url": article.get("url"),
        "source": article.get("source"),
        "published_at": article.get("published_at"),
        "category": article.get("category"),
        "region": article.get("region"),
        "relevance_score": article.get("relevance_score"),
        "score_reason": article.get("score_reason"),
        "description_rss": article.get("description"),
    }


def _indicator_evidence(indicators: list[dict]) -> list[dict]:
    return [
        {
            "name": i.get("name"), "country": i.get("country"), "value": i.get("value"),
            "unit": i.get("unit"), "obs_date": i.get("obs_date"), "provider": i.get("provider"),
            "source_url": i.get("source_url"),
        }
        for i in indicators
    ]


def _evidence_payload(news: list[dict], indicators: list[dict], profile: str,
                      result: providers.AIResult) -> str:
    payload = {
        "profile": profile,
        "news": [_news_evidence(a) for a in news],
        "indicators": _indicator_evidence(indicators),
        "attempts": [attempt.__dict__ for attempt in result.attempts],
        "ai_status": result.status,
        "captured_at": db.now_iso(),
    }
    return json.dumps(payload, ensure_ascii=False)


def _allowed_urls(news: list[dict], indicators: list[dict]) -> list[str]:
    urls = [str(a.get("url") or "") for a in news]
    urls += [str(i.get("source_url") or "") for i in indicators]
    return [u for u in urls if u]


def analyze_news(news_id: int, profile: str = "DEEP_RESEARCH", path=None,
                 use_ai: bool = True) -> dict:
    """Analisis satu berita. Selalu menghasilkan dokumen, bahkan tanpa AI."""
    with db.session(path) as conn:
        row = conn.execute("SELECT * FROM news_articles WHERE id=?", (news_id,)).fetchone()
        if not row:
            raise ValueError(f"Berita id {news_id} tidak ditemukan")
        article = _article_dict(row)
        indicators = econ.related_indicators(conn, article.get("category"))

    warnings: list[str] = []
    if use_ai:
        result = providers.chat(
            prompts.analysis_messages(article, indicators), profile=profile, path=path,
            category=article.get("category"),
        )
    else:
        result = providers.AIResult(False, status="DISABLED", error="AI dimatikan oleh pengguna")

    if result.ok:
        content = result.text
        provider, model = result.provider, result.model
        missing = reports.missing_sections(content, prompts.ANALYSIS_SECTIONS)
        verification = "perlu tinjauan manusia (struktur lengkap)"
        if missing:
            verification = "perlu tinjauan manusia; struktur tidak lengkap"
            warnings.append("Bagian wajib tidak ditemukan: " + ", ".join(missing))
        unknown_urls = reports.unlisted_urls(content, _allowed_urls([article], indicators))
        if unknown_urls:
            warnings.append(
                "Tautan pada keluaran AI tidak berasal dari sumber yang diberikan dan mungkin dikarang: "
                + ", ".join(unknown_urls[:5])
            )
            verification += "; tautan perlu diperiksa"
    else:
        content = reports.template_analysis(article, indicators)
        provider, model = "non-AI", "template"
        verification = "belum ada analisis AI; hanya metadata"
        warnings.append(result.error or "AI tidak tersedia")

    if not indicators:
        warnings.append("Tidak ada indikator pendukung tersimpan untuk kategori ini.")
    if not article.get("published_at"):
        warnings.append("Tanggal terbit tidak tersedia dari feed; kebaruan tidak terverifikasi.")

    sources = [f"{article.get('source')}: {article.get('url')}"]
    body = _provenance(provider, model, verification, sources) + content
    title = f"Analisis: {article['title'][:120]}"
    slug = f"{reports.slugify(article['title'], 50)}-{news_id}"
    evidence = _evidence_payload([article], indicators, profile, result)

    # Simpan catatan lebih dulu agar nama berkas memakai id unik; analisis ulang
    # pada berita yang sama tidak menimpa dokumen sebelumnya.
    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO research_analyses(title, news_ids, category, provider, model, content_md,
               status, verification, warnings, evidence, file_path, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (title, str(news_id), article.get("category"), provider, model, body,
             "draft", verification, json.dumps(warnings, ensure_ascii=False), evidence,
             None, db.now_iso(), db.now_iso()),
        )
        analysis_id = int(cursor.lastrowid)
        conn.commit()
    file_path = reports.save_markdown(reports.config.ANALYSIS_DIR, f"{slug}-{analysis_id}", body)
    with db.session(path) as conn:
        conn.execute("UPDATE research_analyses SET file_path=? WHERE id=?",
                     (reports.relative_path(file_path), analysis_id))
        conn.commit()

    return {
        "id": analysis_id,
        "title": title,
        "provider": provider,
        "model": model,
        "verification": verification,
        "warnings": warnings,
        "path": str(file_path),
        "content": body,
        "used_ai": provider != "non-AI",
    }


def summarize_news(news_id: int, path=None) -> dict:
    """Ringkasan singkat dengan label eksplisit: fakta sumber vs interpretasi AI."""
    with db.session(path) as conn:
        row = conn.execute("SELECT * FROM news_articles WHERE id=?", (news_id,)).fetchone()
    if not row:
        raise ValueError(f"Berita id {news_id} tidak ditemukan")
    article = dict(row)
    result = providers.chat(prompts.summary_messages(article), profile="FAST_SUMMARY", path=path,
                            category=article.get("category"))
    if result.ok:
        summary = (
            f"[RINGKASAN AI — interpretasi, wajib dicek ke sumber asli]\n{result.text}\n\n"
            f"_Model: {result.provider}/{result.model}. Sumber: {article.get('url')}_"
        )
        provider, model = result.provider, result.model
    else:
        summary = (
            f"[NON-AI — hanya cuplikan RSS]\n"
            f"{article.get('description') or 'Deskripsi tidak tersedia.'}\n\n"
            f"_Ringkasan AI tidak tersedia: {result.error}. Sumber: {article.get('url')}_"
        )
        provider, model = "non-AI", "template"
    with db.session(path) as conn:
        conn.execute("UPDATE news_articles SET ai_summary=? WHERE id=?", (summary, news_id))
        conn.commit()
    return {"summary": summary, "provider": provider, "model": model, "used_ai": result.ok}


def generate_paper(news_ids: list[int], focus: str = "", profile: str = "LONG_REPORT",
                   path=None, use_ai: bool = True, verification_topic: str = "") -> dict:
    if not news_ids:
        raise ValueError("Pilih minimal satu berita")
    with db.session(path) as conn:
        placeholders = ",".join("?" for _ in news_ids)
        rows = conn.execute(
            f"SELECT * FROM news_articles WHERE id IN ({placeholders}) ORDER BY relevance_score DESC",
            news_ids,
        ).fetchall()
        articles = [_article_dict(r) for r in rows]
        category = articles[0].get("category") if articles else "Other"
        indicators = econ.related_indicators(conn, category, limit=8)

    if not articles:
        raise ValueError("Berita terpilih tidak ditemukan")

    if use_ai:
        result = providers.chat(prompts.paper_messages(articles, indicators, focus),
                                profile=profile, path=path, category=category)
    else:
        result = providers.AIResult(False, status="DISABLED", error="AI dimatikan oleh pengguna")

    warnings: list[str] = []
    if result.ok:
        content = result.text
        provider, model = result.provider, result.model
        missing = reports.missing_sections(content, prompts.PAPER_SECTIONS)
        verification = "perlu tinjauan manusia (struktur lengkap)"
        if missing:
            verification = "perlu tinjauan manusia; struktur tidak lengkap"
            warnings.append("Bagian wajib tidak ditemukan: " + ", ".join(missing))
        unknown_urls = reports.unlisted_urls(content, _allowed_urls(articles, indicators))
        if unknown_urls:
            warnings.append(
                "Tautan pada keluaran AI tidak berasal dari sumber yang diberikan dan mungkin dikarang: "
                + ", ".join(unknown_urls[:5])
            )
            verification += "; tautan perlu diperiksa"
        title_block = reports.section_text(content, "1", "Judul").splitlines()
        title = focus or (title_block[0].strip("#* ").strip() if title_block else "")
        if not title:
            title = f"Analisis Ekonomi: {articles[0]['title'][:90]}"
    else:
        content = reports.template_paper(articles, indicators, focus)
        provider, model = "non-AI", "template"
        verification = "belum ada makalah AI; hanya metadata"
        title = focus or f"Analisis Ekonomi: {articles[0]['title'][:90]}"
        warnings.append(result.error or "AI tidak tersedia")

    if len(articles) == 1:
        warnings.append("Hanya satu berita dipilih; triangulasi sumber terbatas.")
    if not indicators:
        warnings.append("Tidak ada indikator pendukung tersimpan; klaim kuantitatif tidak dapat diverifikasi.")
    if not all(a.get("published_at") for a in articles):
        warnings.append("Sebagian berita tidak memiliki tanggal terbit.")

    # ---------------------------------------------------------- verifikasi fakta
    claims: list[dict] = []
    if verification_topic:
        claims.extend(verifier.claims_for_topic(verification_topic))
    claims.extend(verifier.claims_from_indicators(indicators))
    v_summary = verifier.summary(claims)
    if claims:
        content = reports.replace_section(
            content, "8", "Tabel Verifikasi Data", verifier.render_table_markdown(claims)
        )
        verification = (f"{v_summary['VERIFIED']}/{v_summary['total']} klaim terverifikasi pada sumber "
                        "primer (mesin verifikasi IERP); tinjauan manusia tetap diperlukan")
        if v_summary[verifier.CONTRADICTED]:
            warnings.append(f"{v_summary[verifier.CONTRADICTED]} klaim bertentangan dengan sumber primer.")
        if v_summary[verifier.UNVERIFIED]:
            warnings.append(f"{v_summary[verifier.UNVERIFIED]} klaim belum terverifikasi; "
                            "makalah belum siap terbit.")
        if v_summary[verifier.SOURCE_UNAVAILABLE]:
            warnings.append(f"{v_summary[verifier.SOURCE_UNAVAILABLE]} klaim bersumber pada halaman "
                            "yang tidak dapat diakses.")
    content += "\n" + reports.human_review_checklist(v_summary if claims else None)

    sources = [f"{a['source']}: {a['url']}" for a in articles]
    body = _provenance(provider, model, verification, sources) + content
    slug = f"{reports.slugify(title, 55)}-{dt.date.today().isoformat()}"
    evidence = _evidence_payload(articles, indicators, profile, result)

    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO research_papers(title, news_ids, category, provider, model, content_md,
               status, verification, warnings, evidence, file_path, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (title, ",".join(str(i) for i in news_ids), category, provider, model, body,
             "draft", verification, json.dumps(warnings, ensure_ascii=False), evidence,
             None, db.now_iso(), db.now_iso()),
        )
        paper_id = int(cursor.lastrowid)
        conn.commit()
    if claims:
        verifier.save_claims(paper_id, claims, path=path)
    file_path = reports.save_markdown(reports.config.PAPER_DIR, f"{slug}-{paper_id}", body)
    with db.session(path) as conn:
        conn.execute("UPDATE research_papers SET file_path=? WHERE id=?",
                     (reports.relative_path(file_path), paper_id))
        conn.commit()

    return {
        "id": paper_id,
        "title": title,
        "provider": provider,
        "model": model,
        "verification": verification,
        "warnings": warnings,
        "path": str(file_path),
        "content": body,
        "used_ai": provider != "non-AI",
        "sources": sources,
        "claims": v_summary,
    }


def _sync_file(conn, table: str, record_id: int, content_md: str) -> None:
    row = conn.execute(f"SELECT file_path FROM {table} WHERE id=?", (record_id,)).fetchone()
    if not row or not row["file_path"]:
        return
    target = reports.resolve_saved_path(row["file_path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content_md, encoding="utf-8")


def update_analysis(analysis_id: int, content_md: str, status: str | None = None,
                    path=None) -> None:
    with db.session(path) as conn:
        conn.execute(
            "UPDATE research_analyses SET content_md=?, status=coalesce(?, status), updated_at=? WHERE id=?",
            (content_md, status, db.now_iso(), analysis_id),
        )
        _sync_file(conn, "research_analyses", analysis_id, content_md)
        conn.commit()


def update_paper(paper_id: int, content_md: str, status: str | None = None, path=None) -> None:
    with db.session(path) as conn:
        conn.execute(
            "UPDATE research_papers SET content_md=?, status=coalesce(?, status), updated_at=? WHERE id=?",
            (content_md, status, db.now_iso(), paper_id),
        )
        _sync_file(conn, "research_papers", paper_id, content_md)
        conn.commit()
