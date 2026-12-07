from __future__ import annotations

import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any

from .cluster import assign_clusters
from .config import Settings
from .connectors import get_connector
from .db import Database
from .models import Cluster, Item, SourceConfig
from .scoring import (
    apply_cluster_scores,
    freshness_score,
    relevance_score,
    score_cluster,
    source_overall,
)
from .text import canonical_url, detect_language, parse_datetime, stable_id, utcnow


def _normalize_item(
    item: Item,
    source: SourceConfig,
    settings: Settings,
    now: datetime,
) -> Item:
    item.source_id = source.id
    item.source_name = source.name
    item.source_type = source.type
    item.source_tier = source.tier
    item.source_score = source_overall(source, settings.scoring.get("source_weights"))
    item.canonical_url = canonical_url(item.url)
    if item.language in {"", "en"}:
        item.language = detect_language(f"{item.title} {item.summary}")
    item.external_id = item.external_id or item.url or item.title
    item.id = stable_id(item.source_id, item.external_id or item.canonical_url or item.title)
    item.fetched_at = item.fetched_at or now
    item.first_seen_at = item.first_seen_at or now
    item.last_seen_at = now
    item.freshness_score = freshness_score(
        item.published_at,
        now,
        float(settings.scoring.get("freshness_half_life_hours", 12.0)),
    )
    item.relevance_score = relevance_score(
        f"{item.title} {item.summary}",
        settings.niche_keywords,
    )
    item.confidence_score = item.source_score
    return item


def _fetch_one(
    source: SourceConfig,
    settings: Settings,
) -> tuple[SourceConfig, list[Item], str, float]:
    start = time.perf_counter()
    try:
        connector = get_connector(source.connector)
        items = connector.fetch(source, settings)
        latency = (time.perf_counter() - start) * 1000
        return source, items, "", latency
    except Exception as exc:
        latency = (time.perf_counter() - start) * 1000
        return source, [], str(exc), latency


def _dedupe_new(items: list[Item]) -> list[Item]:
    best: dict[str, Item] = {}
    for item in items:
        if not item.title or not item.url:
            continue
        key = item.id or f"{item.source_id}|{item.canonical_url or item.url}"
        existing = best.get(key)
        if existing is None:
            best[key] = item
            continue
        # Keep the higher-trust copy if a source returns the same item twice.
        if item.source_score > existing.source_score:
            best[key] = item
    return list(best.values())


def collect(
    settings: Settings,
    sources: list[SourceConfig],
    *,
    only_sources: set[str] | None = None,
    force: bool = False,
    ignore_budget: bool = False,
) -> dict[str, Any]:
    db = Database(settings.database_path)
    db.init_schema()
    now = utcnow()
    run_started = now
    usage_date = now.date().isoformat()

    enabled = [
        source
        for source in sources
        if source.enabled and (not only_sources or source.id in only_sources)
    ]
    if not enabled:
        raise RuntimeError("No enabled sources selected")

    health_map = db.get_source_health_map()
    skipped: list[dict[str, str]] = []
    attempt: list[SourceConfig] = []

    for source in enabled:
        if source.min_interval_minutes > 0 and not force:
            last_run = health_map.get(source.id, {}).get("last_run_at")
            if last_run:
                next_run = parse_datetime(last_run) + timedelta(
                    minutes=source.min_interval_minutes
                )
                if now < next_run:
                    skipped.append(
                        {
                            "source_id": source.id,
                            "reason": (
                                f"interval ({source.min_interval_minutes}m, "
                                f"next {next_run.isoformat()})"
                            ),
                        }
                    )
                    continue

        budget = settings.budgets.get(source.connector)
        if budget and not ignore_budget:
            usage = db.get_provider_usage(source.connector, usage_date)
            if usage["runs"] >= budget["daily_runs"]:
                skipped.append(
                    {"source_id": source.id, "reason": "provider daily run budget"}
                )
                continue
            if usage["items"] >= budget["daily_items"]:
                skipped.append(
                    {"source_id": source.id, "reason": "provider daily item budget"}
                )
                continue

        attempt.append(source)

    fetched: list[Item] = []
    source_stats: list[dict[str, Any]] = []
    stale_dropped = 0

    if attempt:
        with ThreadPoolExecutor(max_workers=max(1, settings.max_workers)) as pool:
            futures = [pool.submit(_fetch_one, source, settings) for source in attempt]
            for future in as_completed(futures):
                source, items, error, latency = future.result()
                normalized = [_normalize_item(item, source, settings, now) for item in items]
                normalized = [item for item in normalized if item.title and item.url]
                cutoff = now - timedelta(hours=settings.max_item_age_hours)
                fresh = [item for item in normalized if item.published_at >= cutoff]
                stale_dropped += len(normalized) - len(fresh)
                normalized = fresh
                fetched.extend(normalized)
                db.record_health(
                    source.id,
                    source.name,
                    success=not bool(error),
                    items_count=len(normalized),
                    latency_ms=latency,
                    error=error,
                )
                db.add_provider_usage(
                    source.connector,
                    usage_date,
                    runs=1,
                    items=len(normalized),
                )
                source_stats.append(
                    {
                        "source_id": source.id,
                        "source_name": source.name,
                        "connector": source.connector,
                        "items": len(normalized),
                        "latency_ms": round(latency, 1),
                        "error": error,
                    }
                )

    new_items = _dedupe_new(fetched)

    # Load recent items so a new item can join a story that started in an
    # earlier run. Existing items keep their first_seen_at.
    existing_items = db.get_items_since(hours=72)
    known_ids = {item.id for item in existing_items}
    new_ids = {item.id for item in new_items if item.id not in known_ids}

    by_id: dict[str, Item] = {item.id: item for item in existing_items}
    for item in new_items:
        previous = by_id.get(item.id)
        if previous is not None:
            item.first_seen_at = previous.first_seen_at
        by_id[item.id] = item
    all_items = list(by_id.values())

    existing_clusters = db.get_clusters_since(hours=72)
    clusters = assign_clusters(
        all_items,
        existing_clusters,
        now=now,
        new_item_ids=new_ids,
    )

    for cluster in clusters:
        score_cluster(cluster, now, settings.scoring)
        apply_cluster_scores(cluster)

    all_cluster_items = [item for cluster in clusters for item in cluster.items]
    db.upsert_items(all_cluster_items)
    db.upsert_clusters(clusters)

    run_finished = utcnow()
    stats = {
        "sources_enabled": len(enabled),
        "sources_attempted": len(attempt),
        "sources_succeeded": sum(1 for row in source_stats if not row["error"]),
        "sources_failed": sum(1 for row in source_stats if row["error"]),
        "sources_skipped": skipped,
        "raw_items": len(fetched),
        "stale_items_dropped": stale_dropped,
        "fetched_items": len(new_items),
        "new_items": len(new_ids),
        "known_items_seen": len(new_items) - len(new_ids),
        "recent_items_considered": len(all_items),
        "clusters": len(clusters),
        "top_sources": sorted(source_stats, key=lambda row: row["items"], reverse=True)[:8],
        "errors": [row for row in source_stats if row["error"]],
    }
    db.record_run(run_started, run_finished, stats)
    db.close()
    return stats
