from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Iterable

from .models import Cluster, Item, SourceConfig
from .text import clamp, iso, token_set, usable_summary


def source_overall(source: SourceConfig, weights: dict[str, float] | None = None) -> float:
    weights = weights or {
        "trust": 0.45,
        "freshness": 0.20,
        "operational": 0.15,
        "coverage": 0.10,
        "independence": 0.10,
    }
    score = (
        source.trust * weights.get("trust", 0.45)
        + source.freshness * weights.get("freshness", 0.20)
        + source.operational * weights.get("operational", 0.15)
        + source.coverage * weights.get("coverage", 0.10)
        + source.independence * weights.get("independence", 0.10)
    )
    return round(clamp(score), 2)


def freshness_score(
    published_at: datetime,
    now: datetime,
    half_life_hours: float = 12.0,
) -> float:
    age_hours = max(0.0, (now - published_at).total_seconds() / 3600.0)
    if half_life_hours <= 0:
        return 100.0 if age_hours <= 1 else 0.0
    return round(100.0 * math.exp(-age_hours / half_life_hours), 2)


def relevance_score(text: str, keywords: Iterable[str]) -> float:
    haystack = (text or "").lower()
    matches = 0
    for keyword in keywords:
        needle = str(keyword).strip().lower()
        if needle and needle in haystack:
            matches += 1
    if not keywords:
        return 50.0
    return round(clamp(45.0 + matches * 12.0), 2)


def _engagement_raw(engagement: dict[str, float]) -> float:
    likes = float(engagement.get("likes", 0) or 0)
    reposts = float(engagement.get("reposts", 0) or 0)
    replies = float(engagement.get("replies", 0) or 0)
    comments = float(engagement.get("comments", 0) or 0)
    views = float(engagement.get("views", 0) or 0)
    upvotes = float(engagement.get("upvotes", 0) or 0)
    return likes + 2.0 * reposts + 2.0 * replies + 1.5 * comments + 0.02 * views + 0.5 * upvotes


def engagement_score(engagement: dict[str, float]) -> float:
    raw = _engagement_raw(engagement)
    if raw <= 0:
        return 0.0
    return round(100.0 * (1.0 - math.exp(-raw / 120.0)), 2)


def _evidence_bonus(items: list[Item], cluster_cfg: dict[str, Any]) -> float:
    if any(item.source_tier == 1 and item.source_type in {"official", "wire"} for item in items):
        return float(cluster_cfg.get("evidence_bonus_official", 10.0))
    if any(item.source_tier <= 2 for item in items):
        return float(cluster_cfg.get("evidence_bonus_wire", 6.0))
    return 0.0


SOCIAL_KINDS = {"x_post", "x_trend", "reddit_post", "bluesky_post"}
X_KINDS = {"x_post", "x_trend"}


def _is_social(item: Item) -> bool:
    return item.kind in SOCIAL_KINDS


def _apply_confidence_caps(confidence: float, items: list[Item]) -> float:
    """Anecdotal/social claims cannot exceed 55 confidence on their own."""
    if items and all(_is_social(item) for item in items):
        confidence = min(confidence, 55.0)

    has_official = any(
        item.source_type == "official" and item.source_tier == 1 for item in items
    )
    has_credible_report = any(
        item.source_type in {"wire", "outlet"}
        and item.source_tier <= 2
        and not _is_social(item)
        for item in items
    )
    if has_official and has_credible_report:
        confidence = max(confidence, 90.0)
    return clamp(confidence)


def _apply_trend_caps(trend: float, items: list[Item]) -> float:
    """X-only activity is a weak trend signal, so cap it at 60."""
    if items and all(item.kind in X_KINDS for item in items):
        trend = min(trend, 60.0)
    return clamp(trend)


