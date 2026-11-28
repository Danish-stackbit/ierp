"""Pembuat keluaran riset: template non-AI, validasi, pemeriksaan sitasi, ekspor."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from ierp import config

NON_AI_BANNER = (
    "> **Mode non-AI.** Tidak ada penyedia AI yang berhasil menjawab (kuota habis, kunci belum "
    "diset, atau gangguan jaringan). Bagian berikut dihasilkan dari template terstruktur dan "
    "hanya memuat metadata berita serta data indikator yang benar-benar tersimpan. "
    "Tidak ada kesimpulan analitis yang dibuat otomatis."
)

DISCLAIMER = (
    "> **Catatan:** dokumen ini dihasilkan dengan bantuan perangkat lunak dan **bukan** makalah yang "
    "telah ditelaah sejawat (peer-reviewed). Semua angka, kutipan, dan klaim wajib diperiksa pada "
    "sumber primer yang tercantum sebelum dipublikasikan."
)

MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]

URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+")


def slugify(text: str, max_len: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (slug or "tanpa-judul")[:max_len].strip("-")


def today_stamp() -> str:
    return dt.date.today().isoformat()


def _fmt_article_facts(article: dict) -> list[str]:
    return [
        f"- **Judul:** {article.get('title', '-')}",
        f"- **Sumber:** {article.get('source', '-')} ({article.get('source_type', '-')})",
        f"- **Tanggal terbit:** {article.get('published_at') or 'tidak tersedia'}",
        f"- **Kategori:** {article.get('category', '-')}",
        f"- **Wilayah:** {article.get('region', '-')}",
        f"- **Skor relevansi heuristik:** {article.get('relevance_score', 0)}/100 "
        f"({article.get('score_reason') or 'tanpa rincian'})",
        f"- **URL asli:** {article.get('url', '-')}",
    ]


def _indicator_lines(indicators: list[dict]) -> list[str]:
    if not indicators:
        return ["- Tidak ada data indikator yang tersimpan untuk topik ini. Data dianggap tidak tersedia."]
    lines = []
    for item in indicators:
        lines.append(
            f"- {item['name']} — {item['country']}: {item['value']} {item['unit']} "
            f"(periode {item['obs_date']}, sumber {item['provider']}, {item['source_url']})"
        )
    return lines


def template_analysis(article: dict, indicators: list[dict]) -> str:
    title = article.get("title", "Berita ekonomi")
    description = article.get("description") or "Deskripsi RSS tidak tersedia."
    facts = "\n".join(_fmt_article_facts(article))
    inds = "\n".join(_indicator_lines(indicators))
    return f"""{NON_AI_BANNER}

## 1. Ringkasan Eksekutif
[NON-AI] Judul: {title}. Sumber: {article.get('source', '-')}. Kategori otomatis:
{article.get('category', '-')}. Ringkasan naratif tidak dihasilkan karena tidak ada model AI aktif.

## 2. Apa yang Terjadi?
[FAKTA] Deskripsi tersedia dari feed RSS: {description}

## 3. Latar Belakang Ekonomi
[KONTEKS] Bagian ini memerlukan model AI untuk menjelaskan latar belakang. Metadata yang tersimpan:
{facts}

## 4. Fakta dan Bukti Kunci
[FAKTA] Hanya metadata di atas yang terverifikasi otomatis. Isi berita lengkap tidak disalin
(excerpt RSS saja) sehingga klaim rinci harus diperiksa langsung pada URL asli.

## 5. Indikator Ekonomi yang Relevan
{inds}

## 6. Mekanisme Ekonomi
[INTERPRETASI] Belum dianalisis. Mekanisme transmisi (biaya pinjaman, konsumsi, investasi,
ekspektasi inflasi, yield obligasi, arus modal, nilai tukar) memerlukan penjelasan analis atau model AI.

## 7. Mengapa Ini Penting?
Belum dapat dinilai otomatis. Skor relevansi heuristik: {article.get('relevance_score', 0)}/100.

## 8. Potensi Dampak Ekonomi Global
Belum dianalisis (mode non-AI).

## 9. Dampak bagi Negara Berkembang
Belum dianalisis (mode non-AI).

## 10. Potensi Dampak bagi Indonesia dan Asia Tenggara
Belum dianalisis (mode non-AI).

