# IERP — Independent Economic Research Platform

Platform riset ekonomi independen yang berjalan **lokal di komputer Anda**: mengumpulkan berita ekonomi
global dari RSS resmi, mengategorikan dan memberi skor relevansi, menyimpan indikator ekonomi resmi,
lalu membantu menyusun ringkasan, analisis mendalam, dan makalah riset berbahasa Indonesia.

Dibuat untuk anggaran **nol rupiah**: Python open-source, SQLite, Streamlit, RSS, dan API AI gratis yang
opsional. Tidak ada Docker, tidak ada model lokal, tidak ada GPU, tidak ada langganan.

> **Yang perlu dipahami sejak awal.** Kuota gratis setiap penyedia AI terbatas dan dapat berubah kapan saja.
> Aplikasi ini tidak menjanjikan API "tanpa batas". Jika semua kuota habis, aplikasi tetap berjalan:
> pengumpulan berita, klasifikasi, database, data indikator, dashboard, ekspor CSV/JSON, ringkasan harian,
> serta analisis dan makalah **mode template non-AI** tetap berfungsi.

---

## 1. Fitur

- **Kolektor RSS** dari 26 feed aktif (Federal Reserve, BLS, BEA, ECB, WTO, IMF/World Bank/OECD/BI/BPS
  melalui Google News, FRED Blog, CNBC, WSJ, FT, Nikkei, Antara, CNBC Indonesia, Katadata, Detik, dll).
- **Deduplikasi** berbasis URL yang dinormalisasi + judul/sumber, penyimpanan metadata dan cuplikan RSS
  (bukan salinan artikel penuh).
- **Klasifikasi 14 kategori** dengan skor relevansi heuristik 0–100 dan **alasan skor yang ditampilkan**.
- **Koreksi manual** kategori dan penandaan berita penting.
- **Data ekonomi resmi**: World Bank Open Data (tanpa kunci), FRED (kunci gratis opsional),
  impor CSV untuk BPS/BI/Eurostat/BIS dan sumber resmi lain.
- **Manajer AI multi-penyedia**: Gemini, Groq, Cerebras, OpenRouter; banyak model per penyedia;
  prioritas, fallback otomatis, cooldown rate-limit, log setiap permintaan.
- **Analisis berita 15 bagian** dan **makalah riset 17 bagian** dalam bahasa Indonesia profesional,
  dengan label `[FAKTA]`, `[KONTEKS]`, `[INTERPRETASI]`, `[HIPOTESIS]`, `[PROYEKSI]`.
- **Mesin verifikasi fakta**: tabel verifikasi 9 kolom dihasilkan dari rekaman sumber primer
  (bukan dari model AI), dengan status `VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED`,
  `CONTRADICTED`, `SOURCE_UNAVAILABLE`, waktu verifikasi, dan tinjauan manusia.
- **Mode non-AI**: template terstruktur yang hanya memuat metadata dan data resmi yang tersimpan.
- **Publication Studio**: lima agen (Research Editor, Art Director, Data Visualization, Publication Layout,
  Quality Reviewer) mengubah makalah menjadi dokumen siap terbit dengan tiga tema (Academic, Institutional,
  Editorial), model dokumen terstruktur, grafik dari nilai basis data, serta ekspor PDF/DOCX/HTML/Markdown.
- **Deep Research Intelligence Engine**: 14 tahap riset dengan artefak per tahap yang dapat diperiksa
  (pertanyaan, hipotesis, dataset, perhitungan, kritik, sintesis), jejak bukti, laporan kualitas, dan
  kemampuan melanjutkan riset yang terhenti.
- **Ekspor** CSV, JSON, Markdown, dan DOCX. Semua keluaran disimpan di `research/` dan `data/exports/`.
- **Dashboard 9 halaman** Streamlit berbahasa Indonesia, ringan untuk laptop tanpa GPU.

---

## 2. Prasyarat (Windows 11)

- Windows 11 (juga berjalan di Linux/macOS).
- Python **3.11 atau lebih baru**, disarankan **3.12** di Windows. Unduh dari
  <https://www.python.org/downloads/windows/> dan **centang "Add python.exe to PATH"** saat instalasi.
  Seluruh dependensi tersedia sebagai wheel `win_amd64` untuk CPython 3.12 (tanpa kompilator C++).
- Koneksi internet.
- Tanpa GPU. Uji pada kelas AMD Ryzen 5 5500U / RAM 8 GB ke atas; aplikasi hanya memakai satu proses
  Python dan SQLite.

---

## 3. Instalasi di Windows 11

Buka **PowerShell** di folder proyek, lalu:

