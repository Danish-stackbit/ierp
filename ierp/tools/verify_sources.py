"""Periksa ulang klaim pada sumber primer (BLS dan World Bank).

Contoh:
    python tools/verify_sources.py --topic us_bls_2026_10
    python tools/verify_sources.py --paper 3 --apply

Tanpa ``--apply`` skrip hanya melaporkan status; dengan ``--apply`` status pada
tabel ``paper_claims`` diperbarui. Tidak memanggil model AI dan tidak memakai
kunci API apa pun.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ierp import verification  # noqa: E402


def print_claims(claims: list[dict]) -> None:
    if not claims:
        print("Tidak ada klaim untuk diperiksa.")
        return
    for claim in claims:
        print(f"[{claim['status']:<20}] {claim['indicator'][:60]:<60} "
              f"{claim['reported_value']:>10} {claim['unit']}")
        if claim.get("note"):
            print(f"    catatan: {claim['note']}")
    stats = verification.summary(claims)
    print(f"\nTotal {stats['total']} klaim · terverifikasi {stats['VERIFIED']} · "
          f"sebagian {stats['PARTIALLY_VERIFIED']} · belum {stats['UNVERIFIED']} · "
          f"bertentangan {stats['CONTRADICTED']} · sumber tidak tersedia {stats['SOURCE_UNAVAILABLE']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifikasi klaim terhadap sumber primer")
    parser.add_argument("--topic", help="kunci paket verifikasi pada config/verification_sources.json")
    parser.add_argument("--paper", type=int, help="id makalah pada basis data")
    parser.add_argument("--apply", action="store_true", help="simpan hasil ke tabel paper_claims")
    parser.add_argument("--list-topics", action="store_true", help="tampilkan paket verifikasi yang tersedia")
    args = parser.parse_args(argv)

    if args.list_topics:
        for item in verification.topics():
            print(f"{item['key']:<20} {item['label']} ({item['claim_count']} klaim)")
        return 0

    if args.paper:
        claims = verification.claims_for_paper(args.paper)
    elif args.topic:
        claims = verification.claims_for_topic(args.topic)
    else:
        parser.error("pilih --topic, --paper, atau --list-topics")

    checked = verification.verify_claims(claims)
    print_claims(checked)
    if args.apply and args.paper:
        verification.replacing_claims(args.paper, checked)
        print("\nStatus disimpan ke tabel paper_claims.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
