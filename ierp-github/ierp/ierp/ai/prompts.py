"""Template prompt untuk analisis berita dan makalah riset."""
from __future__ import annotations

ANALYSIS_SECTIONS = [
    ("1", "Ringkasan Eksekutif"),
    ("2", "Apa yang Terjadi?"),
    ("3", "Latar Belakang Ekonomi"),
    ("4", "Fakta dan Bukti Kunci"),
    ("5", "Indikator Ekonomi yang Relevan"),
    ("6", "Mekanisme Ekonomi"),
    ("7", "Mengapa Ini Penting?"),
    ("8", "Potensi Dampak Ekonomi Global"),
    ("9", "Dampak bagi Negara Berkembang"),
    ("10", "Potensi Dampak bagi Indonesia dan Asia Tenggara"),
    ("11", "Implikasi bagi Dunia Usaha dan Industri"),
    ("12", "Risiko dan Ketidakpastian"),
    ("13", "Skenario Alternatif"),
    ("14", "Apa yang Perlu Dipantau Selanjutnya?"),
    ("15", "Sumber dan Referensi"),
]

PAPER_SECTIONS = [
    ("1", "Judul"),
    ("2", "Abstrak"),
    ("3", "Kata Kunci"),
    ("4", "Pendahuluan"),
    ("5", "Latar Belakang dan Konteks"),
    ("6", "Pertanyaan Penelitian"),
    ("7", "Metodologi Penelitian"),
    ("8", "Tabel Verifikasi Data"),
    ("9", "Kerangka Ekonomi"),
    ("10", "Analisis dan Pembahasan"),
    ("11", "Mekanisme Transmisi Ekonomi"),
    ("12", "Interpretasi Alternatif"),
    ("13", "Potensi Implikasi Ekonomi"),
    ("14", "Risiko dan Ketidakpastian"),
    ("15", "Keterbatasan Data"),
    ("16", "Kesimpulan"),
    ("17", "Referensi"),
]

METHOD_RULES = """Aturan metodologis yang WAJIB dipatuhi:
- Bedakan perubahan bulanan (m/m), kuartalan, tahunan (YoY), laju tahunan kuartalan (annualized/SAAR),
  dan angka preliminary vs revised. Sebutkan satuannya setiap kali mengutip angka.
- Jangan pernah mengurangi pertumbuhan ECI dari pertumbuhan produktivitas; keduanya mengukur hal berbeda.
  Untuk biaya tenaga kerja relatif terhadap output, gunakan unit labor costs (ULC).
- Jangan menyimpulkan upah riil dengan membandingkan kenaikan upah nominal (dolar) dengan inflasi CPI.
  Gunakan laju persentase dengan periode acuan yang sama.
- Jangan menyimpulkan perubahan neraca perdagangan dari indeks harga impor/ekspor; indeks itu mengukur harga,
  bukan volume atau nilai.
- Jangan menyatakan satu indikator menyebabkan indikator lain hanya karena keduanya bergerak bersamaan.
  Sebut korelasi sebagai korelasi; mekanisme sebab-akibat harus diberi label [HIPOTESIS] sampai ada bukti."""

LABEL_RULES = """Aturan pelabelan yang WAJIB dipakai:
- [FAKTA] untuk pernyataan yang tercantum langsung pada sumber yang diberikan.
- [KONTEKS] untuk latar belakang historis umum.
- [INTERPRETASI] untuk penalaran analitis Anda sendiri.
- [HIPOTESIS] untuk dugaan yang belum teruji.
- [PROYEKSI] untuk perkiraan ke depan.
Jangan pernah menyajikan hipotesis atau proyeksi sebagai fakta."""

SYSTEM_PROMPT = (
    "Anda adalah asisten riset ekonomi independen yang menulis dalam bahasa Indonesia "
    "profesional. Anda disiplin pada bukti, transparan soal ketidakpastian, dan tidak pernah "
    "mengarang angka, kutipan, tanggal, jurnal, atau URL."
)


def _format_article(article: dict) -> str:
    return (
        f"Judul: {article.get('title', '')}\n"
        f"Sumber: {article.get('source', '')} ({article.get('source_type', '')})\n"
        f"Tanggal terbit: {article.get('published_at') or 'tidak tersedia'}\n"
        f"Kategori: {article.get('category', '')}\n"
        f"Wilayah: {article.get('region', '')}\n"
        f"URL: {article.get('url', '')}\n"
        f"Deskripsi RSS (ringkas, bukan teks penuh): {article.get('description') or 'tidak tersedia'}"
    )


def _format_indicators(indicators: list[dict]) -> str:
    if not indicators:
        return "Tidak ada data indikator yang tersedia untuk topik ini. Nyatakan bahwa data pendukung belum tersedia."
    lines = []
    for item in indicators:
        lines.append(
            f"- {item['name']} | {item['country']} | nilai {item['value']} {item['unit']} "
            f"| periode {item['obs_date']} | sumber {item['provider']} ({item['source_url']})"
        )
    return "\n".join(lines)