```powershell
# 1. Buat virtual environment
py -3.12 -m venv .venv

# 2. Aktifkan (PowerShell)
.\.venv\Scripts\Activate.ps1
# Jika muncul error "running scripts is disabled", jalankan sekali:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
# Untuk Command Prompt (cmd.exe) gunakan: .venv\Scripts\activate.bat

# 3. Pasang dependensi
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Siapkan berkas environment (semua kunci opsional)
Copy-Item .env.example .env
#   cmd.exe: copy .env.example .env

# 5. Jalankan
streamlit run app.py
# atau: python -m streamlit run app.py
```

Browser terbuka otomatis di <http://localhost:8501>. Hentikan server dengan `Ctrl+C`.

**Langkah pertama di dashboard:** buka *Ringkasan* → **Kumpulkan berita sekarang**, lalu *Data Ekonomi* →
**Sinkronkan World Bank**. Semuanya bisa juga lewat CLI:

```powershell
python -m ierp.cli init
python -m ierp.cli collect
python -m ierp.cli econ --countries WLD IDN USA
python -m ierp.cli status
```

---

## 4. Struktur proyek

```
ierp/
├── app.py                     # dashboard Streamlit (9 halaman)
├── ierp/
│   ├── config.py              # path, environment, pemuatan feed & penyedia
│   ├── db.py                  # skema SQLite, migrasi aman, pengaturan
│   ├── collect.py             # kolektor RSS, normalisasi URL, deduplikasi
│   ├── classify.py            # kategori + skor relevansi transparan
│   ├── econ.py                # World Bank, FRED, impor CSV resmi
│   ├── analysis.py            # alur analisis berita & makalah
│   ├── verification.py        # mesin verifikasi klaim, tabel, tinjauan manusia
│   ├── reports.py             # template non-AI, validasi, ekspor MD/DOCX/JSON
│   ├── cli.py                 # perintah tanpa Streamlit
│   ├── ai/
│   │   ├── providers.py       # manajer multi-penyedia + fallback + log
│   │   └── prompts.py         # prompt analisis 15 bagian & makalah 17 bagian
│   ├── publication/           # Publication Studio
│   │   ├── model.py           # skema dokumen terstruktur + parser Markdown
│   │   ├── themes.py          # 3 sistem desain (Academic/Institutional/Editorial) + CSS
│   │   ├── charts.py          # grafik dari nilai basis data (SVG/ReportLab/Plotly)
│   │   ├── render.py          # HTML, PDF, DOCX, Markdown + rencana halaman
│   │   ├── agents.py          # 5 agen desain/editorial + fallback non-AI
│   │   ├── quality.py         # 11 pemeriksaan sebelum publikasi
│   │   ├── store.py           # tabel publications + versi
│   │   └── service.py         # orkestrasi pembuatan & regenerasi dokumen
│   └── deep_research/         # Deep Research Intelligence Engine
│       ├── engine.py          # 14 tahap, resume, makalah, laporan kualitas
│       ├── agents.py          # 7 agen riset + jejak bukti
│       ├── quant.py           # statistik & regresi deterministik
│       └── brief.py           # Mode A: economic intelligence brief
├── config/
│   ├── feeds.json             # daftar sumber berita
│   ├── ai_providers.json      # daftar penyedia AI & model (tanpa kunci API)
│   └── verification_sources.json # rekaman sumber primer + kutipan bukti
├── tools/
│   ├── check_feeds.py         # cek kesehatan seluruh feed RSS
│   ├── verify_sources.py      # periksa ulang klaim ke BLS/World Bank (tanpa AI)
│   └── app_smoke_test.py      # render semua halaman + interaksi filter
├── tests/
│   ├── test_core.py           # 36 uji inti
│   ├── test_verification.py   # 28 uji mesin verifikasi
│   ├── test_publication.py    # 26 uji Publication Studio
│   └── test_deep_research.py  # 20 uji Deep Research Engine
├── docs/                      # contoh keluaran nyata (boleh dipublikasikan)
├── data/                      # database, raw, processed, exports (di-ignore Git)
├── research/                  # daily_briefs, news_analysis, research_papers (di-ignore Git)
├── requirements.txt
├── .env.example
├── LICENSE                    # MIT
└── .gitignore
```

Database dibuat otomatis di `data/database/ierp.db` saat aplikasi pertama dijalankan.

---

## 5. Cara pakai

| Halaman | Kegunaan |
|---|---|
| **Ringkasan** | jumlah berita, berita hari ini, berita paling penting, distribusi kategori, status penyedia AI, aktivitas riset terbaru, tombol kumpulkan berita & ringkasan harian |
| **Pemantau Berita** | pencarian, filter kategori/sumber/wilayah/skor/tanggal, buka URL asli, koreksi kategori, tandai penting, ringkas/analisis, catatan |
| **Data Ekonomi** | sinkronisasi World Bank & FRED, grafik dan tabel historis dengan satuan dan atribusi sumber, peringatan data usang, impor CSV resmi |
| **Ruang Riset** | buka analisis tersimpan, edit, indikator pendukung, catatan riset, unduh MD/DOCX |
| **Makalah Riset** | pilih beberapa berita + fokus riset, hasilkan makalah, edit, ekspor MD/DOCX |
| **Pengaturan AI** | aktif/nonaktif penyedia, prioritas, daftar model, preferensi model per profil, uji cepat, reset rate-limit, riwayat permintaan |
| **Arsip** | cari analisis/makalah/catatan lama, unduh Markdown/JSON, ekspor seluruh berita CSV/JSON |

