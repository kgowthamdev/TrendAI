from __future__ import annotations

from datetime import datetime, timedelta

from trendai.models import Cluster, Item
from trendai.text import utcnow

NOW = utcnow()


def make_item(
    *,
    item_id: str = "",
    source_id: str = "src",
    source_type: str = "outlet",
    source_tier: int = 2,
    source_score: float = 80.0,
    title: str = "Senate passes budget bill after late-night vote",
    summary: str = "",
    url: str = "https://example.com/story",
    kind: str = "article",
    published_at: datetime | None = None,
    engagement: dict[str, float] | None = None,
    cluster_id: str = "",
) -> Item:
    published = published_at or NOW
    item = Item(
        source_id=source_id,
        source_name=source_id,
        source_type=source_type,
        source_tier=source_tier,
        source_score=source_score,
        title=title,
        url=url,
        summary=summary,
        published_at=published,
        fetched_at=NOW,
        first_seen_at=NOW,
        last_seen_at=NOW,
        kind=kind,
        engagement=engagement or {},
        cluster_id=cluster_id,
    )
    item.id = item_id or f"{source_id}-{published.isoformat()}-{len(title)}"
    item.external_id = item.id
    item.canonical_url = url
    return item


def make_cluster(
    *,
    cluster_id: str = "cl_test",
    items: list[Item] | None = None,
    label: str = "",
    latest_score: float = 70.0,
    trend_score: float = 30.0,
    priority_score: float = 50.0,
    confidence_score: float = 80.0,
    relevance_score: float = 60.0,
) -> Cluster:
    items = items or [make_item()]
    cluster = Cluster(
        id=cluster_id,
        label=label or items[0].title,
        first_seen_at=min(item.published_at for item in items),
        last_seen_at=max(item.published_at for item in items),
        items=items,
    )
    cluster.item_count = len(items)
    cluster.source_count = len({item.source_id for item in items})
    cluster.latest_score = latest_score
    cluster.trend_score = trend_score
    cluster.priority_score = priority_score
    cluster.confidence_score = confidence_score
    cluster.relevance_score = relevance_score
    cluster.category = (
        "latest+trending"
        if latest_score >= 60 and trend_score >= 60
        else "trending"
        if trend_score >= 60
        else "latest"
    )
    return cluster


def cluster_row(cluster: Cluster) -> dict:
    return {
        "id": cluster.id,
        "label": cluster.label,
        "first_seen_at": cluster.first_seen_at.isoformat(),
        "last_seen_at": cluster.last_seen_at.isoformat(),
        "run_count": cluster.run_count,
    }


def hours_ago(hours: float) -> datetime:
    return NOW - timedelta(hours=hours)
