from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .cluster import near_duplicate_mask
from .config import Settings
from .db import Database
from .models import Cluster
from .text import iso, utcnow


def _is_focus_cluster(cluster: Cluster, keywords: Iterable[str]) -> bool:
    haystack = f"{cluster.label} {cluster.summary[:400]}".lower()
    for keyword in keywords:
        needle = str(keyword).strip().lower()
        if needle and needle in haystack:
            return True
    return False


def _cluster_payload(cluster: Cluster, *, focus: bool = False) -> dict[str, Any]:
    sources: dict[str, dict[str, Any]] = {}
    for item in cluster.items:
        entry = sources.setdefault(
            item.source_id,
            {
                "id": item.source_id,
                "name": item.source_name,
                "type": item.source_type,
                "tier": item.source_tier,
                "score": item.source_score,
                "url": item.url,
            },
        )
        if item.source_score > entry["score"]:
            entry["score"] = item.source_score
            entry["url"] = item.url

    sorted_sources = sorted(sources.values(), key=lambda row: row["score"], reverse=True)
    primary = (
        max(cluster.items, key=lambda item: (item.source_score, item.published_at))
        if cluster.items
        else None
    )
    why: list[str] = []
    if cluster.confidence_score >= 85:
        why.append("high source confidence")
    if cluster.source_count >= 2:
        why.append(f"cross-source corroboration ({cluster.source_count} sources)")
    if cluster.latest_score >= 80:
        why.append("very fresh")
    if cluster.trend_score >= 70:
        why.append("strong trend signal")
    if cluster.relevance_score >= 70:
        why.append("high niche relevance")
    if not why:
        why.append("included to maintain digest coverage")

    return {
        "cluster_id": cluster.id,
        "title": cluster.label,
        "summary": cluster.summary,
        "category": cluster.category,
        "priority": cluster.priority_score,
        "confidence": cluster.confidence_score,
        "freshness": cluster.latest_score,
        "trend": cluster.trend_score,
        "relevance": cluster.relevance_score,
        "focus": focus,
        "sources": sorted_sources,
        "url": primary.url if primary else "",
        "published_at": iso(primary.published_at) if primary else "",
        "item_count": cluster.item_count,
        "source_count": cluster.source_count,
        "why": why,
    }


def select_clusters(
    clusters: Iterable[Cluster],
    *,
    min_items: int = 30,
    max_items: int = 80,
    dedupe: bool = True,
    focus_keywords: Iterable[str] | None = None,
    focus_min_share: float = 0.50,
    focus_max_share: float = 0.75,
) -> list[Cluster]:
    candidates = [cluster for cluster in clusters if cluster.items]
    candidates.sort(key=lambda cluster: cluster.priority_score, reverse=True)
    if not candidates:
        return []

    if dedupe:
        keep = near_duplicate_mask(
            [f"{cluster.label} {cluster.summary[:300]}" for cluster in candidates]
        )
        candidates = [
            cluster for cluster, keep_it in zip(candidates, keep) if keep_it
        ]

    limit = min(max_items, len(candidates))
    selected = candidates[:limit]
    selected_ids = {cluster.id for cluster in selected}

    # Keep the digest from becoming one-note. Reserve part of the output for
    # trending and latest stories by swapping out the weakest cluster that does
    # not match the category. This works even when there are more candidates
    # than slots.
    for predicate, share in (
        (lambda cluster: cluster.is_trending, 0.30),
        (lambda cluster: cluster.is_latest, 0.30),
    ):
        target = max(1, int(limit * share))
        matching = [cluster for cluster in selected if predicate(cluster)]
        if len(matching) >= target:
            continue
        for candidate in candidates:
            if len(matching) >= target:
                break
            if candidate.id in selected_ids or not predicate(candidate):
                continue
            removable = [cluster for cluster in selected if not predicate(cluster)]
            if not removable:
                break
            victim = min(removable, key=lambda cluster: cluster.priority_score)
            selected.remove(victim)
            selected_ids.discard(victim.id)
            selected.append(candidate)
            selected_ids.add(candidate.id)
            matching.append(candidate)

    selected.sort(key=lambda cluster: cluster.priority_score, reverse=True)

    # If there is not enough content, return what exists. If there is enough
    # content but the category balancing left us short, fill from the remaining
    # candidates to reach the requested minimum.
    if len(selected) < min_items:
        for cluster in candidates:
            if len(selected) >= min_items:
                break
            if cluster.id not in selected_ids:
                selected.append(cluster)
                selected_ids.add(cluster.id)
        selected.sort(key=lambda cluster: cluster.priority_score, reverse=True)

    # Keep the digest focused on Tamil Nadu while leaving room for national
    # India coverage. Without this, high-volume national feeds drown out the
    # smaller Tamil source set even when the niche is Tamil-first.
    if focus_keywords:
        focus_ids = {
            cluster.id
            for cluster in candidates
            if _is_focus_cluster(cluster, focus_keywords)
        }
        size = len(selected)
        min_focus = int(round(size * max(0.0, min(1.0, focus_min_share))))
        max_focus = int(round(size * max(0.0, min(1.0, focus_max_share))))
        max_focus = max(max_focus, min_focus)

        def focus_count() -> int:
            return sum(1 for cluster in selected if cluster.id in focus_ids)

        if focus_count() < min_focus:
            for candidate in candidates:
                if focus_count() >= min_focus:
                    break
                if candidate.id in selected_ids or candidate.id not in focus_ids:
                    continue
                removable = [cluster for cluster in selected if cluster.id not in focus_ids]
                if not removable:
                    break
                victim = min(removable, key=lambda cluster: cluster.priority_score)
                selected.remove(victim)
                selected_ids.discard(victim.id)
                selected.append(candidate)
                selected_ids.add(candidate.id)

        if focus_count() > max_focus:
            for candidate in candidates:
                if focus_count() <= max_focus:
                    break
                if candidate.id in selected_ids or candidate.id in focus_ids:
                    continue
                removable = [cluster for cluster in selected if cluster.id in focus_ids]
                if not removable:
                    break
                victim = min(removable, key=lambda cluster: cluster.priority_score)
                selected.remove(victim)
                selected_ids.discard(victim.id)
                selected.append(candidate)
                selected_ids.add(candidate.id)

        selected.sort(key=lambda cluster: cluster.priority_score, reverse=True)

    return selected[:max_items]