### Perintah CLI

```powershell
python -m ierp.cli collect                       # kumpulkan RSS
python -m ierp.cli recategorize                  # hitung ulang kategori & skor
python -m ierp.cli econ --countries WLD IDN USA  # World Bank
python -m ierp.cli econ --fred                   # FRED (butuh FRED_API_KEY)
python -m ierp.cli analyze 12                    # analisis berita id 12
python -m ierp.cli paper 12 15 18 --focus "Transmisi suku bunga ke rupiah"
python -m ierp.cli brief                         # ringkasan harian
python -m ierp.cli export                        # CSV/JSON ke data/exports/
python -m ierp.cli backup                        # cadangan database .db
python -m ierp.cli status                        # ringkasan status
python -m ierp.cli models                        # bandingkan model ID dengan daftar penyedia
```

---

## 6. Konfigurasi

### 6.1 Kunci API (`.env`)

Salin `.env.example` menjadi `.env`. **Jangan commit `.env`.** Kunci hanya dibaca dari environment
dan tidak pernah disimpan di SQLite, log, atau dashboard.

| Variabel | Layanan | Wajib? |
|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio | tidak |
| `GROQ_API_KEY` | Groq Cloud | tidak |
| `CEREBRAS_API_KEY` | Cerebras Inference | tidak |
| `OPENROUTER_API_KEY` | OpenRouter | tidak |
| `FRED_API_KEY` | FRED (St. Louis Fed) | tidak |

Tanpa satu pun kunci, aplikasi berjalan dalam mode non-AI (fitur inti tetap lengkap).

Saat aplikasi dijalankan di Streamlit Community Cloud, kunci diisi lewat menu **Secrets**
(format TOML) dan dibaca otomatis oleh `ierp/config.py`; lihat
[`docs/DEPLOY-CLOUD.md`](docs/DEPLOY-CLOUD.md).

### 6.2 Sumber berita (`config/feeds.json`)

Setiap entri: `name`, `url`, `category`, `region`, `source_type`, `enabled`.
Ubah `enabled` ke `false` untuk mematikan sumber. Periksa kesehatan semua feed:

```powershell
python tools/check_feeds.py          # hanya feed aktif
python tools/check_feeds.py --all    # termasuk yang dinonaktifkan
```

Beberapa situs resmi (IMF, World Bank, OECD, Bank Indonesia, BPS) memblokir permintaan otomatis sehingga
dipantau lewat **Google News RSS** dengan kueri `site:`. Tautan artikel berupa pengalihan Google News
yang tetap membuka laman penerbit asli. Ganti dengan feed resmi jika penyedia tersebut menyediakannya.

### 6.3 Penyedia AI (`config/ai_providers.json`)

Setiap penyedia berisi `name`, `base_url`, `api_key_env`, `models`, `free_tier`, `enabled`, `priority`.
Keempat penyedia memakai endpoint chat completions yang kompatibel OpenAI, sehingga satu klien HTTP cukup.

Daftar model bawaan **diverifikasi pada 27 November 2026**. Ini penting karena penyedia menghapus model:
Gemini 2.0 dimatikan 1 Juni 2026 (2.5 dibatasi/dialihkan), Groq menghentikan `llama-3.1-8b-instant` dan
`llama-3.3-70b-versatile` pada 16 Agustus 2026, dan Cerebras kini melayani `gpt-oss-120b` / `qwen-3.8-27b`.
Instalasi lama dimigrasikan otomatis dari daftar model usang (kolom `legacy_models`) **tanpa** menimpa
daftar yang sudah Anda sesuaikan sendiri.

Catatan biaya/kartu: Gemini (AI Studio), Groq, dan OpenRouter punya tingkat gratis yang dapat dipakai
tanpa kartu kredit. Cerebras saat ini meminta verifikasi metode pembayaran untuk trial gratisnya —
penyedia ini **opsional**; biarkan `CEREBRAS_API_KEY` kosong bila Anda tidak ingin memakainya.

Periksa ID model terhadap daftar langsung penyedia:

```powershell
python -m ierp.cli models
```

Perintah ini memakai endpoint `/models` publik (OpenRouter tidak perlu kunci). Groq/Cerebras memerlukan
kunci API, dan endpoint kompatibel Gemini tidak menyediakan `/models` sehingga hanya bisa dicocokkan
dengan dokumentasi resminya.

