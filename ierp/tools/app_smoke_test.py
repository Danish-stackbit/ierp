"""Asap uji antarmuka: render semua halaman dan beberapa interaksi inti.

Jalankan: python tools/app_smoke_test.py
Tidak memanggil jaringan atau AI; hanya memeriksa render dan filter lokal.
"""
from __future__ import annotations

import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
PAGES = [
    "Ringkasan",
    "Pemantau Berita",
    "Data Ekonomi",
    "Ruang Riset",
    "Makalah Riset",
    "Pengaturan AI",
    "Arsip",
]


def fail(message: str) -> int:
    print(f"GAGAL {message}")
    return 1


def main() -> int:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    if at.exception:
        return fail(f"memuat aplikasi: {[str(e) for e in at.exception]}")

    for page in PAGES:
        at.sidebar.radio[0].set_value(page)
        at.run()
        if at.exception:
            return fail(f"{page}: {[str(e) for e in at.exception]}")
        print(f"OK    render {page}")

    # Interaksi: filter pencarian berita.
    at.sidebar.radio[0].set_value("Pemantau Berita")
    at.run()
    at.text_input[0].set_value("inflasi").run()
    if at.exception:
        return fail(f"filter berita: {[str(e) for e in at.exception]}")
    print("OK    filter pencarian berita")

    # Interaksi: pilih indikator pada halaman data ekonomi (tanpa unduh jaringan).
    at.sidebar.radio[0].set_value("Data Ekonomi")
    at.run()
    if len(at.selectbox):
        at.selectbox[0].set_value(at.selectbox[0].options[0]).run()
        if at.exception:
            return fail(f"pilih indikator: {[str(e) for e in at.exception]}")
        print("OK    pilih indikator ekonomi")

    # Interaksi: buka arsip analisis tersimpan (jika ada).
    at.sidebar.radio[0].set_value("Arsip")
    at.run()
    if at.exception:
        return fail(f"arsip: {[str(e) for e in at.exception]}")
    print("OK    buka arsip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
