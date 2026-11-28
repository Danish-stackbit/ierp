"""CLI IERP: jalankan fitur inti tanpa Streamlit.

Contoh:
    python -m ierp.cli init
    python -m ierp.cli collect
    python -m ierp.cli econ --countries WLD IDN USA
    python -m ierp.cli analyze 12
    python -m ierp.cli paper 12 13 --focus "Transmisi suku bunga ke Indonesia"
    python -m ierp.cli brief
    python -m ierp.cli export
"""
from __future__ import annotations

import argparse
import csv
import json
import sys

from ierp import analysis, collect, config, db, econ, reports


def cmd_init(_args) -> None:
    db.init_db()
    print(f"Database siap: {config.DB_PATH}")


def cmd_collect(_args) -> None:
    stats = collect.collect_all()
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def cmd_recategorize(_args) -> None:
    print(f"{collect.recategorize_all()} berita dihitung ulang.")


def cmd_econ(args) -> None:
    if args.fred:
        print(json.dumps(econ.sync_fred(), ensure_ascii=False, indent=2))
    result = econ.sync_worldbank(args.countries, args.series or None)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_analyze(args) -> None:
    result = analysis.analyze_news(args.news_id, profile=args.profile)
    print(f"Analisis #{result['id']} -> {result['path']}")
    print(f"Model: {result['provider']} / {result['model']}")
    for warning in result["warnings"]:
        print(f"PERINGATAN: {warning}")


def cmd_paper(args) -> None:
    result = analysis.generate_paper(args.news_ids, focus=args.focus, profile=args.profile)
    print(f"Makalah #{result['id']} -> {result['path']}")
    print(f"Model: {result['provider']} / {result['model']}")
    for warning in result["warnings"]:
        print(f"PERINGATAN: {warning}")


def cmd_brief(_args) -> None:
    with db.session() as conn:
        text = reports.build_daily_brief(conn)
    print(f"Ringkasan harian disimpan ({len(text)} karakter).")


def cmd_export(_args) -> None:
    config.ensure_dirs()
    with db.session() as conn:
        news = [dict(r) for r in conn.execute("SELECT * FROM news_articles ORDER BY id").fetchall()]
        analyses = [dict(r) for r in conn.execute("SELECT * FROM research_analyses ORDER BY id").fetchall()]
        papers = [dict(r) for r in conn.execute("SELECT * FROM research_papers ORDER BY id").fetchall()]
        indicators = [dict(r) for r in conn.execute(
            "SELECT * FROM indicator_observations ORDER BY indicator_id, obs_date").fetchall()]
    (config.EXPORT_DIR).mkdir(parents=True, exist_ok=True)
    reports.write_json(config.EXPORT_DIR / "news.json", news)
    reports.write_json(config.EXPORT_DIR / "analyses.json", analyses)
    reports.write_json(config.EXPORT_DIR / "papers.json", papers)
    reports.write_json(config.EXPORT_DIR / "indicator_observations.json", indicators)
    if news:
        with open(config.EXPORT_DIR / "news.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(news[0].keys()))
            writer.writeheader()
            writer.writerows(news)
    print(f"Ekspor selesai di {config.EXPORT_DIR}")


def cmd_backup(_args) -> None:
    import datetime as dt

    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    target = config.EXPORT_DIR / f"ierp-backup-{stamp}.db"
    db.backup_to(target)
    print(f"Cadangan database: {target}")


def cmd_models(_args) -> None:
    from ierp.ai import providers

    for provider in providers.list_providers():
        configured = provider["models"]
        remote, error = providers.fetch_models(provider)
        print(f"\n[{provider['name']}] kunci={'ada' if provider['api_key_present'] else 'belum diset'}")
        print(f"  dikonfigurasi: {', '.join(configured) or '(kosong)'}")
        if error:
            print(f"  daftar langsung: tidak tersedia ({error})")
            continue
        missing = [m for m in configured if m not in remote]
        print(f"  tersedia di penyedia: {len(remote)} model")
        if missing:
            print(f"  TIDAK ditemukan di daftar penyedia: {', '.join(missing)}")
        else:
            print("  semua model terkonfigurasi ada di daftar penyedia")


def cmd_status(_args) -> None:
    from ierp.ai import providers
    with db.session() as conn:
        total = conn.execute("SELECT count(*) AS c FROM news_articles").fetchone()["c"]
        today = conn.execute(
            "SELECT count(*) AS c FROM news_articles WHERE date(fetched_at)=date('now')").fetchone()["c"]
        obs = conn.execute("SELECT count(*) AS c FROM indicator_observations").fetchone()["c"]
    print(f"Berita: {total} (hari ini: {today}) | Observasi indikator: {obs}")
    for provider in providers.list_providers():
        key = "kunci ada" if provider["api_key_present"] else "kunci belum diset"
        print(f"- {provider['name']:<12} status={provider['status']:<16} {key} "
              f"prioritas={provider['priority']} model={len(provider['models'])}")


def main(argv: list[str] | None = None) -> int:
    # Konsol Windows lama (cp1252) bisa gagal mencetak teks non-ASCII.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    parser = argparse.ArgumentParser(prog="ierp", description="Independent Economic Research Platform")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init").set_defaults(func=cmd_init)
    sub.add_parser("collect").set_defaults(func=cmd_collect)
    sub.add_parser("recategorize").set_defaults(func=cmd_recategorize)
    sub.add_parser("brief").set_defaults(func=cmd_brief)
    sub.add_parser("export").set_defaults(func=cmd_export)
    sub.add_parser("backup").set_defaults(func=cmd_backup)
    sub.add_parser("models").set_defaults(func=cmd_models)
    sub.add_parser("status").set_defaults(func=cmd_status)

    p_econ = sub.add_parser("econ")
    p_econ.add_argument("--countries", nargs="*", default=["WLD", "IDN", "USA"])
    p_econ.add_argument("--series", nargs="*", default=[])
    p_econ.add_argument("--fred", action="store_true", help="sinkronkan FRED (butuh FRED_API_KEY)")
    p_econ.set_defaults(func=cmd_econ)

    p_analyze = sub.add_parser("analyze")
    p_analyze.add_argument("news_id", type=int)
    p_analyze.add_argument("--profile", default="DEEP_RESEARCH")
    p_analyze.set_defaults(func=cmd_analyze)

    p_paper = sub.add_parser("paper")
    p_paper.add_argument("news_ids", nargs="+", type=int)
    p_paper.add_argument("--focus", default="")
    p_paper.add_argument("--profile", default="LONG_REPORT")
    p_paper.set_defaults(func=cmd_paper)

    args = parser.parse_args(argv)
    db.init_db()
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