**Model ID tidak permanen.** Penyedia rutin menambah/menghapus model. Perbarui dari dashboard
(*Pengaturan AI* → ubah daftar model → **Simpan penyedia**) atau langsung di `config/ai_providers.json`,
lalu cocokkan dengan dokumentasi resmi penyedia:

- Google Gemini: <https://ai.google.dev/gemini-api/docs/models> · kunci: <https://aistudio.google.com/apikey>
- Groq: <https://console.groq.com/docs/models> · kunci: <https://console.groq.com/keys>
- Cerebras: <https://inference-docs.cerebras.ai/models/overview> · kunci: <https://cloud.cerebras.ai/>
- OpenRouter: <https://openrouter.ai/models?max_price=0> · kunci: <https://openrouter.ai/keys>

Model dengan akhiran `:free` di OpenRouter sangat sering berubah; jika muncul `INVALID_MODEL`
ganti dengan ID yang berlaku saat itu.

### 6.4 Profil model

Lima profil: `FAST_SUMMARY`, `DEEP_RESEARCH`, `STRUCTURED_EXTRACTION`, `LONG_REPORT`, `GENERAL_ANALYSIS`.
Setiap profil punya `temperature` dan `max_tokens` sendiri (lihat `ierp/ai/providers.py`), serta pilihan
**otomatis** (mengikuti prioritas penyedia) atau **manual** (penyedia/model tertentu lebih dulu).
Mode manual tetap beralih ke model lain bila model pilihan gagal.

---

### 6.5 Verifikasi fakta & tinjauan manusia

Setiap makalah membawa tabel verifikasi yang **dihasilkan mesin** dari rekaman sumber, bukan dari model AI.
Rekaman sumber disimpan di `config/verification_sources.json`: metadata rilis (penerbit, nomor rilis,
tanggal publikasi, periode acuan) dan kutipan bukti (*evidence snippet*) untuk tiap klaim.

Status yang didukung:

| Status | Arti |
|---|---|
| `VERIFIED` | Kutipan bukti ditemukan pada sumber dan nilai yang dilaporkan cocok dengan nilai pada kutipan. |
| `PARTIALLY_VERIFIED` | Sumber dapat diakses, tetapi nilai pembanding belum ada. |
| `UNVERIFIED` | Belum ada bukti yang cocok (termasuk halaman yang berubah). |
| `CONTRADICTED` | Sumber menyebut angka berbeda dari yang dilaporkan. |
| `SOURCE_UNAVAILABLE` | Sumber tidak dapat diakses (jaringan/HTTP error). |

Keluaran model bahasa tidak pernah otomatis berstatus `VERIFIED`; teks AI hanya menjadi klaim yang harus
melewati pemeriksaan. Halaman **Makalah Riset** menampilkan ringkasan verifikasi, tabel sumber, peringatan
kualitas riset, formulir tinjauan per klaim (setujui/tandai keliru/catatan), catatan peninjau, serta ekspor
Markdown, DOCX, dan JSON verifikasi. Tombol **Verifikasi ulang daring** memeriksa ulang setiap URL sumber;
bila gagal, status menjadi `SOURCE_UNAVAILABLE` — bukan terverifikasi.

Pemeriksaan lewat terminal (tanpa AI, tanpa kunci API):

```powershell
python tools/verify_sources.py --list-topics
python tools/verify_sources.py --topic us_bls_2026_10
python tools/verify_sources.py --paper 4 --apply
```

Menambah paket verifikasi baru: tambahkan topik, sumber, dan klaim pada `config/verification_sources.json`,
lalu pilih paket itu saat membuat makalah. Jangan menandai klaim `VERIFIED` tanpa kutipan bukti dan nilai
pembanding dari sumber primer.

---

## 7. Cara kerja fallback AI

1. Susun daftar kandidat: model pilihan manual (jika ada), lalu seluruh penyedia aktif menurut prioritas.
2. Lewati penyedia tanpa kunci API atau yang masih dalam masa cooldown.
3. Kirim permintaan; periksa status HTTP dan isi respons.
4. Jika sukses, simpan `last_success` dan kembalikan hasil.
5. Jika gagal, klasifikasikan dan lanjut ke kandidat berikutnya:

| Kondisi | Status | Perlakuan |
|---|---|---|
| HTTP 429 | `RATE_LIMITED` | cooldown 15 menit, **seluruh model penyedia itu dilewati** |
| HTTP 401/403 | `AUTH_ERROR` | cooldown 6 jam, penyedia dilewati |
| HTTP 400/404/422 | `INVALID_MODEL` | cooldown 1 jam untuk model itu |
| HTTP 500/502/503/504 | `SERVER_ERROR` | satu percobaan ulang (jeda 2 detik), lalu cooldown 5 menit |
| Timeout | `TIMEOUT` | cooldown 3 menit |
| Koneksi gagal | `CONNECTION_ERROR` | cooldown 5 menit |
| Respons tanpa `choices`/kosong | `BAD_RESPONSE` | cooldown 10 menit |
| Semua kandidat gagal | `ALL_FAILED` | **mode non-AI** (template) |

