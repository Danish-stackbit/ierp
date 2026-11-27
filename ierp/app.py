"""IERP — dashboard Streamlit."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from ierp import analysis, classify, collect, config, db, econ, reports
from ierp.ai import providers

st.set_page_config(page_title="IERP — Riset Ekonomi Independen", page_icon="📊", layout="wide")
db.init_db()
config.ensure_dirs()

PAGES = [
    "Ringkasan",
    "Pemantau Berita",
    "Data Ekonomi",
    "Ruang Riset",
    "Makalah Riset",
    "Pengaturan AI",
    "Arsip",
]


def parse_json_field(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return default


def flash(kind: str, text: str) -> None:
    st.session_state.setdefault("flash", [])
    st.session_state["flash"].append((kind, text))


def render_flash() -> None:
    for kind, text in st.session_state.pop("flash", []):
        {"success": st.success, "warning": st.warning, "error": st.error,
         "info": st.info}.get(kind, st.info)(text)


def docx_bytes(text: str, name: str) -> bytes | None:
    path = config.EXPORT_DIR / f"{reports.slugify(name, 60)}.docx"
    result = reports.markdown_to_docx(text, path)
    return Path(result).read_bytes() if result else None


# ---------------------------------------------------------------- Ringkasan
def page_overview() -> None:
    st.subheader("Ringkasan")
    with db.session() as conn:
        total = conn.execute("SELECT count(*) c FROM news_articles").fetchone()["c"]
        today = conn.execute(
            "SELECT count(*) c FROM news_articles WHERE date(coalesce(published_at, fetched_at)) = date('now')"
        ).fetchone()["c"]
        analyses = conn.execute("SELECT count(*) c FROM research_analyses").fetchone()["c"]
        papers = conn.execute("SELECT count(*) c FROM research_papers").fetchone()["c"]
        obs = conn.execute("SELECT count(*) c FROM indicator_observations").fetchone()["c"]
        top = conn.execute(
            "SELECT * FROM news_articles ORDER BY manual_priority DESC, relevance_score DESC, "
            "coalesce(published_at, fetched_at) DESC LIMIT 8"
        ).fetchall()
        by_category = conn.execute(
            "SELECT category, count(*) c FROM news_articles GROUP BY category ORDER BY c DESC"
        ).fetchall()
        recent = conn.execute(
            """SELECT 'Analisis' AS jenis, title, provider, model, created_at, verification
               FROM research_analyses UNION ALL
               SELECT 'Makalah', title, provider, model, created_at, verification FROM research_papers
               ORDER BY created_at DESC LIMIT 6"""
        ).fetchall()

    cols = st.columns(5)
    cols[0].metric("Total berita", total)
    cols[1].metric("Berita hari ini", today)
    cols[2].metric("Analisis tersimpan", analyses)
    cols[3].metric("Makalah tersimpan", papers)
    cols[4].metric("Observasi indikator", obs)

    aksi = st.columns([1, 1, 3])
    if aksi[0].button("Kumpulkan berita sekarang", type="primary"):
        with st.spinner("Mengambil feed RSS..."):
            stats = collect.collect_all()
        flash("success", f"Selesai: {stats['new']} berita baru, {stats['duplicates']} duplikat, "
                         f"{stats['feeds_ok']}/{stats['feeds_total']} feed berhasil.")
        if stats["errors"]:
            st.session_state["last_collect_errors"] = stats["errors"]
        st.rerun()
    if aksi[1].button("Buat ringkasan harian"):
        with db.session() as conn:
            reports.build_daily_brief(conn)
        flash("success", "Ringkasan harian disimpan di research/daily_briefs/.")
        st.rerun()

    if st.session_state.get("last_collect_errors"):
        with st.expander("Feed yang gagal pada pengumpulan terakhir"):
            st.json(st.session_state["last_collect_errors"])

    left, right = st.columns([3, 2])
    with left:
        st.markdown("### Berita paling penting")
        if not top:
            st.info("Belum ada berita. Klik **Kumpulkan berita sekarang**.")
        for row in top:
            label = classify.importance_label(row["relevance_score"])
            st.markdown(
                f"**{row['title']}**  \n"
                f"<small>{row['source']} · {classify.category_label(row['category'])} · "
                f"{row['published_at'] or row['fetched_at'] or '-'} · skor {row['relevance_score']}/100 "
                f"({label}){' · ditandai penting' if row['manual_priority'] else ''}</small>  \n"
                f"[Buka sumber]({row['url']})",
                unsafe_allow_html=True,
            )
    with right:
        st.markdown("### Berita per kategori")
        if by_category:
            frame = pd.DataFrame([dict(r) for r in by_category])
            frame["kategori"] = frame["category"].map(classify.category_label)
            fig = px.bar(frame, x="c", y="kategori", orientation="h", labels={"c": "jumlah berita"})
            fig.update_layout(height=380, margin=dict(l=0, r=0, t=10, b=0))
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("Belum ada data kategori.")

    st.markdown("### Status penyedia AI")
    provider_rows = providers.list_providers()
    if provider_rows:
        frame = pd.DataFrame(
            [
                {
                    "Penyedia": p["name"],
                    "Kunci API": "tersedia" if p["api_key_present"] else "belum diset",
                    "Aktif": "ya" if p["enabled"] else "tidak",
                    "Status": p["status"],
                    "Prioritas": p["priority"],
                    "Model": len(p["models"]),
                    "Sukses terakhir": p["last_success"] or "-",
                }
                for p in provider_rows
            ]
        )
        st.dataframe(frame, hide_index=True, width="stretch")
        if not any(p["api_key_present"] for p in provider_rows):
            st.warning(
                "Belum ada kunci API AI. Aplikasi tetap berjalan: pengumpulan berita, data ekonomi, "
                "ekspor, dan template analisis non-AI aktif. Isi `.env` untuk mengaktifkan analisis AI."
            )
    st.markdown("### Aktivitas riset terbaru")
    if recent:
        st.dataframe(pd.DataFrame([dict(r) for r in recent]), hide_index=True, width="stretch")
    else:
        st.info("Belum ada analisis atau makalah.")


# ------------------------------------------------------------- Pemantau Berita
def page_news() -> None:
    st.subheader("Pemantau Berita")
    with db.session() as conn:
        sources = [r["source"] for r in conn.execute(
            "SELECT DISTINCT source FROM news_articles WHERE source IS NOT NULL ORDER BY source")]
        regions = [r["region"] for r in conn.execute(
            "SELECT DISTINCT region FROM news_articles WHERE region IS NOT NULL ORDER BY region")]

    f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
    query = f1.text_input("Cari judul atau deskripsi")
    cats = f2.multiselect("Kategori", config.CATEGORIES, format_func=classify.category_label)
    srcs = f3.multiselect("Sumber", sources)
    regs = f4.multiselect("Wilayah", regions)

    f5, f6, f7 = st.columns([1, 1, 2])
    min_score = f5.slider("Skor relevansi minimum", 0, 100, 0, step=5)
    days = f6.slider("Hari terakhir (0 = semua)", 0, 365, 0, step=7)
    only_priority = f7.checkbox("Hanya yang ditandai penting")

    sql = "SELECT * FROM news_articles WHERE relevance_score >= ?"
    params: list = [min_score]
    if query:
        sql += " AND (lower(title) LIKE ? OR lower(coalesce(description,'')) LIKE ?)"
        params += [f"%{query.lower()}%", f"%{query.lower()}%"]
    if cats:
        sql += f" AND category IN ({','.join('?' for _ in cats)})"
        params += cats
    if srcs:
        sql += f" AND source IN ({','.join('?' for _ in srcs)})"
        params += srcs
    if regs:
        sql += f" AND region IN ({','.join('?' for _ in regs)})"
        params += regs
    if days:
        cutoff = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        sql += " AND date(coalesce(published_at, fetched_at)) >= ?"
        params.append(cutoff)
    if only_priority:
        sql += " AND manual_priority = 1"
    sql += " ORDER BY manual_priority DESC, relevance_score DESC, coalesce(published_at, fetched_at) DESC LIMIT 500"

    with db.session() as conn:
        rows = conn.execute(sql, params).fetchall()

    st.caption(
        f"{len(rows)} berita ditampilkan. Skor relevansi adalah heuristik transparan "
        "(kata kunci, kredibilitas sumber, kebaruan, istilah berdampak) — bukan ukuran objektif "
        "kepentingan ekonomi."
    )
    if not rows:
        st.info("Tidak ada berita yang cocok. Ubah filter atau jalankan pengumpulan berita.")
        return

    table = pd.DataFrame(
        [
            {
                "id": r["id"],
                "Judul": r["title"],
                "Sumber": r["source"],
                "Kategori": classify.category_label(r["category"]),
                "Wilayah": r["region"],
                "Terbit": r["published_at"] or r["fetched_at"],
                "Skor": r["relevance_score"],
                "Penting": "ya" if r["manual_priority"] else "",
                "Tautan": r["url"],
            }
            for r in rows
        ]
    )
    st.dataframe(
        table, hide_index=True, width="stretch", height=420,
        column_config={"Tautan": st.column_config.LinkColumn("Tautan"), "id": st.column_config.NumberColumn("ID")},
    )

    ids = [r["id"] for r in rows]
    selected = st.selectbox(
        "Pilih berita untuk diperiksa",
        ids,
        format_func=lambda i: next(
            (f"#{r['id']} — {r['title'][:95]} ({r['source']})" for r in rows if r["id"] == i), str(i)
        ),
    )
    row = next(r for r in rows if r["id"] == selected)
    st.markdown(f"#### {row['title']}")
    st.write(
        f"**Sumber:** {row['source']} ({row['source_type']}) · **Kategori:** "
        f"{classify.category_label(row['category'])} · **Wilayah:** {row['region']} · "
        f"**Terbit:** {row['published_at'] or 'tidak tersedia'} · **Diambil:** {row['fetched_at']}"
    )
    st.write(f"**Skor {row['relevance_score']}/100** — {row['score_reason']}")
    if not row["published_at"]:
        st.warning("Tanggal terbit tidak tersedia dari feed; skor kebaruan memakai asumsi konservatif.")
    st.write(row["description"] or "_Deskripsi RSS tidak tersedia._")
    st.markdown(f"[Buka artikel asli]({row['url']})")
    st.caption("Deskripsi berasal dari feed RSS, bukan salinan teks penuh artikel.")

    with st.expander("Koreksi manual kategori dan prioritas"):
        current = row["manual_category"] or row["category"]
        new_cat = st.selectbox("Kategori", config.CATEGORIES,
                               index=config.CATEGORIES.index(current) if current in config.CATEGORIES else 0,
                               format_func=classify.category_label)
        mark = st.checkbox("Tandai sebagai berita penting", value=bool(row["manual_priority"]))
        if st.button("Simpan koreksi"):
            with db.session() as conn:
                conn.execute(
                    "UPDATE news_articles SET manual_category=?, category=?, manual_priority=? WHERE id=?",
                    (new_cat, new_cat, int(mark), selected),
                )
                conn.commit()
            st.success("Koreksi tersimpan.")
            st.rerun()

    actions = st.columns(3)
    if actions[0].button("Ringkas dengan AI", type="primary"):
        with st.spinner("Meminta ringkasan..."):
            result = analysis.summarize_news(selected)
        (st.success if result["used_ai"] else st.warning)(
            f"Ringkasan ({result['provider']} / {result['model']}):\n\n{result['summary']}"
        )
    if actions[1].button("Analisis mendalam"):
        with st.spinner("Menyusun analisis (dapat memakai beberapa model cadangan)..."):
            result = analysis.analyze_news(selected, profile="DEEP_RESEARCH")
        st.success(f"Analisis #{result['id']} tersimpan. Model: {result['provider']} / {result['model']}")
        for warning in result["warnings"]:
            st.warning(warning)
        with st.expander("Pratinjau hasil", expanded=True):
            st.markdown(result["content"])
    with actions[2].popover("Tambah catatan"):
        note = st.text_area("Catatan riset", key="quick_note")
        if st.button("Simpan catatan"):
            if note.strip():
                with db.session() as conn:
                    conn.execute(
                        "INSERT INTO research_notes(news_id, body, created_at) VALUES(?,?,?)",
                        (selected, note.strip(), db.now_iso()),
                    )
                    conn.commit()
                st.success("Catatan tersimpan.")
            else:
                st.warning("Catatan masih kosong.")

    if row["ai_summary"]:
        st.info(f"Ringkasan AI tersimpan:\n\n{row['ai_summary']}")


# --------------------------------------------------------------- Data Ekonomi
def page_econ() -> None:
    st.subheader("Data Ekonomi")
    tabs = st.tabs(["Sinkronisasi", "Jelajahi indikator", "Impor CSV"])

    with tabs[0]:
        st.markdown("**World Bank Open Data** — tanpa kunci API.")
        c1, c2 = st.columns([1, 2])
        countries = c1.multiselect(
            "Negara/wilayah", list(econ.COUNTRIES), default=["WLD", "IDN", "USA"],
            format_func=lambda c: f"{econ.COUNTRIES[c]} ({c})",
        )
        series_labels = {s["code"]: f"{s['name']} [{s['code']}]" for s in econ.WORLD_BANK_SERIES}
        codes = c2.multiselect("Indikator", list(series_labels), default=list(series_labels)[:4],
                               format_func=lambda c: series_labels[c])
        if st.button("Sinkronkan World Bank", type="primary"):
            if not countries or not codes:
                st.warning("Pilih minimal satu negara dan satu indikator.")
            else:
                with st.spinner("Mengunduh data resmi..."):
                    result = econ.sync_worldbank(countries, codes)
                st.success(f"{result['stored']} observasi tersimpan dari {result['indicators']} indikator.")
                for err in result["errors"][:8]:
                    st.warning(f"{err['country']}/{err['indicator']}: {err['error']}")

        st.divider()
        st.markdown("**FRED (St. Louis Fed)** — kunci API gratis dan opsional.")
        if econ.fred_key_available():
            if st.button("Sinkronkan FRED"):
                with st.spinner("Mengunduh seri FRED..."):
                    result = econ.sync_fred()
                st.success(f"{result['stored']} observasi tersimpan.")
                for err in result["errors"][:6]:
                    st.warning(f"{err['indicator']}: {err['error']}")
        else:
            st.info(
                "FRED_API_KEY belum diset. Daftar gratis di "
                "https://fredaccount.stlouisfed.org/apikeys lalu isi `.env`. "
                "Tanpa kunci, World Bank tetap berfungsi."
            )

    with tabs[1]:
        with db.session() as conn:
            indicators = conn.execute(
                "SELECT * FROM economic_indicators ORDER BY provider, country, name").fetchall()
        if not indicators:
            st.info("Belum ada indikator. Jalankan sinkronisasi World Bank terlebih dahulu.")
            return
        options = {f"{r['name']} — {r['country']} ({r['provider']})": r for r in indicators}
        label = st.selectbox("Indikator", list(options))
        meta = options[label]
        with db.session() as conn:
            obs = conn.execute(
                "SELECT obs_date, value, retrieved_at, source_url FROM indicator_observations "
                "WHERE indicator_id=? ORDER BY obs_date", (meta["id"],)).fetchall()
        if not obs:
            st.warning("Tidak ada observasi tersimpan untuk indikator ini (data hilang dari sumber).")
            return
        frame = pd.DataFrame([dict(r) for r in obs])
        frame["periode"] = pd.to_datetime(frame["obs_date"], errors="coerce")
        st.plotly_chart(
            px.line(frame, x="periode", y="value", markers=True,
                    labels={"value": f"nilai ({meta['unit'] or 'satuan tidak dicatat'})", "periode": "periode"}),
            width="stretch",
        )
        st.write(
            f"**Satuan:** {meta['unit'] or 'tidak dicatat'} · **Frekuensi:** {meta['frequency'] or 'tidak dicatat'} · "
            f"**Sumber:** {meta['provider']} · [halaman sumber]({meta['source_url']})"
        )
        st.dataframe(frame[["obs_date", "value", "retrieved_at"]], hide_index=True, width="stretch")
        warning = econ.freshness_warning(obs[-1]["obs_date"])
        if warning:
            st.warning(warning)
        st.caption(
            f"{len(obs)} observasi tersimpan. Nilai kosong dari sumber tidak diisi atau diinterpolasi. "
            "Frekuensi dan satuan berbeda tidak digabung otomatis."
        )

    with tabs[2]:
        st.markdown("Impor data resmi yang Anda unduh sendiri (BPS, Bank Indonesia, Eurostat, dll). "
                    "Berkas CSV harus memiliki kolom `date` (YYYY-MM-DD atau YYYY) dan `value`.")
        upload = st.file_uploader("Berkas CSV", type=["csv"])
        c1, c2, c3 = st.columns(3)
        code = c1.text_input("Kode indikator", placeholder="BPS:INFLASI:M.UMUM")
        name = c2.text_input("Nama indikator", placeholder="Inflasi umum bulanan")
        country = c3.text_input("Negara/wilayah", value="Indonesia")
        c4, c5, c6 = st.columns(3)
        unit = c4.text_input("Satuan", value="%")
        freq = c5.selectbox("Frekuensi", ["monthly", "quarterly", "annual", "daily", "other"])
        source_url = c6.text_input("URL sumber", placeholder="https://www.bps.go.id/...")
        if st.button("Impor CSV", type="primary"):
            if not upload or not code or not name:
                st.warning("Lengkapi berkas, kode, dan nama indikator.")
            else:
                target = config.RAW_DIR / Path(upload.name).name
                target.write_bytes(upload.getbuffer())
                try:
                    result = econ.import_csv(target, code, name, country, unit, freq, "Impor manual", source_url)
                    st.success(f"{result['stored']} observasi diimpor ke {result['indicator']}.")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Impor gagal: {exc}")


# --------------------------------------------------------------- Ruang Riset
def page_workspace() -> None:
    st.subheader("Ruang Riset")
    with db.session() as conn:
        rows = conn.execute("SELECT * FROM research_analyses ORDER BY id DESC LIMIT 200").fetchall()
    if not rows:
        st.info("Belum ada analisis. Pilih berita di **Pemantau Berita** lalu klik **Analisis mendalam**.")
        return
    options = {f"#{r['id']} — {r['title'][:90]} ({r['created_at'][:10]})": r for r in rows}
    label = st.selectbox("Analisis tersimpan", list(options))
    record = options[label]
    st.write(
        f"**Model:** {record['provider']} / {record['model']} · **Status:** {record['status']} · "
        f"**Verifikasi:** {record['verification']}"
    )
    for warning in parse_json_field(record["warnings"], []):
        st.warning(warning)
    if record["file_path"]:
        st.caption(f"Berkas tersimpan: {record['file_path']}")
    if record["evidence"]:
        with st.expander("Jejak bukti (audit)"):
            st.caption("Artikel, indikator, dan percobaan model yang menjadi dasar dokumen ini.")
            st.json(parse_json_field(record["evidence"], {}))
    news_ids = [int(x) for x in str(record["news_ids"]).split(",") if x.strip().isdigit()]
    with db.session() as conn:
        related_news = [dict(r) for r in conn.execute(
            f"SELECT id, title, source, url, category FROM news_articles WHERE id IN "
            f"({','.join('?' for _ in news_ids)})", news_ids).fetchall()] if news_ids else []
        indicators = econ.related_indicators(conn, record["category"])
        notes = conn.execute(
            "SELECT * FROM research_notes WHERE analysis_id=? ORDER BY id DESC", (record["id"],)
        ).fetchall()

    left, right = st.columns([3, 2])
    with left:
        edited = st.text_area("Isi analisis (dapat diedit)", record["content_md"], height=460)
        c1, c2 = st.columns(2)
        if c1.button("Simpan perubahan", type="primary"):
            analysis.update_analysis(record["id"], edited, status="review")
            st.success("Perubahan tersimpan (database dan berkas Markdown asli) dan ditandai 'review'.")
        c2.download_button("Unduh Markdown", edited.encode("utf-8"),
                           file_name=f"analisis-{record['id']}.md", mime="text/markdown")
        docx = docx_bytes(edited, f"analisis-{record['id']}")
        if docx:
            st.download_button("Unduh DOCX", docx, file_name=f"analisis-{record['id']}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    with right:
        st.markdown("**Berita terkait**")
        for item in related_news:
            st.markdown(f"- [{item['title']}]({item['url']}) — {item['source']}")
        st.markdown("**Indikator pendukung**")
        if indicators:
            st.dataframe(pd.DataFrame(indicators)[["name", "country", "value", "unit", "obs_date", "provider"]],
                         hide_index=True, width="stretch")
        else:
            st.warning("Tidak ada indikator terkait tersimpan. Sinkronkan data ekonomi.")
        st.markdown("**Catatan riset**")
        note = st.text_area("Catatan baru", key="ws_note")
        if st.button("Tambah catatan"):
            if note.strip():
                with db.session() as conn:
                    conn.execute(
                        "INSERT INTO research_notes(analysis_id, body, created_at) VALUES(?,?,?)",
                        (record["id"], note.strip(), db.now_iso()),
                    )
                    conn.commit()
                st.success("Catatan tersimpan.")
        for item in notes:
            st.caption(f"{item['created_at'][:16]} — {item['body']}")


# -------------------------------------------------------------- Makalah Riset
def page_paper() -> None:
    st.subheader("Makalah Riset")
    with db.session() as conn:
        news = conn.execute(
            "SELECT id, title, source, category FROM news_articles "
            "ORDER BY manual_priority DESC, relevance_score DESC LIMIT 300").fetchall()
        papers = conn.execute("SELECT * FROM research_papers ORDER BY id DESC LIMIT 100").fetchall()

    st.markdown("**1. Pilih berita terkait** (satu atau beberapa)")
    selected = st.multiselect(
        "Berita", [r["id"] for r in news],
        format_func=lambda i: next((f"#{r['id']} — {r['title'][:85]} ({r['source']})" for r in news if r["id"] == i), str(i)),
    )
    c1, c2 = st.columns([2, 1])
    focus = c1.text_input("Fokus riset (opsional)", placeholder="Transmisi kebijakan moneter AS ke pasar keuangan Indonesia")
    profile = c2.selectbox("Profil model", ["LONG_REPORT", "DEEP_RESEARCH", "GENERAL_ANALYSIS"])
    if st.button("Buat makalah", type="primary"):
        if not selected:
            st.warning("Pilih minimal satu berita.")
        else:
            with st.spinner("Menyusun makalah..."):
                result = analysis.generate_paper(selected, focus=focus, profile=profile)
            st.success(f"Makalah #{result['id']} tersimpan. Model: {result['provider']} / {result['model']}")
            for warning in result["warnings"]:
                st.warning(warning)
            st.rerun()

    if papers:
        st.divider()
        st.markdown("**2. Edit dan ekspor makalah tersimpan**")
        options = {f"#{r['id']} — {r['title'][:90]} ({r['created_at'][:10]})": r for r in papers}
        label = st.selectbox("Makalah", list(options))
        record = options[label]
        edited = st.text_area("Isi makalah", record["content_md"], height=480)
        c1, c2, c3 = st.columns(3)
        if c1.button("Simpan perubahan"):
            analysis.update_paper(record["id"], edited, status="review")
            st.success("Perubahan tersimpan (database dan berkas Markdown asli).")
        c2.download_button("Unduh Markdown", edited.encode("utf-8"),
                           file_name=f"makalah-{record['id']}.md", mime="text/markdown")
        docx = docx_bytes(edited, f"makalah-{record['id']}")
        if docx:
            c3.download_button("Unduh DOCX", docx, file_name=f"makalah-{record['id']}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        st.caption(f"Model: {record['provider']} / {record['model']} · Status: {record['status']} · "
                   f"Verifikasi: {record['verification']} · Sumber: {record['news_ids']}")
        for warning in parse_json_field(record["warnings"], []):
            st.warning(warning)
        if record["file_path"]:
            st.caption(f"Berkas tersimpan: {record['file_path']}")
        if record["evidence"]:
            with st.expander("Jejak bukti (audit)"):
                st.json(parse_json_field(record["evidence"], {}))
        with st.expander("Pratinjau Markdown", expanded=False):
            st.markdown(edited)
    else:
        st.info("Belum ada makalah tersimpan.")


# -------------------------------------------------------------- Pengaturan AI
def page_ai() -> None:
    st.subheader("Pengaturan AI")
    st.caption(
        "Kunci API hanya dibaca dari environment variable (.env) dan tidak pernah disimpan di database. "
        "Semua penyedia memakai endpoint chat completions yang kompatibel OpenAI."
    )
    provider_rows = providers.list_providers()
    for provider in provider_rows:
        title = (f"{provider['name']} · {'kunci tersedia' if provider['api_key_present'] else 'kunci belum diset'} "
                 f"· status {provider['status']}")
        with st.expander(title):
            c1, c2, c3 = st.columns([1, 1, 2])
            enabled = c1.checkbox("Aktif", bool(provider["enabled"]), key=f"en_{provider['name']}")
            priority = c2.number_input("Prioritas (kecil = didahulukan)", 1, 999,
                                       int(provider["priority"]), key=f"pr_{provider['name']}")
            models_text = c3.text_area(
                "Model IDs (pisahkan baris atau koma)",
                "\n".join(provider["models"]), key=f"md_{provider['name']}",
            )
            st.caption(
                f"Base URL: `{provider['base_url']}` · Env kunci: `{provider['api_key_env']}` · "
                f"Free tier: {'ya' if provider['free_tier'] else 'tidak'} · "
                f"Sukses terakhir: {provider['last_success'] or '-'} · Kesalahan terakhir: "
                f"{(provider['last_error'] or '-')[:200]}"
            )
            if st.button("Simpan penyedia", key=f"sv_{provider['name']}"):
                models = [m.strip() for m in models_text.replace(",", "\n").splitlines() if m.strip()]
                providers.update_provider(
                    provider["name"], enabled=int(enabled), priority=int(priority), models=models
                )
                st.success("Tersimpan.")
                st.rerun()

    st.divider()
    st.markdown("### Preferensi model per profil")
    st.caption("Mode otomatis mengikuti prioritas penyedia. Mode manual memakai model pilihan lebih dulu, "
               "lalu tetap beralih ke model lain bila gagal.")
    names = [p["name"] for p in provider_rows]
    for profile in config.AI_PROFILES:
        current = db.get_profile_config(profile)
        with st.expander(f"{profile} · mode {current['mode']}"):
            mode = st.radio("Mode", ["auto", "manual"], index=0 if current["mode"] == "auto" else 1,
                            horizontal=True, key=f"mode_{profile}")
            provider_choice = st.selectbox("Penyedia pilihan", ["-"] + names,
                                           index=(names.index(current["provider"]) + 1)
                                           if current.get("provider") in names else 0,
                                           key=f"prov_{profile}", disabled=(mode == "auto"))
            model_options = []
            if provider_choice != "-":
                for p in provider_rows:
                    if p["name"] == provider_choice:
                        model_options = p["models"]
            model_choice = st.selectbox(
                "Model pilihan", ["-"] + model_options,
                index=(model_options.index(current["model"]) + 1)
                if current.get("model") in model_options else 0,
                key=f"mdl_{profile}", disabled=(mode == "auto"),
            )
            if st.button("Simpan profil", key=f"save_{profile}"):
                db.set_setting(f"ai_profile_{profile}", {
                    "mode": mode,
                    "provider": "" if provider_choice == "-" else provider_choice,
                    "model": "" if model_choice == "-" else model_choice,
                })
                st.success("Profil tersimpan.")

    st.divider()
    c1, c2, _ = st.columns([1, 1, 2])
    if c1.button("Uji cepat semua penyedia"):
        with st.spinner("Mengirim permintaan uji..."):
            result = providers.chat(
                [{"role": "user", "content": "Balas satu kata: OK"}], profile="FAST_SUMMARY")
        if result.ok:
            st.success(f"Berhasil lewat {result.label}")
        else:
            st.error(f"Semua penyedia gagal: {result.error}")
        st.dataframe(pd.DataFrame([a.__dict__ for a in result.attempts]), hide_index=True,
                     width="stretch")
    if c2.button("Reset status rate-limit"):
        providers.reset_cooldowns()
        st.success("Status dan cooldown direset.")
        st.rerun()

    st.markdown("### Riwayat permintaan AI")
    logs = providers.recent_logs(60)
    if logs:
        frame = pd.DataFrame(logs)
        st.dataframe(frame[["created_at", "provider", "model", "profile", "status", "http_status",
                            "latency_ms", "error"]], hide_index=True, width="stretch")
        usage = frame.groupby(["provider", "status"]).size().reset_index(name="jumlah")
        st.dataframe(usage, hide_index=True, width="stretch")
    else:
        st.info("Belum ada permintaan AI tercatat.")


# --------------------------------------------------------------------- Arsip
def page_archive() -> None:
    st.subheader("Arsip")
    search = st.text_input("Cari arsip (judul)")
    tabs = st.tabs(["Analisis", "Makalah", "Berita", "Catatan"])
    with db.session() as conn:
        if search:
            analyses = conn.execute(
                "SELECT * FROM research_analyses WHERE lower(title) LIKE ? ORDER BY id DESC",
                (f"%{search.lower()}%",)).fetchall()
            papers = conn.execute(
                "SELECT * FROM research_papers WHERE lower(title) LIKE ? ORDER BY id DESC",
                (f"%{search.lower()}%",)).fetchall()
            notes = conn.execute(
                "SELECT * FROM research_notes WHERE lower(body) LIKE ? ORDER BY id DESC",
                (f"%{search.lower()}%",)).fetchall()
        else:
            analyses = conn.execute("SELECT * FROM research_analyses ORDER BY id DESC").fetchall()
            papers = conn.execute("SELECT * FROM research_papers ORDER BY id DESC").fetchall()
            notes = conn.execute("SELECT * FROM research_notes ORDER BY id DESC").fetchall()
        news_count = conn.execute("SELECT count(*) c FROM news_articles").fetchone()["c"]

    with tabs[0]:
        if analyses:
            frame = pd.DataFrame([{k: r[k] for k in ("id", "title", "category", "provider", "model",
                                                     "status", "verification", "created_at")} for r in analyses])
            st.dataframe(frame, hide_index=True, width="stretch")
            options = {f"#{r['id']} — {r['title'][:90]}": r for r in analyses}
            label = st.selectbox("Lihat analisis", list(options), key="arc_a")
            record = options[label]
            for warning in parse_json_field(record["warnings"], []):
                st.warning(warning)
            st.caption(f"Model: {record['provider']} / {record['model']} · "
                       f"Verifikasi: {record['verification']} · Berkas: {record['file_path'] or '-'}")
            st.markdown(record["content_md"])
            c1, c2 = st.columns(2)
            c1.download_button("Unduh Markdown", record["content_md"].encode("utf-8"),
                               file_name=f"analisis-{record['id']}.md", mime="text/markdown",
                               key=f"dl_a_{record['id']}")
            c2.download_button("Unduh JSON", json.dumps(dict(record), ensure_ascii=False, indent=2).encode("utf-8"),
                               file_name=f"analisis-{record['id']}.json", mime="application/json",
                               key=f"dlj_a_{record['id']}")
        else:
            st.info("Belum ada analisis tersimpan.")

    with tabs[1]:
        if papers:
            frame = pd.DataFrame([{k: r[k] for k in ("id", "title", "category", "provider", "model",
                                                     "status", "verification", "created_at")} for r in papers])
            st.dataframe(frame, hide_index=True, width="stretch")
            options = {f"#{r['id']} — {r['title'][:90]}": r for r in papers}
            label = st.selectbox("Lihat makalah", list(options), key="arc_p")
            record = options[label]
            for warning in parse_json_field(record["warnings"], []):
                st.warning(warning)
            st.caption(f"Model: {record['provider']} / {record['model']} · "
                       f"Verifikasi: {record['verification']} · Berkas: {record['file_path'] or '-'}")
            st.markdown(record["content_md"])
            c1, c2 = st.columns(2)
            c1.download_button("Unduh Markdown", record["content_md"].encode("utf-8"),
                               file_name=f"makalah-{record['id']}.md", mime="text/markdown",
                               key=f"dl_p_{record['id']}")
            c2.download_button("Unduh JSON", json.dumps(dict(record), ensure_ascii=False, indent=2).encode("utf-8"),
                               file_name=f"makalah-{record['id']}.json", mime="application/json",
                               key=f"dlj_p_{record['id']}")
        else:
            st.info("Belum ada makalah tersimpan.")

    with tabs[2]:
        st.write(f"{news_count} berita tersimpan di database. Ekspor penuh untuk arsip pribadi:")
        with db.session() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM news_articles ORDER BY id").fetchall()]
        if rows:
            frame = pd.DataFrame(rows)
            st.download_button("Unduh CSV", frame.to_csv(index=False).encode("utf-8"),
                               file_name="berita-ierp.csv", mime="text/csv")
            st.download_button("Unduh JSON", json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8"),
                               file_name="berita-ierp.json", mime="application/json")
        else:
            st.info("Belum ada berita.")
        st.divider()
        st.markdown("**Cadangan database**")
        st.caption("Salinan penuh SQLite (berita, indikator, analisis, catatan) untuk disimpan sendiri.")
        if st.button("Siapkan cadangan database"):
            stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
            target = db.backup_to(config.EXPORT_DIR / f"ierp-backup-{stamp}.db")
            st.session_state["backup_path"] = str(target)
        if st.session_state.get("backup_path"):
            backup_file = Path(st.session_state["backup_path"])
            if backup_file.exists():
                st.download_button("Unduh cadangan .db", backup_file.read_bytes(),
                                   file_name=backup_file.name, mime="application/x-sqlite3")

    with tabs[3]:
        if notes:
            st.dataframe(pd.DataFrame([dict(r) for r in notes]), hide_index=True, width="stretch")
        else:
            st.info("Belum ada catatan.")


# ---------------------------------------------------------------------- Utama
def main() -> None:
    st.sidebar.title("IERP")
    st.sidebar.caption("Independent Economic Research Platform — lokal, tanpa biaya")
    page = st.sidebar.radio("Navigasi", PAGES)
    st.sidebar.divider()
    try:
        with db.session() as conn:
            total = conn.execute("SELECT count(*) c FROM news_articles").fetchone()["c"]
        active_providers = sum(1 for p in providers.list_providers() if p["available"])
        st.sidebar.metric("Berita tersimpan", total)
        st.sidebar.caption(f"Penyedia AI siap: {active_providers}")
        if active_providers == 0:
            st.sidebar.warning("Mode non-AI aktif. Semua fungsi dasar tetap berjalan.")
    except Exception as exc:  # noqa: BLE001
        st.sidebar.error(f"Database: {exc}")

    render_flash()
    {
        "Ringkasan": page_overview,
        "Pemantau Berita": page_news,
        "Data Ekonomi": page_econ,
        "Ruang Riset": page_workspace,
        "Makalah Riset": page_paper,
        "Pengaturan AI": page_ai,
        "Arsip": page_archive,
    }[page]()

    st.sidebar.divider()
    st.sidebar.caption(
        "Skor relevansi bersifat heuristik. Keluaran AI wajib ditinjau manusia sebelum dipublikasikan. "
        "Aplikasi tidak menyalin teks penuh artikel berbayar."
    )


if __name__ == "__main__":
    main()
