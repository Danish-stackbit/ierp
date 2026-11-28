# Menjalankan IERP online 24 jam (gratis, tanpa laptop menyala)

Panduan ini menaruh IERP di **Streamlit Community Cloud**: aplikasi Streamlit berjalan di server
gratis milik Streamlit, bukan di komputer Anda. Setelah selesai, Anda mendapat satu alamat web tetap
yang bisa dibuka dari mana saja, kapan saja, tanpa menyalakan laptop dan tanpa `cloudflared`.

## Yang perlu Anda tahu lebih dulu (jujur, tanpa janji berlebihan)

| Hal | Kenyataan |
|---|---|
| Biaya | Gratis, tanpa kartu kredit. Kuota/ketentuan bisa berubah kapan saja oleh Streamlit. |
| Alamat | Tetap, berbentuk `https://<nama-aplikasi>.streamlit.app`. |
| Siapa yang bisa buka | **Publik** — siapa pun yang punya alamatnya bisa membuka aplikasi. Tidak ada login. |
| Data | Database SQLite di sana **sementara**. Setelah aplikasi tidur lalu dibangunkan lagi, berita, analisis, dan makalah yang dibuat di cloud bisa hilang dan database mulai dari kosong. |
| Kapan tidur | Aplikasi yang tidak dibuka beberapa lama akan tidur otomatis. Membukanya lagi akan membangunkan (butuh beberapa detik sampai semenit). |
| Kunci API | Disimpan di menu **Secrets** Streamlit, **tidak** ikut ke GitHub. |
| RAM/CPU | Terbatas (±1 GB). Cukup untuk IERP, tapi jangan mengumpulkan ribuan feed sekaligus. |

Karena data cloud bisa ter-reset, **gunakan cloud untuk akses jarak jauh dan demo**, sementara
komputer lokal (`C:\ierp`) tetap jadi tempat menyimpan riset yang penting. Ekspor Markdown/DOCX
sebelum aplikasi tidur kalau ada hasil yang ingin disimpan permanen.

Kalau nanti Anda butuh data yang benar-benar permanen di cloud, langkah berikutnya adalah memakai
database online gratis (misalnya Turso/libSQL). Itu pekerjaan terpisah dan belum dipasang di proyek
ini — jangan dijanjikan sebelum diuji.

---

## Langkah 1 — Buat akun GitHub dan repositori

1. Buka <https://github.com/signup> dan buat akun (gratis).
2. Klik tombol **+** di kanan atas → **New repository**.
3. Isi:
   - **Repository name**: `ierp` (huruf kecil, tanpa spasi)
   - Pilih **Public** (wajib untuk paket gratis Streamlit)
   - **Jangan** centang "Add a README file", "Add .gitignore", atau "Choose a license".
4. Klik **Create repository**.

## Langkah 2 — Unggah berkas proyek (tanpa memasang Git)

Gunakan paket bersih `ierp-github.zip` (bukan `ierp-project.zip`, karena paket itu berisi data pribadi
dan database).

1. Ekstrak `ierp-github.zip` ke folder baru, misalnya `C:\ierp-upload`.
2. Pastikan di dalamnya langsung terlihat `app.py`, `requirements.txt`, folder `ierp`, `config`,
   `docs`, `tests`, `tools`. Kalau yang terlihat hanya satu folder `ierp` lagi, masuk ke folder itu.
3. Di halaman repositori GitHub yang baru dibuat, klik **uploading an existing file**.
4. Buka `C:\ierp-upload` di File Explorer, **pilih semua isi folder** (Ctrl+A), lalu seret ke area
   unggah di browser. Tunggu sampai semua berkas muncul di daftar.
5. Di kotak pesan, tulis `IERP: platform riset ekonomi independen`, lalu klik **Commit changes**.

Catatan: Windows kadang menyembunyikan berkas berawalan titik (`.gitignore`, `.env.example`). Kalau
keduanya tidak terlihat dan tidak ikut terunggah, tidak masalah — aplikasi tetap jalan. Yang wajib
ada hanya `app.py`, `requirements.txt`, folder `ierp/`, dan folder `config/`.

Periksa: halaman repositori harus menampilkan `app.py` dan `requirements.txt` di daftar berkas paling
atas. Berkas `.env`, `*.db`, `data/`, `research/`, dan `reports/` **tidak boleh** ada di sana.

## Langkah 3 — Pasang aplikasi di Streamlit Community Cloud

1. Buka <https://share.streamlit.io> dan masuk dengan akun GitHub Anda.
2. Klik **Create app** (atau **New app**).
3. Pilih **Deploy a public app from GitHub**, lalu isi:
   - **Repository**: `<username>/ierp`
   - **Branch**: `main`
   - **Main file path**: `app.py`
