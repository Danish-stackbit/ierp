"""Mode A — Economic Intelligence Brief.

Ringkasan perkembangan ekonomi terbaru: indikator kunci, peristiwa penting,
interpretasi awal, dan sumber. Brief ini **tidak** diperlakukan sebagai riset
mendalam dan tidak pernah diperluas otomatis menjadi makalah dengan paragraf umum.
"""
from __future__ import annotations

import datetime as dt
import json

from ierp import config, db, econ, reports
from ierp.ai import providers

BRIEF_DISCLOSURE = (
    "Brief ini merangkum perkembangan terbaru. Ia bukan makalah riset dan tidak memuat "
    "pengujian hipotesis, analisis mekanisme, atau identifikasi kausal. Gunakan Mode B "
    "(Deep Research) untuk pertanyaan riset yang membutuhkan bukti dan penalaran mendalam."
)


def _articles(conn, news_ids: list[int]) -> list[dict]:
    if not news_ids:
        return []
    marks = ",".join("?" for _ in news_ids)
    rows = conn.execute(
        f"SELECT * FROM news_articles WHERE id IN ({marks}) ORDER BY relevance_score DESC", news_ids
    ).fetchall()
    return [dict(r) for r in rows]


def build_brief(news_ids: list[int], focus: str = "", use_ai: bool = True, path=None) -> dict:
    if not news_ids:
        raise ValueError("Pilih minimal satu berita untuk brief")
    with db.session(path) as conn:
        articles = _articles(conn, news_ids)
        categories = sorted({a.get("category") for a in articles if a.get("category")})
        indicators: list[dict] = []
        for category in categories:
            indicators.extend(econ.related_indicators(conn, category, limit=3))
    seen = set()
    unique_indicators = []
    for item in indicators:
        key = (item["name"], item["country"], item.get("obs_date"))
        if key in seen:
            continue
        seen.add(key)
        unique_indicators.append(item)

    lines = [f"# Brief Ekonomi — {dt.date.today().isoformat()}", "", f"_{BRIEF_DISCLOSURE}_", ""]
    if focus:
        lines += [f"**Fokus:** {focus}", ""]
    lines += ["## 1. Indikator Kunci", ""]
    if unique_indicators:
        lines += ["| Indikator | Wilayah | Nilai | Satuan | Periode | Sumber |", "|---|---|---|---|---|---|"]
        for item in unique_indicators[:12]:
            lines.append(f"| {item['name']} | {item['country']} | {item['value']} | {item['unit']} | "
                         f"{item['obs_date']} | {item['provider']} |")
    else:
        lines.append("- Tidak ada indikator tersimpan untuk kategori berita ini.")
    lines += ["", "## 2. Perkembangan Penting", ""]
    for article in articles[:12]:
        lines.append(f"- **{article.get('source') or '-'}** — {article.get('title')} "
                     f"({(article.get('published_at') or 'tanggal tidak tersedia')[:10]}). "
                     f"[Tautan]({article.get('url')})")
    lines += ["", "## 3. Interpretasi Awal", ""]
    provider, model, used_ai = "non-AI", "template", False
    interpretation = ""
    if use_ai:
        result = providers.chat(
            [{"role": "system", "content": (
                "Anda analis ekonomi. Tulis 2–3 kalimat interpretasi awal bahasa Indonesia. "
                "Jangan mengarang angka, jangan menyalin berita, dan tandai interpretasi dengan "
                "[INTERPRETASI]. Jangan menyimpulkan sebab-akibat.")},
             {"role": "user", "content": (
                 "Berita:\n" + "\n".join(f"- {a.get('title')} ({a.get('source')})" for a in articles[:8]) +
                 "\nIndikator tersimpan:\n" +
                 "\n".join(f"- {i['name']}: {i['value']} {i['unit']} ({i['obs_date']})"
                           for i in unique_indicators[:8]))}],
            profile="FAST_SUMMARY", path=path, category="brief",
        )
        if result.ok:
            interpretation = result.text.strip()
            provider, model, used_ai = result.provider, result.model, True
    if not interpretation:
        interpretation = (
            "[INTERPRETASI] Belum ada interpretasi AI. Brief ini hanya memuat metadata berita "
            "dan nilai indikator yang tersimpan; penilaian arah kebijakan memerlukan analisis manusia.")
    lines += [interpretation, "", "## 4. Sumber", ""]
    for article in articles[:12]:
        lines.append(f"- {reports.apa_reference(article)}")
    lines += ["", "## 5. Batasan", "",
              "- Brief tidak memuat uji hipotesis dan tidak boleh dikutip sebagai temuan riset.",
              "- Skor relevansi berita bersifat heuristik.",
              "- Semua angka wajib dicek ke rilis primer."]
    markdown = "\n".join(lines) + "\n"

    save_dir = config.DAILY_DIR
    filename = f"brief-{dt.date.today().isoformat()}-{abs(hash(tuple(news_ids))) % 10000}"
    saved = reports.save_markdown(save_dir, filename, markdown)
    with db.session(path) as conn:
        cursor = conn.execute(
            """INSERT INTO research_analyses(title, news_ids, category, provider, model, content_md,
               status, verification, warnings, evidence, file_path, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (f"Brief Ekonomi {dt.date.today().isoformat()}", ",".join(str(i) for i in news_ids),
             categories[0] if categories else "Other", provider, model, markdown, "draft",
             "brief non-riset; metadata + indikator tersimpan",
             json.dumps(["Brief bukan makalah riset; gunakan Mode B untuk riset mendalam."],
                        ensure_ascii=False),
             json.dumps({"news_ids": news_ids, "indicators": len(unique_indicators)}, ensure_ascii=False),
             reports.relative_path(saved), db.now_iso(), db.now_iso()),
        )
        brief_id = int(cursor.lastrowid)
        conn.commit()
    return {"id": brief_id, "markdown": markdown, "path": str(saved),
            "used_ai": used_ai, "provider": provider, "model": model,
            "indicators": len(unique_indicators), "articles": len(articles)}