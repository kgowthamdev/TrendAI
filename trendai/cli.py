from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from typing import Any

from .config import (
    ROOT,
    ensure_dirs,
    load_settings,
    load_sources,
    resolve_path,
)
from .db import Database
from .digest import digest as build_digest
from .models import SourceConfig
from .pipeline import collect as run_collect
from .scoring import source_overall
from .text import iso, utcnow


def _fmt(value: Any, width: int) -> str:
    text = str(value)
    if len(text) > width:
        return text[: max(0, width - 1)] + "..."
    return text


def _table(headers: list[str], rows: list[list[Any]], widths: list[int]) -> str:
    lines = []
    header = "  ".join(_fmt(h, w).ljust(w) for h, w in zip(headers, widths))
    lines.append(header)
    lines.append("-" * len(header))
    for row in rows:
        lines.append("  ".join(_fmt(c, w).ljust(w) for c, w in zip(row, widths)))
    return "\n".join(lines)


def _parse_only(value: str | None) -> set[str] | None:
    if not value:
        return None
    return {part.strip() for part in value.split(",") if part.strip()}


def _select_sources(
    sources: list[SourceConfig], only: set[str] | None
) -> list[SourceConfig]:
    if not only:
        return sources
    known = {source.id for source in sources}
    unknown = sorted(only - known)
    if unknown:
        raise SystemExit(f"Unknown source id(s): {', '.join(unknown)}")
    return [source for source in sources if source.id in only]


def _print_collect_summary(stats: dict[str, Any]) -> None:
    print(
        f"Sources: {stats['sources_attempted']} attempted / "
        f"{stats['sources_enabled']} enabled | "
        f"{stats['sources_succeeded']} ok | {stats['sources_failed']} failed | "
        f"{len(stats['sources_skipped'])} skipped"
    )
    print(
        f"Items: {stats['raw_items']} fetched | {stats['new_items']} new | "
        f"{stats['known_items_seen']} already known | "
        f"{stats['clusters']} clusters"
    )
    for row in stats.get("top_sources", []):
        print(f"  + {row['source_id']}: {row['items']} items ({row['latency_ms']} ms)")
    errors = stats.get("errors", [])
    if errors:
        print("Failures:")
        for row in errors[:10]:
            print(f"  ! {row['source_id']}: {row['error'][:200]}")
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more")
    skipped = stats.get("sources_skipped", [])
    if skipped:
        print("Skipped:")
        for row in skipped[:10]:
            print(f"  - {row['source_id']}: {row['reason']}")
        if len(skipped) > 10:
            print(f"  ... and {len(skipped) - 10} more")


def cmd_init(args: argparse.Namespace) -> int:
    settings = load_settings()
    ensure_dirs(settings)
    db = Database(settings.database_path)
    db.init_schema()
    db.close()
    (ROOT / "data" / "manual_items.json").parent.mkdir(parents=True, exist_ok=True)
    manual_path = ROOT / "data" / "manual_items.json"
    if not manual_path.exists():
        manual_path.write_text("[]\n", encoding="utf-8")
    print(f"Database: {settings.database_path}")
    print(f"Digests:  {settings.digest_dir}")
    print(f"Manual:   {manual_path}")
    print("Initialised.")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    settings = load_settings()
    ensure_dirs(settings)
    sources = _select_sources(load_sources(), _parse_only(args.only))
    stats = run_collect(
        settings,
        sources,
        only_sources=_parse_only(args.only),
        force=args.force,
        ignore_budget=args.ignore_budget,
    )
    if args.json:
        print(json.dumps(stats, indent=2, ensure_ascii=False))
    else:
        _print_collect_summary(stats)
    return 0