Setiap percobaan dicatat di tabel `ai_request_logs` (penyedia, model, profil, status, HTTP, error,
latensi) dan dapat dilihat di halaman *Pengaturan AI*. Aplikasi tidak merotasi akun, tidak mengakali
batas kuota, dan tidak melanggar ketentuan penyedia.

Dua pengaman tambahan: bila semua penyedia ber-kunci sedang cooldown, status yang dilaporkan adalah
`ALL_COOLDOWN` (bukan "tidak ada kunci"), dan satu permintaan dibatasi total **120 detik**
(`IERP_AI_TIME_BUDGET`) agar dashboard tidak menggantung saat banyak model lambat. Sisa kandidat
dilewati dan dicatat sebagai `TIME_BUDGET`, lalu mode non-AI dipakai.

---

## 8. Sumber data ekonomi

| Sumber | Akses | Catatan |
|---|---|---|
| **World Bank Open Data** | API publik, tanpa kunci | 11 indikator: PDB, PDB per kapita, inflasi CPI, pengangguran, utang pemerintah, konsumsi pemerintah, neraca perdagangan, transaksi berjalan, investasi, suku bunga pinjaman, kurs |
| **FRED** | API dengan kunci gratis | Fed Funds, CPI, UNRATE, PAYEMS, GDPC1, DGS10, INDPRO |
| **Impor CSV** | manual | untuk BPS, Bank Indonesia, Eurostat, BIS, OECD, atau data lain yang Anda unduh resmi |

Format CSV impor:

```csv
date,value
2025-01-31,1.57
2025-02-28,1.20
```

Aturan integritas data:

- Nilai **tidak pernah** dibuat, diinterpolasi, atau diisi dari ingatan model AI.
- Nilai kosong dari sumber tidak disimpan; kekosongan ditampilkan sebagai data tidak tersedia.
- Setiap observasi menyimpan nilai, satuan, tanggal observasi, tanggal pengambilan, sumber, dan URL.
- Frekuensi dan satuan berbeda tidak digabung otomatis.
- Data berumur lebih dari 500 hari memicu peringatan "data mungkin sudah usang".

Data tahunan World Bank disimpan dengan tanggal observasi **31 Desember** tahun yang bersangkutan
(konvensi tanggal dari API sumber), bukan tanggal publikasi rilis. Untuk data bulanan/harian gunakan
FRED atau impor CSV agar frekuensi tidak tercampur.

Indikator yang lebih lengkap untuk Indonesia (BI Rate, cadangan devisa, inflasi bulanan BPS) sebaiknya
diimpor dari CSV resmi karena API BPS/BI memerlukan kunci dan struktur yang berubah-ubah.

---

## 9. Kualitas riset dan keterbatasan

- Skor relevansi adalah **heuristik** (kata kunci, kredibilitas sumber, kebaruan, istilah berdampak,
  relevansi regional) dan bukan ukuran objektif kepentingan ekonomi. Alasannya selalu ditampilkan.
- `category` dan `manual_category` dipisahkan; koreksi manusia tidak tertimpa saat skor dihitung ulang.
- Analisis AI memakai label `[FAKTA]`, `[KONTEKS]`, `[INTERPRETASI]`, `[HIPOTESIS]`, `[PROYEKSI]`;
  validator menandai bagian wajib yang hilang.
- Prompt melarang mengarang angka, jurnal, tanggal, dan URL; referensi hanya dari sumber yang diberikan.
- Setiap keluaran menyimpan penyedia/model dan status verifikasi, default **"perlu tinjauan manusia"**.
- Aplikasi menampilkan peringatan saat: tanggal terbit tidak ada, indikator pendukung tidak tersedia,
  data usang, hanya satu berita dipilih, atau AI gagal.
- Makalah yang dihasilkan **bukan** paper yang telah ditelaah sejawat dan tidak boleh diklaim demikian.
- Aplikasi tidak menembus paywall dan tidak menyalin teks penuh artikel; deskripsi RSS dibatasi 900 karakter.

### Batasan yang diketahui

- **Peringkat berita bersifat heuristik.** Berita domestik yang banyak memuat kata kunci ekonomi bisa
  berada di atas rilis global yang tenang. Gunakan koreksi manual dan alasan skor, bukan angka skor saja.
- **Jalur AI dengan kunci asli belum diuji end-to-end** di lingkungan pengembangan ini karena tidak ada
  kunci API. Semua perilaku fallback, cooldown, dan mode non-AI diuji dengan respons tiruan.
