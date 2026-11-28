"""IERP — dashboard Streamlit."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
import streamlit.components.v1 as components

from ierp import analysis, classify, collect, config, db, econ, reports, verification
from ierp.ai import providers
from ierp.deep_research import brief as dr_brief, engine as dr_engine
from ierp.publication import service as pub_service, store as pub_store, themes as pub_themes

st.set_page_config(page_title="IERP — Riset Ekonomi Independen", page_icon="📊", layout="wide")
db.init_db()
config.ensure_dirs()

PAGES = [
    "Ringkasan",
    "Pemantau Berita",
    "Data Ekonomi",
    "Ruang Riset",
    "Makalah Riset",
    "Riset Mendalam",
    "Publication Studio",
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
    topic_labels = {"": "Tanpa paket verifikasi"}
    for item in verification.topics():
        topic_labels[item["key"]] = f"{item['label']} — {item['claim_count']} klaim"
    topic_choice = st.selectbox(
        "Paket verifikasi fakta", list(topic_labels), format_func=lambda key: topic_labels[key],
        help="Tabel verifikasi makalah dihasilkan dari rekaman sumber primer, bukan dari keluaran model AI.",
    )
    if st.button("Buat makalah", type="primary"):
        if not selected:
            st.warning("Pilih minimal satu berita.")
        else:
            with st.spinner("Menyusun makalah..."):
                result = analysis.generate_paper(selected, focus=focus, profile=profile,
                                                 verification_topic=topic_choice)
            st.success(f"Makalah #{result['id']} tersimpan. Model: {result['provider']} / {result['model']}")
            claims = result.get("claims") or {}
            if claims.get("total"):
                st.info(
                    f"Verifikasi: {claims['VERIFIED']} terverifikasi · "
                    f"{claims['PARTIALLY_VERIFIED']} sebagian · {claims['UNVERIFIED']} belum · "
                    f"{claims['CONTRADICTED']} bertentangan · {claims['SOURCE_UNAVAILABLE']} sumber tidak tersedia"
                )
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
        if st.button("Simpan perubahan"):
            analysis.update_paper(record["id"], edited, status="review")
            st.success("Perubahan tersimpan (database dan berkas Markdown asli).")
        st.caption("Ekspor Markdown, DOCX, dan JSON verifikasi tersedia pada bagian E di bawah.")
        st.caption(f"Model: {record['provider']} / {record['model']} · Status: {record['status']} · "
                   f"Verifikasi: {record['verification']} · Sumber: {record['news_ids']}")
        for warning in parse_json_field(record["warnings"], []):
            st.warning(warning)
        if record["file_path"]:
            st.caption(f"Berkas tersimpan: {record['file_path']}")

        # ------------------------------------------------------ verifikasi & tinjauan
        claims = verification.claims_for_paper(record["id"])
        stats = verification.summary(claims)
        quality = verification.quality(claims)

        st.divider()
        st.markdown("### A. Ringkasan verifikasi")
        metrics = [
            ("Total klaim", stats["total"]), ("Terverifikasi", stats[verification.VERIFIED]),
            ("Sebagian", stats[verification.PARTIALLY_VERIFIED]),
            ("Belum", stats[verification.UNVERIFIED]),
            ("Bertentangan", stats[verification.CONTRADICTED]),
            ("Sumber tidak ada", stats[verification.SOURCE_UNAVAILABLE]),
        ]
        for column, (label, value) in zip(st.columns(6), metrics):
            column.metric(label, value)
        st.caption(f"Kelengkapan bukti: {quality['completeness_pct']}% · "
                   f"Ditandai siap terbit: {'ya' if quality['publication_ready'] else 'belum'}")
        if claims:
            c1, c2 = st.columns([1, 3])
            if c1.button("Verifikasi ulang daring", key=f"reverify_{record['id']}"):
                with st.spinner("Memeriksa ulang setiap URL sumber..."):
                    updated = verification.verify_claims(claims)
                verification.replacing_claims(record["id"], updated)
                st.success("Status verifikasi diperbarui.")
                st.rerun()
            c2.caption("Memeriksa ulang halaman BLS/World Bank secara langsung. Butuh koneksi internet; "
                       "bila gagal, status menjadi *sumber tidak tersedia* — bukan terverifikasi.")

        st.markdown("### B. Verifikasi sumber")
        if claims:
            frame = pd.DataFrame([
                {
                    "Indikator": c["indicator"],
                    "Nilai dilaporkan": c["reported_value"],
                    "Nilai sumber": c["source_value"] or "-",
                    "Satuan": c["unit"],
                    "Periode acuan": c["reference_period"],
                    "Tanggal publikasi": c["publication_date"] or "-",
                    "Penyesuaian musiman": c["seasonal_adjustment"],
                    "Status laju": c["rate_status"],
                    "URL sumber": c["source_url"],
                    "Status verifikasi": verification.STATUS_LABELS.get(c["status"], c["status"]),
                    "Diverifikasi pada": c["verified_at"] or "-",
                }
                for c in claims
            ])
            st.dataframe(frame, hide_index=True, width="stretch")
        else:
            st.info("Makalah ini belum memiliki klaim terverifikasi. "
                    "Buat ulang dengan memilih paket verifikasi fakta.")

        st.markdown("### C. Kualitas riset")
        if quality["warnings"]:
            for warning in quality["warnings"]:
                st.warning(warning)
        else:
            st.success("Tidak ada peringatan kualitas yang tercatat.")

        st.markdown("### D. Tinjauan manusia")
        if claims:
            decisions = {"": "belum ditinjau", "approved": "setujui bukti",
                         "flagged": "tandai keliru", "corrected": "sudah dikoreksi", "note": "catatan saja"}
            for claim in claims:
                status_label = verification.STATUS_LABELS.get(claim["status"], claim["status"])
                with st.expander(f"{status_label} · {claim['indicator']}", expanded=False):
                    st.caption(f"Dilaporkan: **{claim['reported_value']} {claim['unit']}** · "
                               f"Periode: {claim['reference_period']} · Sumber: {claim['source_url']}")
                    if claim["source_value"]:
                        st.caption(f"Nilai pada sumber: {claim['source_value']} · "
                                   f"Kutipan: {claim['evidence_snippet'] or '-'}")
                    if claim["note"]:
                        st.caption(f"Catatan mesin: {claim['note']}")
                    current = claim["reviewer_decision"] or ""
                    decision = st.radio(
                        "Keputusan peninjau", list(decisions),
                        index=list(decisions).index(current) if current in decisions else 0,
                        format_func=lambda key: decisions[key], horizontal=True,
                        key=f"dec_{claim['id']}",
                    )
                    note = st.text_input("Catatan peninjau", value=claim["reviewer_note"] or "",
                                         key=f"note_{claim['id']}")
                    if st.button("Simpan keputusan", key=f"save_dec_{claim['id']}"):
                        verification.set_review(claim["id"], decision, note)
                        st.success("Keputusan tersimpan.")
                        st.rerun()

        with st.expander("Catatan riset peninjau", expanded=False):
            note_text = st.text_area("Catatan baru", key=f"rnote_{record['id']}",
                                     placeholder="Contoh: angka PPI sudah dicek ulang; tabel BLS berubah pada revisi berikutnya.")
            if st.button("Simpan catatan riset", key=f"rnote_save_{record['id']}"):
                verification.add_review_note(record["id"], note_text)
                st.success("Catatan tersimpan.")
                st.rerun()
            for note in verification.review_notes(record["id"]):
                st.markdown(f"- `{note['created_at'][:16]}` — {note['body']}")

        st.markdown("### E. Ekspor")
        e1, e2, e3 = st.columns(3)
        e1.download_button("Unduh Markdown", edited.encode("utf-8"),
                           file_name=f"makalah-{record['id']}.md", mime="text/markdown",
                           key=f"dl_md_{record['id']}")
        docx = docx_bytes(edited, f"makalah-{record['id']}")
        if docx:
            e2.download_button("Unduh DOCX", docx, file_name=f"makalah-{record['id']}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                               key=f"dl_docx_{record['id']}")
        e3.download_button(
            "Unduh JSON verifikasi",
            json.dumps(verification.to_json(record["id"], claims, dict(record)),
                       ensure_ascii=False, indent=2, default=str).encode("utf-8"),
            file_name=f"makalah-{record['id']}-verifikasi.json", mime="application/json",
            key=f"dl_json_{record['id']}",
        )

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


# ------------------------------------------------------------ Riset Mendalam
def _trim_payload(payload: dict) -> dict:
    """Potong seri data panjang agar tetap bisa diperiksa di layar."""
    trimmed = {}
    for key, value in (payload or {}).items():
        if key == "dataset" and isinstance(value, list):
            trimmed[key] = [
                {**{k: v for k, v in item.items() if k != "series"},
                 "series_tail": (item.get("series") or [])[-5:]}
                for item in value
            ]
        elif isinstance(value, list) and len(value) > 40:
            trimmed[key] = value[:40]
        else:
            trimmed[key] = value
    return trimmed


def page_deep_research() -> None:
    st.subheader("Riset Mendalam")
    st.caption(
        "Mode A (Economic Intelligence Brief) merangkum perkembangan terbaru. Mode B (Deep Macroeconomic "
        "Research) menjalankan 14 tahap riset dengan artefak yang dapat diperiksa. Semua angka dihitung "
        "Python dari data tersimpan; model bahasa hanya menulis penalaran."
    )

    with st.form("deep_research_form"):
        c1, c2 = st.columns([2, 1])
        topic = c1.text_input("Topik riset", placeholder="Tekanan upah dan inflasi jasa di Amerika Serikat")
        mode_label = c2.selectbox("Mode", ["Riset mendalam (Mode B)", "Brief intelijen (Mode A)"])
        question = st.text_input("Pertanyaan riset (opsional, sangat dianjurkan)",
                                 placeholder="Sejauh mana kondisi pasar tenaga kerja menjelaskan persistensi inflasi 2026?")
        c3, c4, c5 = st.columns(3)
        geography = c3.selectbox("Geografi", list(econ.COUNTRIES.values()), index=1)
        period = c4.text_input("Periode", placeholder="2015–2026")
        depth = c5.selectbox("Kedalaman", ["ringkas", "standard", "dalam"], index=1)
        use_ai = st.checkbox("Gunakan model AI (bila kunci tersedia)", value=True,
                            help="Tanpa AI, seluruh tahap tetap berjalan dengan hasil deterministik.")
        news_pick = st.multiselect(
            "Berita untuk brief (khusus Mode A)", [],
            help="Pilih berita tersimpan; Mode A tidak mengubah brief menjadi makalah.") if mode_label.startswith("Brief") else []
        submitted = st.form_submit_button("Mulai", type="primary")

    if submitted:
        try:
            if mode_label.startswith("Brief"):
                if not news_pick:
                    st.warning("Pilih minimal satu berita untuk brief.")
                else:
                    with st.spinner("Menyusun brief..."):
                        result = dr_brief.build_brief(news_pick, focus=topic, use_ai=use_ai)
                    st.success(f"Brief #{result['id']} tersimpan.")
                    st.markdown(result["markdown"])
            elif not topic.strip() and not question.strip():
                st.warning("Isi topik atau pertanyaan riset.")
            else:
                project_id = dr_engine.create_project(
                    topic=topic, question=question, geography=geography, period=period,
                    depth=depth, mode=dr_engine.MODE_DEEP)
                st.session_state["dr_project"] = project_id
                st.success(f"Proyek riset #{project_id} dibuat. Jalankan tahap di bawah.")
        except Exception as exc:  # noqa: BLE001
            st.error(f"Gagal memulai: {exc}")

    with db.session() as conn:
        projects = conn.execute("SELECT * FROM research_projects ORDER BY id DESC LIMIT 40").fetchall()
    if not projects:
        st.info("Belum ada proyek riset mendalam.")
        return

    st.divider()
    labels = {f"#{p['id']} — {p['topic'][:80]} ({p['status']})": p["id"] for p in projects}
    default_index = 0
    current = st.session_state.get("dr_project")
    keys = list(labels)
    if current:
        for idx, key in enumerate(keys):
            if labels[key] == current:
                default_index = idx
                break
    chosen = st.selectbox("Proyek riset", keys, index=default_index)
    project_id = labels[chosen]
    st.session_state["dr_project"] = project_id
    info = dr_engine.status(project_id)
    record = info["project"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Progres", f"{info['progress']}%")
    m2.metric("Tahap selesai", len(info["completed"]))
    m3.metric("Tahap gagal", len(info["failed"]))
    m4.metric("Makalah", record.get("paper_id") or "-")
    st.progress(info["progress"] / 100, text=f"Tahap berikutnya: {info['next_step']} — {info['next_name']}")

    b1, b2, b3 = st.columns(3)
    if b1.button("Jalankan tahap berikutnya", key=f"dr_next_{project_id}"):
        if info["next_step"]:
            with st.spinner(f"Menjalankan tahap {info['next_step']}..."):
                result = dr_engine.run_step(project_id, info["next_step"], use_ai=use_ai)
            if result["status"] == "failed":
                st.error(f"Tahap gagal: {result.get('error')}")
            else:
                st.success(f"Tahap {result['step']} selesai ({result.get('method', '-')}).")
            st.rerun()
    if b2.button("Jalankan semua tahap", key=f"dr_all_{project_id}", type="primary"):
        progress = st.progress(0, text="Menyiapkan...")
        runner = [num for num, _, _ in dr_engine.STEPS]
        errors = []
        for idx, num in enumerate(runner, start=1):
            progress.progress((idx - 1) / len(runner),
                              text=f"Tahap {num}: {dr_engine.STEP_NAMES[num]}")
            result = dr_engine.run_step(project_id, num, use_ai=use_ai)
            if result["status"] == "failed":
                errors.append(result.get("error"))
                break
            if result["status"] == "skipped":
                continue
        progress.progress(1.0, text="Selesai")
        if errors:
            st.error(f"Riset berhenti pada tahap {result['step']}: {errors[-1]}")
        else:
            st.success("Seluruh tahap selesai.")
        st.rerun()
    if b3.button("Evaluasi kualitas riset", key=f"dr_quality_{project_id}"):
        report = dr_engine.evaluate_quality(project_id)
        st.session_state[f"dr_quality_report_{project_id}"] = report
        st.rerun()
    st.caption("Tahap yang selesai tersimpan di SQLite; setelah gangguan, cukup tekan "
               "\"Jalankan semua tahap\" untuk melanjutkan.")

    st.markdown("### Tahap riset")
    status_labels = {"pending": "belum", "running": "berjalan", "done": "selesai",
                     "failed": "gagal", "skipped": "dilewati"}
    st.dataframe(pd.DataFrame([
        {"#": row["step"], "Tahap": row["name"], "Status": status_labels.get(row["status"], row["status"]),
         "Metode": (row.get("method") or "-")[:80], "Gagal": (row.get("error") or "")[:60]}
        for row in info["stages"]]), hide_index=True, width="stretch")

    for row in info["stages"]:
        if row["status"] not in ("done", "skipped") or not row.get("payload_data"):
            continue
        with st.expander(f"{row['step']}. {row['name']} — {status_labels.get(row['status'], row['status'])}"):
            st.json(_trim_payload(row["payload_data"]))

    with db.session() as conn:
        papers = conn.execute("SELECT id, title FROM research_papers WHERE id=?",
                              (record.get("paper_id") or 0,)).fetchone()
    if papers:
        st.markdown(f"### Makalah: {papers['title']}")
        paper = pub_service.load_paper(papers["id"])
        if paper and paper.get("file_path"):
            path = reports.resolve_saved_path(paper["file_path"])
            if path.exists():
                st.download_button("Unduh makalah (Markdown)", path.read_bytes(),
                                   file_name=path.name, mime="text/markdown",
                                   key=f"dr_paper_dl_{papers['id']}")
        if st.button("Kirim ke Publication Studio", key=f"dr_pub_{papers['id']}"):
            try:
                result = pub_service.create_publication(papers["id"], theme="institutional",
                                                        use_ai=use_ai)
                st.success(f"Publikasi #{result['id']} dibuat (tema {result['theme']}). "
                           "Buka halaman Publication Studio.")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Gagal membuat publikasi: {exc}")

    report = st.session_state.get(f"dr_quality_report_{project_id}") or (record.get("quality_json") and
                                                                          json.loads(record["quality_json"]))
    if report:
        st.markdown("### Laporan kualitas riset")
        st.caption(report.get("note", ""))
        q1, q2 = st.columns(2)
        q1.markdown("**Kekuatan**")
        for item in report.get("strengths", []):
            q1.markdown(f"- {item}")
        q2.markdown("**Kelemahan**")
        for item in report.get("weaknesses", []):
            q2.markdown(f"- {item}")
        if report.get("missing_evidence"):
            st.markdown("**Bukti yang masih hilang**")
            for item in report["missing_evidence"]:
                st.markdown(f"- {item}")
        with st.expander("Dimensi penilaian dan rekomendasi"):
            st.json(report.get("dimensions", {}))
            for item in report.get("recommendations", []):
                st.markdown(f"- {item}")

    rows = dr_engine.evidence(project_id)
    if rows:
        st.markdown("### Jejak bukti")
        st.dataframe(pd.DataFrame(rows)[["claim", "claim_type", "source", "reference_period",
                                         "method", "section", "status"]],
                     hide_index=True, width="stretch", height=280)


# ------------------------------------------------------------ Publication Studio
def _publication_downloads(record: dict) -> None:
    files = record.get("files") or {}
    columns = st.columns(4)
    specs = [("pdf", "PDF", "application/pdf"), ("docx", "DOCX",
              "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
             ("html", "HTML", "text/html"), ("markdown", "Markdown", "text/markdown")]
    for column, (kind, label, mime) in zip(columns, specs):
        path = files.get(kind)
        if path and Path(path).exists():
            column.download_button(label, Path(path).read_bytes(), file_name=Path(path).name,
                                   mime=mime, key=f"pub_{kind}_{record['id']}")
        else:
            column.caption(f"{label}: tidak tersedia")
    if files.get("pdf_backend"):
        st.caption(f"Mesin PDF: {files['pdf_backend']}.")


def page_publication() -> None:
    st.subheader("Publication Studio")
    st.caption(
        "Mengubah makalah riset yang sudah ada menjadi dokumen siap terbit. Lima agen berjalan berurutan, "
        "isi riset tidak pernah diubah, dan tidak ada dokumen yang dianggap terbit tanpa persetujuan manusia."
    )
    with db.session() as conn:
        papers = conn.execute(
            "SELECT id, title, category, created_at FROM research_papers ORDER BY id DESC LIMIT 100").fetchall()
    if not papers:
        st.info("Belum ada makalah. Buat makalah lebih dahulu di halaman Makalah Riset atau Riset Mendalam.")
        return

    st.markdown("### A. Buat publikasi baru")
    options = {f"#{p['id']} — {p['title'][:85]} ({p['created_at'][:10]})": p["id"] for p in papers}
    chosen = st.selectbox("Makalah", list(options))
    paper_id = options[chosen]
    with db.session() as conn:
        row = conn.execute("SELECT * FROM research_papers WHERE id=?", (paper_id,)).fetchone()
    theme_rows = pub_themes.specs_table()
    theme_labels = {row["theme"]: row["label"] for row in theme_rows}
    c1, c2, c3 = st.columns([1, 1, 2])
    theme = c1.selectbox("Tema", list(theme_labels), format_func=lambda key: theme_labels[key])
    use_ai = c2.checkbox("Gunakan AI", value=True, key="pub_use_ai",
                         help="Tanpa AI, desain memakai preset tema dan seluruh render tetap berjalan.")
    date_value = c3.date_input("Tanggal publikasi", value=dt.date.today())
    c4, c5, c6 = st.columns([2, 1, 1])
    title = c4.text_input("Judul dokumen", value=row["title"])
    subtitle = c5.text_input("Subjudul", value="")
    author = c6.text_input("Penulis", value="IERP Research Desk")
    with st.expander("Pratinjau identitas visual tema"):
        for spec_row in theme_rows:
            st.markdown(
                f"**{spec_row['label']}** — {spec_row['tagline']}  \n"
                f"<span style='background:{spec_row['accent']};color:#fff;padding:2px 8px;"
                f"border-radius:3px;font-size:12px'>{spec_row['theme']}</span> "
                f"<span style='color:{spec_row['accent']}'>■ warna aksen</span> "
                f"Ukuran dasar {spec_row['base_size_pt']} pt · sampul {spec_row['cover']}",
                unsafe_allow_html=True)
    if st.button("Buat publikasi", type="primary"):
        with st.spinner("Menjalankan lima agen dan merender empat format..."):
            try:
                result = pub_service.create_publication(
                    paper_id, theme=theme, use_ai=use_ai,
                    author=author, subtitle=subtitle,
                    publication_date=str(date_value), path=None)
                if title.strip() and title != row["title"]:
                    pub_service.update_metadata(result["id"], title=title)
                st.session_state["pub_current"] = result["id"]
                st.success(f"Publikasi #{result['id']} v{result['version']} dibuat (tema {result['theme']})."
                           f" Klaim terverifikasi: {result['claims']}")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Gagal membuat publikasi: {exc}")

    publications = pub_store.list_all(limit=100)
    if not publications:
        return
    st.divider()
    st.markdown("### B. Dokumen tersimpan")
    st.dataframe(pd.DataFrame([
        {"ID": p["id"], "Makalah": p["paper_id"], "Versi": p["version"], "Tema": p["theme"],
         "Status": p["status"], "Dibuat": (p.get("created_at") or "")[:16],
         "Kualitas": f"{(p.get('quality') or {}).get('summary', {}).get('pass', 0)} lulus / "
                     f"{(p.get('quality') or {}).get('summary', {}).get('warn', 0)} perhatian / "
                     f"{(p.get('quality') or {}).get('summary', {}).get('fail', 0)} gagal"}
        for p in publications]), hide_index=True, width="stretch")

    labels = {f"#{p['id']} v{p['version']} — {p['title'][:70]} [{p['status']}]": p["id"]
              for p in publications}
    default_index = 0
    current = st.session_state.get("pub_current")
    if current:
        for idx, (label, pid) in enumerate(labels.items()):
            if pid == current:
                default_index = idx
                break
    selected_label = st.selectbox("Pilih dokumen", list(labels), index=default_index)
    pub_id = labels[selected_label]
    st.session_state["pub_current"] = pub_id
    record = pub_store.get(pub_id)
    quality = record.get("quality") or {}
    summary = quality.get("summary", {})

    st.markdown("### C. Laporan kualitas")
    counts = st.columns(4)
    counts[0].metric("Lulus", str(summary.get("pass", 0)))
    counts[1].metric("Perhatian", summary.get("warn", 0))
    counts[2].metric("Gagal", summary.get("fail", 0))
    counts[3].metric("Siap terbit", "ya" if quality.get("publication_ready") else "belum")
    status_map = {"pass": "LULUS", "warn": "PERHATIAN", "fail": "GAGAL"}
    st.dataframe(pd.DataFrame([
        {"Pemeriksaan": c["label"], "Status": status_map.get(c["status"], c["status"]),
         "Keterangan": c["detail"], "Contoh temuan": "; ".join(c.get("items", [])[:3])}
        for c in quality.get("checks", [])]), hide_index=True, width="stretch")
    st.caption(f"Diperiksa: {quality.get('checked_at', '-')}. Persetujuan akhir tetap milik manusia.")

    if record.get("agents"):
        st.markdown("### D. Agen yang dijalankan")
        st.dataframe(pd.DataFrame(record["agents"]), hide_index=True, width="stretch")

    st.markdown("### E. Berkas dan pratinjau")
    _publication_downloads(record)
    files = record.get("files") or {}
    if files.get("html") and Path(files["html"]).exists():
        with st.expander("Pratinjau dokumen (HTML)"):
            components.html(Path(files["html"]).read_text(encoding="utf-8"), height=780,
                            scrolling=True)

    st.markdown("### F. Ubah metadata dan desain")
    meta = record.get("meta") or {}
    c1, c2, c3 = st.columns(3)
    new_title = c1.text_input("Judul", value=meta.get("title", ""), key=f"pt_{pub_id}")
    new_sub = c2.text_input("Subjudul", value=meta.get("subtitle", ""), key=f"ps_{pub_id}")
    new_author = c3.text_input("Penulis", value=meta.get("author", ""), key=f"pa_{pub_id}")
    d1, d2, d3 = st.columns(3)
    if d1.button("Simpan metadata", key=f"save_meta_{pub_id}"):
        pub_service.update_metadata(pub_id, title=new_title, subtitle=new_sub,
                                    author=new_author)
        st.success("Metadata diperbarui dan dokumen dirender ulang.")
        st.rerun()
    regen_theme = d2.selectbox("Tema baru", list(theme_labels), format_func=lambda k: theme_labels[k],
                               key=f"regen_theme_{pub_id}")
    if d2.button("Regenerasi desain", key=f"regen_{pub_id}"):
        with st.spinner("Membuat versi desain baru..."):
            result = pub_service.regenerate_design(pub_id, theme=regen_theme, use_ai=use_ai)
        st.session_state["pub_current"] = result["id"]
        st.success(f"Versi desain baru #{result['id']} v{result['version']} dibuat; isi riset tidak dihasilkan ulang.")
        st.rerun()
    if d3.button("Render ulang berkas", key=f"rerender_{pub_id}"):
        pub_service.rerender(pub_id)
        st.success("Berkas dirender ulang dari model tersimpan.")
        st.rerun()

    st.markdown("### G. Persetujuan manusia")
    st.caption(f"Status saat ini: **{record['status']}** · "
               f"disetujui: {record.get('approved_at') or '-'} oleh {record.get('approved_by') or '-'}")
    e1, e2 = st.columns([1, 2])
    reviewer = e1.text_input("Nama peninjau", value="peninjau manusia", key=f"rev_{pub_id}")
    note = e2.text_input("Catatan keputusan", key=f"note_{pub_id}")
    f1, f2 = st.columns(2)
    if f1.button("Setujui dokumen", key=f"approve_{pub_id}", type="primary"):
        try:
            pub_service.approve(pub_id, "approved", reviewer=reviewer, note=note)
            st.success("Dokumen disetujui.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    if f2.button("Tolak dokumen", key=f"reject_{pub_id}"):
        pub_service.approve(pub_id, "rejected", reviewer=reviewer, note=note)
        st.warning("Dokumen ditolak dan dicatat pada catatan riset.")
        st.rerun()

    with st.expander("Spesifikasi desain (JSON)"):
        st.json(record.get("design") or {})
    with st.expander("Model dokumen terstruktur (ringkas)"):
        doc = record.get("doc") or {}
        st.json({"meta": doc.get("meta", {}),
                 "sections": [{"number": s.get("number"), "title": s.get("title"),
                               "blocks": len(s.get("blocks", []))} for s in doc.get("sections", [])],
                 "charts": [{"id": c.get("id"), "title": c.get("title"), "unit": c.get("unit"),
                             "period": c.get("period")} for c in doc.get("charts", [])],
                 "references": len(doc.get("references", []))})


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
        "Riset Mendalam": page_deep_research,
        "Publication Studio": page_publication,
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