def build_digest_payload(
    settings: Settings,
    clusters: list[Cluster],
    *,
    digest_date: str,
    min_items: int,
    max_items: int,
    selected: list[Cluster] | None = None,
) -> dict[str, Any]:
    if selected is None:
        selected = select_clusters(clusters, min_items=min_items, max_items=max_items)
    focus_keywords = settings.niche_primary_keywords
    updates = [
        _cluster_payload(
            cluster,
            focus=_is_focus_cluster(cluster, focus_keywords) if focus_keywords else False,
        )
        for cluster in selected
    ]
    for rank, update in enumerate(updates, start=1):
        update["rank"] = rank

    latest_count = sum(1 for cluster in selected if cluster.is_latest)
    trending_count = sum(1 for cluster in selected if cluster.is_trending)
    both_count = sum(1 for cluster in selected if cluster.is_latest and cluster.is_trending)

    return {
        "date": digest_date,
        "generated_at": iso(utcnow()),
        "niche": settings.niche_name,
        "counts": {
            "total": len(updates),
            "latest": latest_count,
            "trending": trending_count,
            "both": both_count,
        },
        "limits": {"min": min_items, "max": max_items},
        "updates": updates,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    counts = payload["counts"]
    lines.append(f"# TrendAI Source Digest — {payload['date']}")
    lines.append("")
    lines.append(f"**Niche:** {payload['niche']}  ")
    lines.append(
        f"**Updates:** {counts['total']} "
        f"(latest: {counts['latest']}, trending: {counts['trending']}, both: {counts['both']})  "
    )
    lines.append(f"**Generated:** {payload['generated_at']}")
    lines.append("")
    lines.append("> X and Reddit are signal sources. Official sources and wires are the factual layer.")
    lines.append("")

    for update in payload["updates"]:
        lines.append(f"## {update['rank']}. {update['title']}")
        lines.append("")
        lines.append(
            f"**Priority:** {update['priority']:.1f} · "
            f"**Confidence:** {update['confidence']:.1f} · "
            f"**Freshness:** {update['freshness']:.1f} · "
            f"**Trend:** {update['trend']:.1f} · "
            f"**Category:** {update['category']}"
        )
        lines.append("")
        source_names = ", ".join(
            f"{source['name']} ({source['score']:.0f})" for source in update["sources"]
        )
        lines.append(f"**Sources:** {source_names}")
        lines.append("")
        if update["summary"]:
            lines.append(update["summary"])
            lines.append("")
        if update["url"]:
            lines.append(f"[Open source]({update['url']})")
            lines.append("")
        lines.append(f"**Why it is here:** {', '.join(update['why'])}")
        lines.append("")
        lines.append("---")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_digest(
    settings: Settings,
    clusters: list[Cluster],
    *,
    digest_date: str | None = None,
    min_items: int | None = None,
    max_items: int | None = None,
    db: Database | None = None,
) -> tuple[dict[str, Any], Path, Path]:
    date_value = digest_date or utcnow().date().isoformat()
    min_value = settings.daily_min_updates if min_items is None else min_items
    max_value = settings.daily_max_updates if max_items is None else max_items
    if min_value > max_value:
        raise ValueError("min_items cannot be greater than max_items")

    selected = select_clusters(
        clusters,
        min_items=min_value,
        max_items=max_value,
        focus_keywords=settings.niche_primary_keywords,
        focus_min_share=settings.niche_focus_min_share,
        focus_max_share=settings.niche_focus_max_share,
    )
    if db is not None:
        db.save_digest(date_value, selected)

    payload = build_digest_payload(
        settings,
        clusters,
        digest_date=date_value,
        min_items=min_value,
        max_items=max_value,
        selected=selected,
    )

    settings.digest_dir.mkdir(parents=True, exist_ok=True)
    json_path = settings.digest_dir / f"{date_value}.json"
    md_path = settings.digest_dir / f"{date_value}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return payload, json_path, md_path


def digest(
    settings: Settings,
    *,
    digest_date: str | None = None,
    min_items: int | None = None,
    max_items: int | None = None,
    hours: int = 30,
) -> tuple[dict[str, Any], Path, Path]:
    db = Database(settings.database_path)
    db.init_schema()
    clusters = db.get_clusters_with_items(hours=hours)
    try:
        return write_digest(
            settings,
            clusters,
            digest_date=digest_date,
            min_items=min_items,
            max_items=max_items,
            db=db,
        )
    finally:
        db.close()