- **Windows belum diuji pada mesin Windows fisik.** Kompatibilitas diverifikasi dengan mengunduh seluruh
  wheel `win_amd64` untuk CPython 3.12 (semua dependensi tersedia, tanpa kompilasi), kode hanya memakai
  pustaka lintas platform, dan CLI memaksa UTF-8 agar konsol lama tidak gagal mencetak teks.
- **Dashboard diuji otomatis, bukan diklik manual.** Semua halaman dirender tanpa error lewat
  `streamlit.testing`, tetapi alur klik pengguna belum diuji per widget.
- **Sumber resmi via Google News** memakai tautan pengalihan; URL penerbit asli terbuka setelah
  pengalihan dan tidak disimpan terpisah.
- **Data tahunan World Bank** memakai tanggal 31 Desember tahun data, bukan tanggal publikasi rilis.
- **DOCX** hanya mempertahankan heading, daftar, dan paragraf; tabel tidak dirender sebagai tabel Word.
- **Cerebras** meminta metode pembayaran untuk trial gratis; tiga penyedia lain bisa dipakai tanpa kartu.

---

## 10. Ekspor

- Markdown otomatis: `research/news_analysis/`, `research/research_papers/`, `research/daily_briefs/`.
- CSV/JSON: tombol di halaman *Arsip* dan *Ruang Riset*, atau `python -m ierp.cli export`
  → `data/exports/`.
- DOCX: tombol **Unduh DOCX** (memakai `python-docx`). Konversi mempertahankan heading, daftar, dan
  paragraf; pemformatan tabel kompleks tidak dikonversi.

---

## 11. Pengujian

```powershell
python -m pytest -q            # 110 uji (36 inti + 28 verifikasi + 26 publikasi + 20 riset mendalam)
python tools/app_smoke_test.py # 9 halaman + interaksi filter/indikator/dokumen/proyek
python tools/check_feeds.py    # kesehatan feed
```

Cakupan uji: normalisasi URL & deduplikasi, penyimpanan nama sumber, klasifikasi, skor relevansi,
heading yang toleran format, deteksi URL asing (indikasi sitasi karangan), template 15/13 bagian,
ringkasan harian, fallback 429/401/503, cooldown, batas waktu, ringkasan berlabel, analisis ulang tanpa
menimpa berkas, jejak bukti tersimpan, pengaturan, migrasi model usang tanpa menimpa kustomisasi,
integritas database, cadangan, impor CSV (valid & rusak), dan ekspor DOCX.

Status pengujian versi ini: **110 uji lulus**, seluruh halaman dashboard berhasil dirender beserta
interaksi pencarian berita, pemilihan indikator, dan pembukaan arsip, pengumpulan
nyata dari 26 feed berhasil, sinkronisasi World Bank menyimpan ratusan observasi, dan seluruh wheel
Windows CPython 3.12 tersedia. Jalur AI dengan kunci asli **belum** diuji — uji sendiri lewat
*Pengaturan AI* → **Uji cepat semua penyedia**.

---

## 12. Unggah ke GitHub

```powershell
git init
git add .
git commit -m "IERP: platform riset ekonomi independen"
git branch -M main
git remote add origin https://github.com/<username>/<repo>.git
git push -u origin main
```

`.gitignore` memblokir **seluruh** folder `data/`, `research/`, dan `reports/` (bukan hanya subfoldernya),
semua `.env*` kecuali `.env.example`, semua `*.db`, dan `*.docx`. Berkas `docs/*.md` dan `config/*.json`
tetap dilacak. Untuk mempublikasikan hasil riset tertentu, salin berkas pilihan ke `docs/` lebih dulu.
Periksa sekali lagi:

```powershell
git status --short
```

Jika `.env` atau `*.db` muncul, hentikan dan perbaiki sebelum push. GitHub Actions tidak diperlukan.

Untuk menjadikan hasil riset sebagai portofolio publik, ekspor manual berkas Markdown pilihan ke
folder terpisah (mis. `docs/`) setelah Anda meninjaunya; jangan meng-commit seluruh `research/`.

---

## 13. Menjalankan online 24 jam (tanpa laptop menyala)

Panduan lengkap, termasuk batasan paket gratis: [`docs/DEPLOY-CLOUD.md`](docs/DEPLOY-CLOUD.md).
Ringkasannya:

1. Unggah paket bersih (`ierp-github.zip`, tanpa `data/`, `.env`, `*.db`) ke repositori GitHub **public**.
2. Buka <https://share.streamlit.io> → **Create app** → pilih repo, branch `main`, main file `app.py`,
   Python **3.12**.
3. Isi kunci API di **Advanced settings → Secrets** (format TOML), bukan di `.env`.
4. **Deploy**, lalu jalankan **Kumpulkan berita sekarang** pada penggunaan pertama.

Catatan penting: filesystem Streamlit Community Cloud bersifat **sementara**, sehingga database SQLite
di cloud bisa kembali kosong setelah aplikasi tidur dan dibangunkan lagi. Simpan riset penting di
komputer lokal; cloud dipakai untuk akses jarak jauh dan demo. Tidak ada login: siapa pun yang punya
alamat aplikasi bisa membukanya.

