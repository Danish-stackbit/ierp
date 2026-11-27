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
- **Analisis berita 15 bagian** dan **makalah riset 13 bagian** dalam bahasa Indonesia profesional,
  dengan label `[FAKTA]`, `[KONTEKS]`, `[INTERPRETASI]`, `[HIPOTESIS]`, `[PROYEKSI]`.
- **Mode non-AI**: template terstruktur yang hanya memuat metadata dan data resmi yang tersimpan.
- **Ekspor** CSV, JSON, Markdown, dan DOCX. Semua keluaran disimpan di `research/` dan `data/exports/`.
- **Dashboard 7 halaman** Streamlit berbahasa Indonesia, ringan untuk laptop tanpa GPU.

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
├── app.py                     # dashboard Streamlit (7 halaman)
├── ierp/
│   ├── config.py              # path, environment, pemuatan feed & penyedia
│   ├── db.py                  # skema SQLite, migrasi aman, pengaturan
│   ├── collect.py             # kolektor RSS, normalisasi URL, deduplikasi
│   ├── classify.py            # kategori + skor relevansi transparan
│   ├── econ.py                # World Bank, FRED, impor CSV resmi
│   ├── analysis.py            # alur analisis berita & makalah
│   ├── reports.py             # template non-AI, validasi, ekspor MD/DOCX/JSON
│   ├── cli.py                 # perintah tanpa Streamlit
│   └── ai/
│       ├── providers.py       # manajer multi-penyedia + fallback + log
│       └── prompts.py         # prompt analisis 15 bagian & makalah 13 bagian
├── config/
│   ├── feeds.json             # daftar sumber berita
│   └── ai_providers.json      # daftar penyedia AI & model (tanpa kunci API)
├── tools/
│   ├── check_feeds.py         # cek kesehatan seluruh feed RSS
│   └── app_smoke_test.py      # render semua halaman + interaksi filter
├── tests/test_core.py         # 36 uji inti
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
python -m pytest -q            # 36 uji
python tools/app_smoke_test.py # 7 halaman + interaksi filter/indikator
python tools/check_feeds.py    # kesehatan feed
```

Cakupan uji: normalisasi URL & deduplikasi, penyimpanan nama sumber, klasifikasi, skor relevansi,
heading yang toleran format, deteksi URL asing (indikasi sitasi karangan), template 15/13 bagian,
ringkasan harian, fallback 429/401/503, cooldown, batas waktu, ringkasan berlabel, analisis ulang tanpa
menimpa berkas, jejak bukti tersimpan, pengaturan, migrasi model usang tanpa menimpa kustomisasi,
integritas database, cadangan, impor CSV (valid & rusak), dan ekspor DOCX.

Status pengujian versi ini: **36 uji lulus**, seluruh halaman dashboard berhasil dirender beserta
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

## 13. Troubleshooting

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

## 14. Privasi, etika, dan batasan biaya

- Data riset dan database tersimpan lokal; tidak ada telemetri.
- Permintaan ke penyedia AI mengirim judul/deskripsi RSS dan data indikator yang dipilih; jangan
  menganalisis materi yang tidak boleh keluar dari komputer Anda.
- RSS digunakan sesuai tujuan sindikasi: hanya judul, tautan, tanggal, dan cuplikan pendek.
- Tidak ada klaim bahwa layanan gratis bersifat permanen. Periksa ketentuan dan kuota masing-masing
  penyedia sebelum mengandalkannya untuk publikasi.
- Semua keluaran AI wajib ditinjau manusia sebelum dipublikasikan sebagai riset.

Lisensi kode: bebas dipakai dan dimodifikasi untuk keperluan pribadi maupun publikasi riset.