def analysis_messages(article: dict, indicators: list[dict]) -> list[dict]:
    sections = "\n".join(f"{num}. {title}" for num, title in ANALYSIS_SECTIONS)
    user = f"""Buat analisis ekonomi mendalam untuk berita berikut.

DATA BERITA
{_format_article(article)}

INDIKATOR PENDUKUNG (hanya angka di bawah ini yang boleh dikutip)
{_format_indicators(indicators)}

INSTRUKSI
1. Tulis dalam bahasa Indonesia profesional. Istilah Inggris penting boleh ditulis dalam tanda kurung.
2. Gunakan tepat struktur berikut, setiap bagian diawali heading markdown "## <nomor>. <judul>":
{sections}
3. Bagian 15 hanya boleh memuat sumber yang tercantum di atas (nama sumber, judul, URL).
   Jangan menulis URL baru di bagian mana pun; jangan mengarang DOI, jurnal, penulis, atau tanggal terbit.
4. Gunakan label [FAKTA], [KONTEKS], [INTERPRETASI], [HIPOTESIS], [PROYEKSI] pada pernyataan yang sesuai.
5. Jika bukti tidak memadai, tulis eksplisit "Bukti tidak memadai" alih-alih mengarang.
6. Bagian 6 harus menjelaskan mekanisme transmisi ekonomi (misal biaya pinjaman, konsumsi, investasi,
   ekspektasi inflasi, yield obligasi, arus modal, nilai tukar) secara sebab-akibat.
7. Jangan menyalin teks berita; jelaskan dan analisis dengan kata sendiri.
{LABEL_RULES}

Keluarkan hanya markdown, tanpa pembuka atau penutup di luar struktur."""
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def summary_messages(article: dict) -> list[dict]:
    user = f"""Ringkas berita ekonomi berikut dalam bahasa Indonesia yang padat.

Format WAJIB, dua bagian terpisah:
"RINGKASAN FAKTUAL:" 2-3 kalimat yang hanya memuat informasi dari judul/deskripsi di atas,
tanpa menambah angka, sebab-akibat, atau konteks baru. Jika deskripsi minim, tulis apa adanya.
"INTERPRETASI AI:" 1-2 kalimat penilaian Anda, diawali label [INTERPRETASI], jelaskan mengapa
berita ini penting secara ekonomi tanpa mengarang data.

Jangan menulis URL baru. Jangan menyatakan proyeksi sebagai fakta.

{_format_article(article)}"""
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def paper_messages(articles: list[dict], indicators: list[dict], focus: str = "") -> list[dict]:
    sections = "\n".join(f"{num}. {title}" for num, title in PAPER_SECTIONS)
    news_block = "\n\n".join(
        f"[Berita {idx}] {_format_article(item)}" for idx, item in enumerate(articles, start=1)
    )
    focus_line = f"\nFOKUS RISET DIMINTA PENGGUNA: {focus}" if focus else ""
    user = f"""Susun makalah riset ekonomi (bukan artikel opini) berdasarkan berita berikut.

BERITA TERPILIH
{news_block}

INDIKATOR PENDUKUNG
{_format_indicators(indicators)}
{focus_line}

INSTRUKSI
1. Bahasa Indonesia akademik-profesional, 1.200-2.000 kata.
2. Gunakan tepat struktur berikut, setiap bagian diawali heading markdown "## <nomor>. <judul>":
{sections}
3. Bagian 1 berisi satu baris judul makalah. Bagian 3 berisi 4-6 kata kunci dipisahkan koma.
4. Bagian 6 memuat 2-3 pertanyaan penelitian yang eksplisit.
5. Bagian 7 menjelaskan metode: sumber yang dipakai, satuan, periode acuan, dan batas verifikasi.
6. Bagian 8 CUKUP diisi satu baris: "Tabel verifikasi dilampirkan otomatis oleh mesin verifikasi IERP."
   JANGAN membuat tabel angka sendiri; tabel itu dihasilkan sistem dari rekaman sumber.
7. Bagian 11 harus menjelaskan mekanisme transmisi (CPI-PPI, upah-produktivitas-ULC, ekspektasi inflasi,
   suku bunga kebijakan, yield obligasi, harga impor) sebagai saluran yang mungkin, bukan kepastian.
8. Bagian 12 memuat interpretasi alternatif yang masuk akal dan ketidakpastian pengukuran.
9. Bagian 17 memakai gaya APA 7 untuk sumber yang diberikan. Jangan mengarang jurnal, penulis,
   DOI, atau URL. Jika hanya ada berita dan data resmi, sitasi keduanya.
10. Tandai interpretasi AI dengan [INTERPRETASI], hipotesis dengan [HIPOTESIS], dan batasan bukti
    dengan [KETERBATASAN].
11. Jangan menyatakan makalah ini telah ditelaah sejawat (peer-reviewed) atau siap terbit.
{LABEL_RULES}

{METHOD_RULES}

Keluarkan hanya markdown."""
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]