---

## 14. Troubleshooting

| Masalah | Solusi |
|---|---|
| `streamlit: command not found` | aktifkan venv lalu `python -m streamlit run app.py` |
| `ModuleNotFoundError` | venv belum aktif atau `pip install -r requirements.txt` belum selesai |
| PowerShell menolak aktivasi venv | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Port 8501 dipakai | `streamlit run app.py --server.port 8502` |
| Dashboard kosong | jalankan **Kumpulkan berita sekarang**; cek `python tools/check_feeds.py` |
| Banyak feed gagal | situs sumber memblokir/mengubah URL; perbarui `config/feeds.json` atau matikan feed tersebut |
| Semua AI gagal (429) | kuota gratis habis; tunggu cooldown atau isi kunci penyedia lain. Mode non-AI aktif otomatis |
| `INVALID_MODEL` | model dihapus penyedia; perbarui daftar model di *Pengaturan AI* |
| Data World Bank kosong untuk indikator tertentu | indikator tidak tersedia untuk negara itu; bukan nilai nol |
| Ingin mengulang database | hapus `data/database/ierp.db*` lalu jalankan ulang aplikasi |
| DOCX gagal | pastikan `python-docx` terpasang (`pip install -r requirements.txt`) |
| Waktu tidak sesuai | tanggal disimpan dalam UTC; tampilan mengikuti nilai dari sumber |

---

## 15. Privasi, etika, dan batasan biaya

- Data riset dan database tersimpan lokal; tidak ada telemetri.
- Permintaan ke penyedia AI mengirim judul/deskripsi RSS dan data indikator yang dipilih; jangan
  menganalisis materi yang tidak boleh keluar dari komputer Anda.
- RSS digunakan sesuai tujuan sindikasi: hanya judul, tautan, tanggal, dan cuplikan pendek.
- Tidak ada klaim bahwa layanan gratis bersifat permanen. Periksa ketentuan dan kuota masing-masing
  penyedia sebelum mengandalkannya untuk publikasi.
- Semua keluaran AI wajib ditinjau manusia sebelum dipublikasikan sebagai riset.

Lisensi kode: bebas dipakai dan dimodifikasi untuk keperluan pribadi maupun publikasi riset.

---

## 16. Publication Studio

Publication Studio mengubah makalah yang **sudah selesai** menjadi dokumen siap terbit. Ia tidak
menghasilkan riset baru dan tidak pernah menimpa makalah asli: setiap publikasi adalah baris baru di
tabel `publications` dengan nomor versi.

### 16.1 Lima agen

| Agen | Tugas | Tanpa AI (fallback) |
|---|---|---|
| **Research Editor** | Menajamkan abstrak & memeriksa konsistensi judul–abstrak–kesimpulan | Pemeriksaan heuristik: panjang abstrak, tumpang tindih kata judul, kata kunci, label bukti |
| **Art Director** | Memilih tipografi, warna, spasi, hierarki, dan komposisi sampul | Preset tema lengkap (tidak kehilangan kualitas dasar) |
| **Data Visualization** | Memilih grafik dari nilai basis data, dengan satuan/periode/sumber | Selalu deterministik: grafik dibangun dari `paper_claims`/`indicator_observations` |
| **Publication Layout** | Menentukan sampul, daftar isi, penempatan grafik, header/footer | Komposisi deterministik dari struktur dokumen |
| **Quality Reviewer** | Memeriksa integritas angka, sitasi, satuan, keterangan, luapan, duplikasi | Selalu deterministik (11 pemeriksaan) |

Keluaran agen divalidasi. Bila usulan AI mengubah angka, usulan ditolak dan versi asli dipertahankan —
penolakan itu tercatat pada laporan agen.

### 16.2 Tiga tema

| Tema | Ciri | Cocok untuk |
|---|---|---|
| **Academic** | Serif, margin lebar, penomoran tabel/grafik, sampul klasik | kertas riset formal |
| **Institutional** | Sans, palet navy, kotak ringkasan eksekutif, daftar isi, sampul berpita | laporan kebijakan ekonomi |
| **Editorial** | Judul besar, ruang lega, aksen merah, sampul majalah, drop cap | publikasi riset modern |

### 16.3 Alur pakai

1. Buka **Publication Studio**.
2. Pilih makalah, tema, dan metadata (judul, subjudul, penulis, tanggal).
3. **Buat publikasi** → kelima agen berjalan dan empat format dirender.
4. Periksa **Laporan kualitas** (LULUS / PERHATIAN / GAGAL). Temuan GAGAL memblokir persetujuan.
5. **Regenerasi desain** membuat versi baru tanpa menghasilkan ulang riset.
6. **Setujui** atau **Tolak** dengan nama peninjau dan catatan; keputusan masuk ke catatan riset.