def cmd_digest(args: argparse.Namespace) -> int:
    settings = load_settings()
    ensure_dirs(settings)
    payload, json_path, md_path = build_digest(
        settings,
        digest_date=args.date,
        min_items=args.min,
        max_items=args.max,
        hours=args.hours,
    )
    counts = payload["counts"]
    print(
        f"Digest {payload['date']}: {counts['total']} updates "
        f"(latest {counts['latest']}, trending {counts['trending']}, "
        f"both {counts['both']})"
    )
    print(f"  JSON: {json_path}")
    print(f"  MD:   {md_path}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    settings = load_settings()
    ensure_dirs(settings)
    only = _parse_only(args.only)
    sources = _select_sources(load_sources(), only)
    stats = run_collect(
        settings,
        sources,
        only_sources=only,
        force=args.force,
        ignore_budget=args.ignore_budget,
    )
    if args.json:
        print(json.dumps(stats, indent=2, ensure_ascii=False))
    else:
        _print_collect_summary(stats)
    print()
    return cmd_digest(args)


def cmd_sources(args: argparse.Namespace) -> int:
    settings = load_settings()
    sources = load_sources()
    rows: list[list[Any]] = []
    for source in sources:
        if args.enabled_only and not source.enabled:
            continue
        rows.append(
            [
                source.id,
                "on" if source.enabled else "off",
                source.connector,
                source.type,
                f"T{source.tier}",
                f"{source_overall(source, settings.scoring.get('source_weights')):.0f}",
                f"{source.min_interval_minutes}m",
                source.name,
            ]
        )
    print(
        _table(
            ["ID", "ON", "CONNECTOR", "TYPE", "TIER", "SCORE", "EVERY", "NAME"],
            rows,
            [22, 3, 16, 15, 4, 5, 6, 40],
        )
    )
    enabled = sum(1 for source in sources if source.enabled)
    print(f"\n{enabled} enabled / {len(sources)} configured")
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    settings = load_settings()
    db = Database(settings.database_path)
    db.init_schema()
    health = db.get_source_health()
    usage_date = utcnow().date().isoformat()
    usage = db.get_provider_usage_all(usage_date)
    db.close()
    if not health:
        print("No health data yet. Run: python -m trendai collect")
        return 0
    rows = []
    for row in health:
        rows.append(
            [
                row["source_id"],
                "ok" if not row["consecutive_failures"] else "fail",
                row["consecutive_failures"],
                row["items_last_run"],
                f"{float(row['latency_ms'] or 0):.0f}ms",
                (row["last_success_at"] or "")[:19],
                (row["last_error"] or "")[:60],
            ]
        )
    print(
        _table(
            ["SOURCE", "STATE", "FAILS", "ITEMS", "LATENCY", "LAST OK", "LAST ERROR"],
            rows,
            [22, 5, 5, 5, 8, 19, 60],
        )
    )
    if usage:
        print(f"\nProvider usage for {usage_date}:")
        for row in usage:
            print(
                f"  {row['provider']}: {row['runs']} runs, {row['items']} items"
            )
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    settings = load_settings()
    db = Database(settings.database_path)
    db.init_schema()
    stats = db.stats()
    usage = db.get_provider_usage_all(utcnow().date().isoformat())
    db.close()
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    if usage:
        print("Provider usage today:")
        print(json.dumps(usage, indent=2, ensure_ascii=False))
    return 0


def cmd_test_source(args: argparse.Namespace) -> int:
    from .connectors import get_connector

    settings = load_settings()
    sources = {source.id: source for source in load_sources()}
    source = sources.get(args.source_id)
    if source is None:
        print(f"Unknown source id: {args.source_id}")
        return 1
    print(
        f"Testing {source.id} via {source.connector} "
        f"(enabled={source.enabled}, interval={source.min_interval_minutes}m)"
    )
    try:
        items = get_connector(source.connector).fetch(source, settings)
    except Exception as exc:
        print(f"FAILED: {exc}")
        return 1
    print(f"OK: {len(items)} items")
    for item in items[: args.limit]:
        print(
            f"  - [{item.kind}] {item.title[:100]}\n"
            f"    {iso(item.published_at)} | {item.url[:120]}"
        )
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[tuple[str, str, str]] = []  # status, label, detail

    def add(status: str, label: str, detail: str = "") -> None:
        checks.append((status, label, detail))

    version = sys.version_info
    if version >= (3, 10):
        add("ok", "Python", f"{version.major}.{version.minor}.{version.micro}")
    else:
        add("fail", "Python", "3.10+ required")

    settings_path = ROOT / "config" / "settings.json"
    sources_path = ROOT / "config" / "sources.json"
    add("ok" if settings_path.exists() else "fail", "config/settings.json")
    add("ok" if sources_path.exists() else "fail", "config/sources.json")

    try:
        settings = load_settings()
        sources = load_sources()
    except Exception as exc:
        add("fail", "Config loads", str(exc))
        settings = None
        sources = []

    enabled = [source for source in sources if source.enabled]
    setup_required = [source for source in sources if "setup-required" in source.tags]
    add("ok" if enabled else "fail", "Enabled sources", str(len(enabled)))
    if setup_required:
        add(
            "warn",
            "Disabled until setup",
            ", ".join(source.id for source in setup_required),
        )

    twscrape_ready = importlib.util.find_spec("twscrape") is not None
    add("ok" if twscrape_ready else "warn", "twscrape installed", "pip install twscrape")
    twscrape_db = resolve_path(
        str(
            (settings.providers if settings else {}).get(
                "twscrape_db", "data/twscrape_accounts.db"
            )
        )
    )
    add(
        "ok" if twscrape_db.exists() else "warn",
        "twscrape account DB",
        str(twscrape_db),
    )

    list_ids: list[str] = []
    for source in sources:
        if source.connector != "x_twscrape":
            continue
        list_ids.extend(str(value) for value in source.params.get("list_ids", []))
    configured_lists = [value for value in list_ids if value.isdigit()]
    add(
        "ok" if configured_lists else "warn",
        "X list id",
        ", ".join(configured_lists) if configured_lists else "set a numeric list id",
    )

    praw_ready = importlib.util.find_spec("praw") is not None
    add("ok" if praw_ready else "warn", "praw installed (optional)", "pip install praw")
    reddit_creds = bool(os.environ.get("REDDIT_CLIENT_ID")) and bool(
        os.environ.get("REDDIT_CLIENT_SECRET")
    )
    add(
        "ok" if reddit_creds else "warn",
        "Reddit API credentials",
        "REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET",
    )
    twex_key = bool(os.environ.get("TWEXAPI_API_KEY"))
    add(
        "ok" if twex_key else "warn",
        "TwexAPI key (optional fallback)",
        "TWEXAPI_API_KEY",
    )

    database_path = (
        settings.database_path
        if settings is not None
        else ROOT / "data" / "trendai.sqlite3"
    )
    add("ok" if database_path.exists() else "warn", "Database", str(database_path))

    print("TrendAI doctor")
    print("=" * 60)
    for status, label, detail in checks:
        mark = {"ok": "[ok]  ", "warn": "[warn]", "fail": "[fail]"}[status]
        line = f"{mark} {label}"
        if detail:
            line += f" - {detail}"
        print(line)
    print()
    print("X/Reddit setup are optional for the first run: the RSS, official,")
    print("YouTube, Bluesky, Google News/Trends sources work without credentials.")
    return 1 if any(status == "fail" for status, _, _ in checks) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trendai",
        description="Source collection, reliability scoring and daily digest.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create the database and data directories")
    p_init.set_defaults(func=cmd_init)

    p_collect = sub.add_parser("collect", help="fetch sources and update scores")
    p_collect.add_argument("--only", help="comma-separated source ids")
    p_collect.add_argument(
        "--force", action="store_true", help="ignore per-source minimum intervals"
    )
    p_collect.add_argument(
        "--ignore-budget", action="store_true", help="ignore provider daily budgets"
    )
    p_collect.add_argument("--json", action="store_true", help="print raw stats JSON")
    p_collect.set_defaults(func=cmd_collect)

    p_digest = sub.add_parser("digest", help="build the daily 30-80 update digest")
    p_digest.add_argument("--date", help="digest date (YYYY-MM-DD)")
    p_digest.add_argument("--min", type=int, help="minimum updates (default: config)")
    p_digest.add_argument("--max", type=int, help="maximum updates (default: config)")
    p_digest.add_argument(
        "--hours", type=int, default=30, help="lookback window in hours (default: 30)"
    )
    p_digest.set_defaults(func=cmd_digest)

    p_run = sub.add_parser("run", help="collect, then build the digest")
    p_run.add_argument("--only", help="comma-separated source ids")
    p_run.add_argument("--force", action="store_true")
    p_run.add_argument("--ignore-budget", action="store_true")
    p_run.add_argument("--json", action="store_true")
    p_run.add_argument("--date", help="digest date (YYYY-MM-DD)")
    p_run.add_argument("--min", type=int)
    p_run.add_argument("--max", type=int)
    p_run.add_argument("--hours", type=int, default=30)
    p_run.set_defaults(func=cmd_run)

    p_sources = sub.add_parser("sources", help="list configured sources and scores")
    p_sources.add_argument("--enabled-only", action="store_true")
    p_sources.set_defaults(func=cmd_sources)

    p_health = sub.add_parser("health", help="show source health and provider usage")
    p_health.set_defaults(func=cmd_health)

    p_stats = sub.add_parser("stats", help="show database counts")
    p_stats.set_defaults(func=cmd_stats)

    p_test = sub.add_parser("test-source", help="fetch one source without writing")
    p_test.add_argument("source_id")
    p_test.add_argument("--limit", type=int, default=10)
    p_test.set_defaults(func=cmd_test_source)

    p_doctor = sub.add_parser("doctor", help="check setup and credentials")
    p_doctor.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