## 11. Implikasi bagi Dunia Usaha dan Industri
Belum dianalisis (mode non-AI).

## 12. Risiko dan Ketidakpastian
[KETERBATASAN] Analisis naratif tidak tersedia; kesimpulan apa pun belum diverifikasi.

## 13. Skenario Alternatif
Belum disusun.

## 14. Apa yang Perlu Dipantau Selanjutnya?
- Rilis data resmi berikutnya dari {article.get('source', 'sumber terkait')}.
- Perkembangan pada kategori {article.get('category', '-')}.

## 15. Sumber dan Referensi
{apa_reference(article)}

> Catatan: bagian bertanda [NON-AI] hanya berisi metadata dan data resmi tersimpan.
"""


def template_paper(articles: list[dict], indicators: list[dict], focus: str = "") -> str:
    headline = articles[0].get("title", "Isu Ekonomi") if articles else "Isu Ekonomi"
    title = focus or f"Analisis Ekonomi: {headline}"
    sources_md = "\n\n".join(apa_reference(a) for a in articles) or "Tidak ada sumber."
    inds = "\n".join(_indicator_lines(indicators)) or "Tidak ada indikator tersimpan."
    news_list = "\n".join(
        f"- {a.get('source', '-')} — {a.get('title', '-')} ({a.get('url', '-')})" for a in articles
    )
    return f"""{NON_AI_BANNER}

## 1. Judul
{title}

## 2. Abstrak
[KETERBATASAN] Abstrak analitis tidak dihasilkan karena tidak ada model AI aktif. Dokumen ini
merangkum {len(articles)} berita terpilih dan {len(indicators)} observasi indikator yang tersimpan.

## 3. Kata Kunci
makroekonomi, {articles[0].get('category', 'ekonomi') if articles else 'ekonomi'}, Indonesia, data resmi

## 4. Pendahuluan
[FAKTA] Dokumen disusun dari berita berikut:
{news_list}

## 5. Latar Belakang dan Konteks
[KONTEKS] Diperlukan penulisan manual oleh peneliti.

## 6. Pertanyaan Penelitian
1. Apa perkembangan utama yang dilaporkan sumber-sumber di atas?
2. Bagaimana indikator ekonomi terkait bergerak pada periode yang tersedia?
3. Apa implikasi potensial bagi Indonesia dan Asia Tenggara? (perlu analisis lanjutan)

## 7. Metodologi Penelitian
[FAKTA] Dokumen disusun dari {len(articles)} berita terpilih dan {len(indicators)} observasi indikator
yang tersimpan pada basis data. Setiap angka dicatat beserta satuan, periode acuan, dan sumbernya.
[KETERBATASAN] Tidak ada analisis kausal otomatis pada mode non-AI; tabel verifikasi pada bagian 8
dihasilkan oleh mesin verifikasi IERP dari rekaman sumber, bukan oleh model bahasa.

Indikator tersimpan:
{inds}

Sumber berita:
{sources_md}

## 8. Tabel Verifikasi Data
Tabel verifikasi dilampirkan otomatis oleh mesin verifikasi IERP.

## 9. Kerangka Ekonomi
[KETERBATASAN] Kerangka analitis belum disusun (mode non-AI).

## 10. Analisis dan Pembahasan
[KETERBATASAN] Tidak ada analisis naratif otomatis. Bagian ini perlu ditulis peneliti.

## 11. Mekanisme Transmisi Ekonomi
[KETERBATASAN] Belum dianalisis. Saluran yang perlu dibahas manual: harga produsen ke harga
konsumen, upah ke biaya per unit, produktivitas ke margin, harga impor ke inflasi domestik, dan
ekspektasi inflasi ke suku bunga.

## 12. Interpretasi Alternatif
[KETERBATASAN] Belum disusun. Pertimbangkan bias komposisi, efek musiman, revisi data, dan
kemungkinan bahwa pergerakan yang sama memiliki penyebab lain.

## 13. Potensi Implikasi Ekonomi
Belum dianalisis.

## 14. Risiko dan Ketidakpastian
- Angka dapat direvisi pada rilis berikutnya.
- Data indikator mungkin tidak sebaris waktu dengan berita.
- Sebagian klaim belum diverifikasi pada sumber primer.