### 16.4 Format keluaran

Berkas disimpan di `data/exports/publications/pub-<id>-v<versi>/`:

- `*.pdf` — mesin PDF memakai **WeasyPrint** bila pustaka sistemnya tersedia (tipografi paling rapi),
  jika tidak otomatis memakai **ReportLab** yang murni Python sehingga tetap jalan di Windows.
- `*.docx` — dapat diedit di Word; grafik disertakan sebagai tabel data (gambar hanya bila `kaleido` terpasang).
- `*.html` — pratinjau mandiri, grafik SVG, siap dicetak dari browser.
- `*.md` — sumber teks terstruktur untuk pengarsipan dan diff.

### 16.5 Jaminan integritas

Tema dan tata letak tidak pernah mengubah nilai numerik, definisi indikator, periode acuan, tanggal
publikasi, URL sumber, kesimpulan, atau sitasi. Pemeriksaan `Integritas angka` membandingkan seluruh
angka makalah sumber dengan dokumen terstruktur; bila ada yang hilang atau berubah, statusnya GAGAL.
Grafik diperiksa terhadap basis data (`Nilai grafik vs basis data`), bukan terhadap keluaran model.

---

## 17. Deep Research Intelligence Engine

Dua mode dipisahkan dengan tegas:

- **Mode A — Economic Intelligence Brief** (`Riset Mendalam` → Brief): ringkasan perkembangan, indikator
  kunci, interpretasi awal, sumber. Brief **tidak** diubah otomatis menjadi makalah.
- **Mode B — Deep Macroeconomic Research**: 14 tahap dengan artefak yang bisa diperiksa.

### 17.1 Empat belas tahap

1. Masalah penelitian · 2. Pertanyaan & hipotesis · 3. Ruang lingkup · 4. Literatur & teori ·
5. Pengumpulan data · 6. Verifikasi data · 7. Konteks historis · 8. Mekanisme ekonomi ·
9. Analisis kuantitatif · 10. Penjelasan alternatif · 11. Sintesis & evaluasi hipotesis ·
12. Keterbatasan · 13. Penyusunan makalah · 14. Kirim ke Publication Studio.

Setiap tahap disimpan di `research_stages` segera setelah selesai; tahap yang gagal dicatat dan dapat
diulang. Setelah aplikasi ditutup atau koneksi terputus, cukup tekan **Jalankan semua tahap** untuk
melanjutkan — tahap yang sudah selesai tidak diulang.

### 17.2 Tujuh agen riset

Research Question Architect, Research Literature Analyst, Economic Data Investigator, Economic Mechanism
Analyst, Quantitative Research Analyst, Counterargument & Critical Thinking Analyst, Research Synthesis
Writer. Semuanya punya jalur non-AI: hipotesis dari template, mekanisme dari kerangka transmisi, kritik
dari daftar periksa kritis, sintesis dari data yang benar-benar tersimpan.

Literatur **tidak dikarang**: tanpa pengambilan teks paper, sistem hanya menampilkan portal institusi
otoritatif dan sumber primer pada registry verifikasi, disertai pernyataan keterbatasan eksplisit.

### 17.3 Perhitungan, bukan karangan

Statistik deskriptif, laju perubahan, rata-rata bergerak, titik balik, korelasi Pearson, dan OLS dua
variabel dihitung Python (`ierp/deep_research/quant.py`) dari observasi tersimpan, lengkap dengan n,
periode, dan peringatan bahwa korelasi bukan kausalitas. Model bahasa hanya menulis penalaran.

### 17.4 Jejak bukti dan laporan kualitas

`research_evidence` mencatat setiap klaim penting: jenis (`verified_fact`, `data_finding`,
`interpretation`, `hypothesis`, `forecast`, `unverified`), sumber, periode acuan, metode, dan bagian.
Laporan kualitas berisi kekuatan, kelemahan, bukti yang hilang, kekhawatiran metodologis, dan saran —
tanpa skor yang diklaim sebagai bukti validitas ilmiah.

---

## 18. Batasan baru yang perlu diketahui

- PDF dengan **WeasyPrint** memerlukan pustaka sistem (pango/gobject). Di Windows, pakai jalur
  ReportLab bawaan atau instal GTK bila menginginkan tipografi WeasyPrint. Aplikasi tidak pernah
  mengklaim PDF berhasil bila backend tidak menghasilkan berkas.
- DOCX menyertakan grafik sebagai tabel data; gambar grafik hanya muncul bila `kaleido` dipasang
  (`pip install kaleido`, opsional).
- Literatur akademik tidak diunduh otomatis. Ketiadaan ini dinyatakan di setiap makalah, bukan ditutupi.
- Semua angka hasil Deep Research tetap perlu ditinjau manusia; sistem tidak mengklaim menemukan
  kausalitas.