4. Buka **Advanced settings**:
   - **Python version**: pilih **3.12**
   - **Secrets**: tempel isi di bawah ini, ganti dengan kunci asli Anda (lihat Langkah 4).
5. Klik **Deploy**. Build pertama butuh 2–5 menit. Setelah selesai, aplikasi langsung online.

## Langkah 4 — Mengisi kunci API lewat Secrets

Format Secrets adalah TOML: `NAMA = "nilai"`, satu per baris, tanpa tanda kutip tambahan di dalam.

```toml
GEMINI_API_KEY = "AIza..."
GROQ_API_KEY = "gsk_..."
OPENROUTER_API_KEY = "sk-or-v1-..."
CEREBRAS_API_KEY = "..."
FRED_API_KEY = "..."
```

Kosongkan saja penyedia yang belum Anda punya kuncinya; aplikasi tetap jalan dalam mode non-AI.
Berkas `.env` di komputer **tidak** ikut terunggah, jadi Secrets adalah satu-satunya tempat kunci di
cloud.

Mengubah Secrets nanti: buka aplikasi → menu **⋮** kanan atas → **Settings** → **Secrets** → **Save**,
lalu **Reboot app** agar nilai baru terbaca.

Kode IERP membaca Secrets ini secara otomatis (lihat `_load_streamlit_secrets()` di `ierp/config.py`),
jadi tidak ada perubahan lain yang perlu Anda lakukan.

## Langkah 5 — Penggunaan pertama

1. Buka alamat aplikasi Anda.
2. Buka halaman **Pengaturan AI** → **Uji cepat semua penyedia** untuk memastikan kunci terbaca.
3. Jalankan **Kumpulkan berita sekarang** sekali. Database cloud masih kosong saat pertama dibuka.
4. Kalau aplikasi terasa lambat di awal, itu normal: server masih membangunkan prosesnya.

---

## Kalau ada masalah

| Gejala | Penyebab dan solusi |
|---|---|
| `ModuleNotFoundError` saat build | `requirements.txt` tidak terunggah atau berada di subfolder. Pastikan letaknya sejajar `app.py`. |
| "Penyedia AI siap: 0" | Secrets belum diisi, salah nama variabel, atau aplikasi belum di-reboot setelah menyimpan Secrets. |
| Aplikasi "sleeping" / tidur | Normal pada paket gratis. Klik **Wake up** atau buka ulang alamatnya. |
| Data hilang setelah beberapa lama | Batasan paket gratis: filesystem cloud bersifat sementara. Ekspor hasil penting ke Markdown/DOCX. |
| Build gagal karena versi Python | Advanced settings → **Python version: 3.12**, lalu reboot. |
| Perubahan kode tidak muncul | Buka menu **⋮** → **Reboot app**, atau tunggu Streamlit mendeteksi commit baru di `main`. |

## Memperbarui kode nanti

Ubah berkas di repositori GitHub (bisa langsung lewat tombol pensil di browser), commit, lalu reboot
aplikasi dari menu **⋮** → **Reboot app**. Tidak perlu Git di komputer.

## Yang tidak dilakukan panduan ini

- Tidak ada login/password: aplikasi bisa dibuka siapa pun yang tahu alamatnya.
- Tidak ada penyimpanan permanen di cloud (lihat tabel di atas).
- Tidak ada jaminan layanan gratis bertahan selamanya. Selalu simpan salinan proyek dan data Anda
  sendiri di komputer.

---

## Publication Studio dan Riset Mendalam di cloud

- **PDF tetap bisa dibuat di cloud.** Server Streamlit tidak memiliki pustaka sistem yang dibutuhkan
  WeasyPrint, jadi IERP otomatis memakai backend **ReportLab** (murni Python, sudah ada di
  `requirements.txt`). Kolom "Mesin PDF" pada halaman Publication Studio menunjukkan backend yang
  benar-benar dipakai — jangan menganggap PDF berhasil bila kolom itu kosong.
- **Berkas hasil desain bersifat sementara.** Dokumen tersimpan di
  `data/exports/publications/…` pada filesystem cloud yang bisa ter-reset saat aplikasi tidur.
  Unduh PDF/DOCX setiap selesai membuat publikasi, atau simpan versi penting di komputer lokal.
- **Riset mendalam menjalankan 14 tahap.** Tiap tahap disimpan di SQLite cloud; bila aplikasi tidur
  di tengah proses, tahap yang sudah selesai tetap ada selama database belum ter-reset, dan sisa tahap
  bisa dilanjutkan dengan tombol **Jalankan semua tahap**.
- **Kuota AI gratis bisa habis.** Semua tahap tetap berjalan dengan hasil deterministik; kualitas
  argumen menurun, bukan aplikasi yang berhenti.
- **Ukuran aplikasi kecil** (tanpa torch/GPU). Satu-satunya tambahan berat adalah `plotly` yang sudah
  dipakai sejak awal.