def score_cluster(
    cluster: Cluster,
    now: datetime,
    scoring: dict[str, Any],
) -> Cluster:
    items = cluster.items
    if not items:
        return cluster

    cluster_cfg = scoring.get("cluster", {})
    half_life = float(scoring.get("freshness_half_life_hours", 12.0))

    source_ids = {item.source_id for item in items}
    source_types = {item.source_type for item in items}
    max_source_score = max(item.source_score for item in items)
    max_freshness = max(
        freshness_score(item.published_at, now, half_life) for item in items
    )
    max_relevance = max(item.relevance_score for item in items)
    max_engagement = max(engagement_score(item.engagement) for item in items)

    confidence = (
        max_source_score
        + float(cluster_cfg.get("confidence_corroboration_step", 6.0))
        * max(0, len(source_ids) - 1)
        + _evidence_bonus(items, cluster_cfg)
    )
    confidence = clamp(confidence)

    volume_base = float(cluster_cfg.get("volume_base", 20.0))
    volume_step = float(cluster_cfg.get("volume_step", 15.0))
    volume = clamp(volume_base + volume_step * max(0, len(items) - 1))

    diversity_base = float(cluster_cfg.get("diversity_base", 20.0))
    diversity_step = float(cluster_cfg.get("diversity_step", 20.0))
    diversity = clamp(diversity_base + diversity_step * max(0, len(source_ids) - 1))

    novelty_hours = float(cluster_cfg.get("novelty_fresh_hours", 6.0))
    age_hours = max(0.0, (now - cluster.first_seen_at).total_seconds() / 3600.0)
    if age_hours <= novelty_hours:
        novelty = 100.0
    elif age_hours <= 24.0:
        novelty = 70.0
    elif age_hours <= 72.0:
        novelty = 40.0
    else:
        novelty = 20.0

    persistence = clamp(
        20.0 + float(cluster_cfg.get("persistence_step", 20.0)) * max(0, cluster.run_count - 1)
    )

    trend = (
        0.30 * volume
        + 0.30 * diversity
        + 0.20 * max_engagement
        + 0.10 * novelty
        + 0.10 * persistence
    )

    confidence = _apply_confidence_caps(confidence, items)
    trend = _apply_trend_caps(trend, items)

    latest = 0.60 * max_freshness + 0.40 * confidence
    priority = (
        0.40 * confidence
        + 0.30 * trend
        + 0.20 * latest
        + 0.10 * max_relevance
    )

    cluster.item_count = len(items)
    cluster.source_count = len(source_ids)
    cluster.source_ids = sorted(source_ids)
    cluster.source_types = sorted(source_types)
    cluster.confidence_score = round(confidence, 2)
    cluster.latest_score = round(clamp(latest), 2)
    cluster.trend_score = round(clamp(trend), 2)
    cluster.priority_score = round(clamp(priority), 2)
    cluster.relevance_score = round(max_relevance, 2)
    cluster.category = (
        "latest+trending"
        if cluster.is_latest and cluster.is_trending
        else "trending"
        if cluster.is_trending
        else "latest"
    )
    cluster.summary = _best_summary(items)
    return cluster


def _best_summary(items: list[Item]) -> str:
    candidates = [item for item in items if usable_summary(item.summary)]
    if not candidates:
        return ""
    # Prefer trustworthy sources, then the most complete summary within that
    # trust band.
    top_score = max(item.source_score for item in candidates)
    trusted = [item for item in candidates if item.source_score >= top_score - 5.0]
    trusted.sort(key=lambda item: (len(item.summary), item.source_score), reverse=True)
    return trusted[0].summary


def apply_cluster_scores(cluster: Cluster) -> None:
    """Copy cluster-level scores onto its items for storage and inspection."""
    for item in cluster.items:
        item.cluster_id = cluster.id
        item.confidence_score = cluster.confidence_score
        item.trend_score = cluster.trend_score
        item.priority_score = cluster.priority_score
        item.relevance_score = max(item.relevance_score, cluster.relevance_score)
        item.is_latest = cluster.is_latest
        item.is_trending = cluster.is_trending


def cluster_tokens(cluster: Cluster) -> set[str]:
    return token_set(f"{cluster.label} {cluster.summary[:200]}")