## 15. Keterbatasan Data
- Dokumen dibuat tanpa model AI; tidak ada interpretasi otomatis.
- Cakupan data terbatas pada yang tersimpan di basis data lokal.
- Tidak ada data volume perdagangan, margin, atau ekspektasi inflasi.

## 16. Kesimpulan
[KETERBATASAN] Kesimpulan analitis belum tersedia.

## 17. Referensi
{sources_md}

> Dokumen ini bukan makalah yang telah ditelaah sejawat (peer-reviewed) dan belum siap terbit.
"""


def replace_section(text: str, num: str, title: str, body: str) -> str:
    """Ganti isi satu bagian tanpa menyentuh heading dan bagian lain."""
    match = _heading_pattern(num, title).search(text or "")
    if not match:
        return text
    rest = text[match.end():]
    following = re.search(r"^#{1,4}[ \t]", rest, re.MULTILINE)
    tail = rest[following.start():] if following else ""
    return text[:match.end()] + "\n\n" + body.strip() + "\n\n" + tail


def human_review_checklist(summary: dict | None = None) -> str:
    """Daftar periksa tinjauan manusia yang selalu menempel di akhir makalah."""
    counts = summary or {}
    lines = [
        "---",
        "",
        "## Daftar Periksa Tinjauan Manusia",
        "",
        "- [ ] Setiap angka pada Tabel Verifikasi Data sudah dibandingkan dengan sumber primer.",
        "- [ ] Klaim berstatus *belum terverifikasi* sudah dicoret, diperbaiki, atau diberi catatan.",
        "- [ ] Satuan dan periode acuan (bulanan, kuartalan, tahunan, annualized) sudah diperiksa ulang.",
        "- [ ] Semua tautan sumber dapat dibuka dan mengarah ke publikasi yang dimaksud.",
        "- [ ] Interpretasi dipisahkan dari fakta; hipotesis diberi label [HIPOTESIS].",
        "- [ ] Tidak ada klaim sebab-akibat tanpa bukti identifikasi yang memadai.",
        "- [ ] Keterbatasan data dan ketidakpastian sudah dinyatakan.",
        "- [ ] Makalah belum ditandai siap terbit sebelum seluruh butir di atas selesai.",
    ]
    if counts:
        lines += [
            "",
            f"Ringkasan klaim: {counts.get('total', 0)} total · {counts.get('VERIFIED', 0)} terverifikasi · "
            f"{counts.get('PARTIALLY_VERIFIED', 0)} terverifikasi sebagian · "
            f"{counts.get('UNVERIFIED', 0)} belum terverifikasi · "
            f"{counts.get('CONTRADICTED', 0)} bertentangan · "
            f"{counts.get('SOURCE_UNAVAILABLE', 0)} sumber tidak tersedia.",
        ]
    return "\n".join(lines) + "\n"


def apa_reference(article: dict) -> str:
    """Referensi gaya APA 7 dengan tanggal Indonesia; tidak pernah mengarang URL."""
    source = article.get("source") or "Sumber tidak dikenal"
    raw_date = (article.get("published_at") or "")[:10]
    date_part = "n.d."
    if len(raw_date) == 10:
        try:
            parsed = dt.date.fromisoformat(raw_date)
            date_part = f"{parsed.year}, {parsed.day} {MONTHS_ID[parsed.month - 1]}"
        except ValueError:
            date_part = raw_date[:4] or "n.d."
    elif len(raw_date) == 4 and raw_date.isdigit():
        date_part = raw_date
    title = (article.get("title") or "").strip().rstrip(".")
    url = (article.get("url") or "").strip()
    url_part = url if url.startswith("http") else "URL tidak tersedia"
    return f"{source}. ({date_part}). *{title}*. {url_part}"


def _heading_pattern(num: str, title: str) -> re.Pattern:
    """Toleran terhadap '## 1. Judul', '### **1. Judul**', atau '## Judul'."""
    return re.compile(
        rf"^#{{1,4}}[ \t]*\**[ \t]*(?:{re.escape(num)}[.)]?[ \t]*)?\**[ \t]*{re.escape(title)}",
        re.IGNORECASE | re.MULTILINE,
    )


def missing_sections(text: str, sections: list[tuple[str, str]]) -> list[str]:
    return [f"{num}. {title}" for num, title in sections if not _heading_pattern(num, title).search(text or "")]


def section_text(text: str, num: str, title: str) -> str:
    match = _heading_pattern(num, title).search(text or "")
    if not match:
        return ""
    rest = text[match.end():]
    following = re.search(r"^#{1,4}[ \t]", rest, re.MULTILINE)
    return (rest[: following.start()] if following else rest).strip()


def host_of(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def unlisted_urls(text: str, allowed_sources: list[str]) -> list[str]:
    """URL pada keluaran AI yang domainnya tidak ada pada sumber yang diberikan.

    Dipakai untuk memperingatkan kemungkinan sitasi/tautan yang dikarang model.
    """
    allowed_hosts = {host_of(u) for u in allowed_sources if host_of(u)}
    unknown: set[str] = set()
    for raw in URL_RE.findall(text or ""):
        cleaned = raw.rstrip(".,;:!?)")
        host = host_of(cleaned)
        if not host or host in allowed_hosts:
            continue
        unknown.add(cleaned)
    return sorted(unknown)


def ensure_dirs() -> None:
    for d in (
        config.ANALYSIS_DIR, config.PAPER_DIR, config.DAILY_DIR, config.EXPORT_DIR,
        config.REPORT_DIR / "daily", config.REPORT_DIR / "weekly", config.REPORT_DIR / "monthly",
    ):
        d.mkdir(parents=True, exist_ok=True)


def relative_path(path: Path) -> str:
    """Simpan path relatif terhadap akar proyek agar database tetap portabel."""
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(config.ROOT))
    except ValueError:
        return str(resolved)


def resolve_saved_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (config.ROOT / path)


def save_markdown(folder: Path, name: str, text: str) -> Path:
    ensure_dirs()
    path = Path(folder) / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    return path


def markdown_to_docx(text: str, path: Path) -> Path | None:
    """Konversi sederhana Markdown -> DOCX. Kembalikan None jika python-docx tidak ada."""
    try:
        from docx import Document
    except ImportError:
        return None
    document = Document()
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line:
            document.add_paragraph("")
            continue
        if line.startswith("### "):
            document.add_heading(line[4:].strip(), level=3)
        elif line.startswith("## "):
            document.add_heading(line[3:].strip(), level=2)
        elif line.startswith("# "):
            document.add_heading(line[2:].strip(), level=1)
        elif line.startswith(("- ", "* ")):
            document.add_paragraph(line[2:].strip(), style="List Bullet")
        elif line.startswith(">"):
            document.add_paragraph(line.lstrip("> ").strip(), style="Intense Quote")
        else:
            document.add_paragraph(re.sub(r"\*\*(.+?)\*\*", r"\1", line))
    document.save(str(path))
    return path


def write_json(path: Path, payload) -> Path:
    ensure_dirs()
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_daily_brief(conn, limit: int = 12) -> str:
    today = today_stamp()
    rows = conn.execute(
        """SELECT * FROM news_articles
        WHERE date(coalesce(published_at, fetched_at)) = ?
        ORDER BY relevance_score DESC LIMIT ?""",
        (today, limit),
    ).fetchall()
    if not rows:
        rows = conn.execute(
            "SELECT * FROM news_articles ORDER BY coalesce(published_at, fetched_at) DESC LIMIT ?",
            (limit,),
        ).fetchall()
    lines = [
        f"# Ringkasan Harian Ekonomi — {today}", "",
        "Ringkasan ini dihasilkan otomatis dari metadata RSS tanpa model AI. "
        "Skor relevansi bersifat heuristik, bukan penilaian objektif.", "",
    ]
    if not rows:
        lines.append("Belum ada berita tersimpan. Jalankan pengumpulan berita terlebih dahulu.")
    for idx, row in enumerate(rows, start=1):
        lines.append(f"## {idx}. {row['title']}")
        lines.append(
            f"- Sumber: {row['source']} | Kategori: {row['category']} | "
            f"Skor: {row['relevance_score']}/100 | Terbit: {row['published_at'] or 'tidak tersedia'}"
        )
        if row["description"]:
            lines.append(f"- Ringkasan RSS: {row['description'][:300]}")
        lines.append(f"- URL: {row['url']}")
        lines.append("")
    text = "\n".join(lines)
    save_markdown(config.DAILY_DIR, f"ringkasan-{today}", text)
    return text
