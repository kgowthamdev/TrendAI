from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .text import utcnow


@dataclass
class SourceConfig:
    id: str
    name: str
    connector: str
    enabled: bool = True
    type: str = "outlet"
    tier: int = 3
    trust: float = 50.0
    freshness: float = 50.0
    operational: float = 50.0
    coverage: float = 50.0
    independence: float = 50.0
    min_interval_minutes: int = 0
    tags: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)

    def label(self) -> str:
        return f"{self.name} [{self.type}/T{self.tier}]"


@dataclass
class Item:
    source_id: str
    source_name: str
    source_type: str
    source_tier: int
    source_score: float
    title: str
    url: str
    published_at: datetime = field(default_factory=utcnow)
    fetched_at: datetime = field(default_factory=utcnow)
    summary: str = ""
    author: str = ""
    external_id: str = ""
    language: str = "en"
    kind: str = "article"
    engagement: dict[str, float] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    id: str = ""
    canonical_url: str = ""
    cluster_id: str = ""
    first_seen_at: datetime = field(default_factory=utcnow)
    last_seen_at: datetime = field(default_factory=utcnow)

    freshness_score: float = 0.0
    confidence_score: float = 0.0
    trend_score: float = 0.0
    priority_score: float = 0.0
    relevance_score: float = 0.0
    is_latest: bool = False
    is_trending: bool = False


@dataclass
class Cluster:
    id: str
    label: str
    first_seen_at: datetime
    last_seen_at: datetime
    run_count: int = 1
    items: list[Item] = field(default_factory=list)

    item_count: int = 0
    source_count: int = 0
    source_ids: list[str] = field(default_factory=list)
    source_types: list[str] = field(default_factory=list)
    latest_score: float = 0.0
    trend_score: float = 0.0
    confidence_score: float = 0.0
    priority_score: float = 0.0
    relevance_score: float = 0.0
    category: str = "latest"
    summary: str = ""

    @property
    def is_latest(self) -> bool:
        return self.latest_score >= 60.0

    @property
    def is_trending(self) -> bool:
        return self.trend_score >= 60.0
