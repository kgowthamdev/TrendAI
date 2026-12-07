from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .models import Cluster, Item
from .text import iso, parse_datetime, stable_id, utcnow


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_name TEXT,
    source_type TEXT,
    source_tier INTEGER,
    source_score REAL,
    external_id TEXT,
    url TEXT,
    canonical_url TEXT,
    title TEXT,
    summary TEXT,
    author TEXT,
    published_at TEXT,
    fetched_at TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT,
    language TEXT,
    kind TEXT,
    engagement_json TEXT,
    tags_json TEXT,
    raw_json TEXT,
    cluster_id TEXT,
    freshness_score REAL,
    confidence_score REAL,
    trend_score REAL,
    priority_score REAL,
    relevance_score REAL,
    is_latest INTEGER,
    is_trending INTEGER
);

CREATE INDEX IF NOT EXISTS idx_items_cluster ON items(cluster_id);
CREATE INDEX IF NOT EXISTS idx_items_source ON items(source_id);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at);
CREATE INDEX IF NOT EXISTS idx_items_last_seen ON items(last_seen_at);

CREATE TABLE IF NOT EXISTS clusters (
    id TEXT PRIMARY KEY,
    label TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT,
    run_count INTEGER,
    item_count INTEGER,
    source_count INTEGER,
    source_ids_json TEXT,
    source_types_json TEXT,
    latest_score REAL,
    trend_score REAL,
    confidence_score REAL,
    priority_score REAL,
    relevance_score REAL,
    category TEXT,
    summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_clusters_last_seen ON clusters(last_seen_at);
CREATE INDEX IF NOT EXISTS idx_clusters_priority ON clusters(priority_score);

CREATE TABLE IF NOT EXISTS digest_items (
    digest_date TEXT NOT NULL,
    cluster_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    category TEXT,
    priority_score REAL,
    PRIMARY KEY (digest_date, cluster_id)
);

CREATE TABLE IF NOT EXISTS source_health (
    source_id TEXT PRIMARY KEY,
    source_name TEXT,
    last_run_at TEXT,
    last_success_at TEXT,
    consecutive_failures INTEGER DEFAULT 0,
    last_error TEXT,
    items_last_run INTEGER DEFAULT 0,
    latency_ms REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS provider_usage (
    provider TEXT NOT NULL,
    usage_date TEXT NOT NULL,
    runs INTEGER DEFAULT 0,
    items INTEGER DEFAULT 0,
    PRIMARY KEY (provider, usage_date)
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    started_at TEXT,
    finished_at TEXT,
    stats_json TEXT
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------
    # Items
    # ------------------------------------------------------------------
    def upsert_items(self, items: Iterable[Item]) -> int:
        rows = [self._item_to_row(item) for item in items]
        if not rows:
            return 0
        sql = """
        INSERT INTO items (
            id, source_id, source_name, source_type, source_tier, source_score,
            external_id, url, canonical_url, title, summary, author,
            published_at, fetched_at, first_seen_at, last_seen_at, language, kind,
            engagement_json, tags_json, raw_json, cluster_id,
            freshness_score, confidence_score, trend_score, priority_score,
            relevance_score, is_latest, is_trending
        ) VALUES (
            :id, :source_id, :source_name, :source_type, :source_tier, :source_score,
            :external_id, :url, :canonical_url, :title, :summary, :author,
            :published_at, :fetched_at, :first_seen_at, :last_seen_at, :language, :kind,
            :engagement_json, :tags_json, :raw_json, :cluster_id,
            :freshness_score, :confidence_score, :trend_score, :priority_score,
            :relevance_score, :is_latest, :is_trending
        )
        ON CONFLICT(id) DO UPDATE SET
            source_score=excluded.source_score,
            url=excluded.url,
            canonical_url=excluded.canonical_url,
            title=excluded.title,
            summary=excluded.summary,
            author=excluded.author,
            published_at=excluded.published_at,
            last_seen_at=excluded.last_seen_at,
            language=excluded.language,
            kind=excluded.kind,
            engagement_json=excluded.engagement_json,
            tags_json=excluded.tags_json,
            raw_json=excluded.raw_json,
            cluster_id=excluded.cluster_id,
            freshness_score=excluded.freshness_score,
            confidence_score=excluded.confidence_score,
            trend_score=excluded.trend_score,
            priority_score=excluded.priority_score,
            relevance_score=excluded.relevance_score,
            is_latest=excluded.is_latest,
            is_trending=excluded.is_trending
        """
        self.conn.executemany(sql, rows)
        self.conn.commit()
        return len(rows)

    def get_items_since(self, hours: int = 72) -> list[Item]:
        cutoff = iso(utcnow() - timedelta(hours=hours))
        cur = self.conn.execute(
            """
            SELECT * FROM items
            WHERE COALESCE(last_seen_at, published_at, fetched_at) >= ?
            ORDER BY published_at DESC
            """,
            (cutoff,),
        )
        return [self._row_to_item(row) for row in cur.fetchall()]

    def get_items_for_clusters(self, cluster_ids: Iterable[str]) -> list[Item]:
        ids = list(cluster_ids)
        if not ids:
            return []
        placeholders = ",".join("?" for _ in ids)
        cur = self.conn.execute(
            f"SELECT * FROM items WHERE cluster_id IN ({placeholders}) ORDER BY published_at DESC",
            ids,
        )
        return [self._row_to_item(row) for row in cur.fetchall()]

    def _item_to_row(self, item: Item) -> dict[str, Any]:
        return {
            "id": item.id,
            "source_id": item.source_id,
            "source_name": item.source_name,
            "source_type": item.source_type,
            "source_tier": item.source_tier,
            "source_score": item.source_score,
            "external_id": item.external_id,
            "url": item.url,
            "canonical_url": item.canonical_url,
            "title": item.title,
            "summary": item.summary,
            "author": item.author,
            "published_at": iso(item.published_at),
            "fetched_at": iso(item.fetched_at),
            "first_seen_at": iso(item.first_seen_at),
            "last_seen_at": iso(item.last_seen_at),
            "language": item.language,
            "kind": item.kind,
            "engagement_json": json.dumps(item.engagement, ensure_ascii=False),
            "tags_json": json.dumps(item.tags, ensure_ascii=False),
            "raw_json": json.dumps(item.raw, ensure_ascii=False),
            "cluster_id": item.cluster_id,
            "freshness_score": item.freshness_score,
            "confidence_score": item.confidence_score,
            "trend_score": item.trend_score,
            "priority_score": item.priority_score,
            "relevance_score": item.relevance_score,
            "is_latest": int(item.is_latest),
            "is_trending": int(item.is_trending),
        }

    def _row_to_item(self, row: sqlite3.Row) -> Item:
        return Item(
            id=row["id"],
            source_id=row["source_id"],
            source_name=row["source_name"] or "",
            source_type=row["source_type"] or "",
            source_tier=int(row["source_tier"] or 3),
            source_score=float(row["source_score"] or 0),
            external_id=row["external_id"] or "",
            url=row["url"] or "",
            canonical_url=row["canonical_url"] or "",
            title=row["title"] or "",
            summary=row["summary"] or "",
            author=row["author"] or "",
            published_at=parse_datetime(row["published_at"]),
            fetched_at=parse_datetime(row["fetched_at"]),
            first_seen_at=parse_datetime(row["first_seen_at"]),
            last_seen_at=parse_datetime(row["last_seen_at"]),
            language=row["language"] or "en",
            kind=row["kind"] or "article",
            engagement=json.loads(row["engagement_json"] or "{}"),
            tags=json.loads(row["tags_json"] or "[]"),
            raw=json.loads(row["raw_json"] or "{}"),
            cluster_id=row["cluster_id"] or "",
            freshness_score=float(row["freshness_score"] or 0),
            confidence_score=float(row["confidence_score"] or 0),
            trend_score=float(row["trend_score"] or 0),
            priority_score=float(row["priority_score"] or 0),
            relevance_score=float(row["relevance_score"] or 0),
            is_latest=bool(row["is_latest"]),
            is_trending=bool(row["is_trending"]),
        )

    # ------------------------------------------------------------------
    # Clusters
    # ------------------------------------------------------------------
    def upsert_clusters(self, clusters: Iterable[Cluster]) -> int:
        rows = [self._cluster_to_row(cluster) for cluster in clusters]
        if not rows:
            return 0
        sql = """
        INSERT INTO clusters (
            id, label, first_seen_at, last_seen_at, run_count,
            item_count, source_count, source_ids_json, source_types_json,
            latest_score, trend_score, confidence_score, priority_score,
            relevance_score, category, summary
        ) VALUES (
            :id, :label, :first_seen_at, :last_seen_at, :run_count,
            :item_count, :source_count, :source_ids_json, :source_types_json,
            :latest_score, :trend_score, :confidence_score, :priority_score,
            :relevance_score, :category, :summary
        )
        ON CONFLICT(id) DO UPDATE SET
            label=excluded.label,
            last_seen_at=excluded.last_seen_at,
            run_count=excluded.run_count,
            item_count=excluded.item_count,
            source_count=excluded.source_count,
            source_ids_json=excluded.source_ids_json,
            source_types_json=excluded.source_types_json,
            latest_score=excluded.latest_score,
            trend_score=excluded.trend_score,
            confidence_score=excluded.confidence_score,
            priority_score=excluded.priority_score,
            relevance_score=excluded.relevance_score,
            category=excluded.category,
            summary=excluded.summary
        """
        self.conn.executemany(sql, rows)
        self.conn.commit()
        return len(rows)

    def get_clusters_since(self, hours: int = 24) -> list[dict[str, Any]]:
        cutoff = iso(utcnow() - timedelta(hours=hours))
        cur = self.conn.execute(
            """
            SELECT * FROM clusters
            WHERE last_seen_at >= ?
            ORDER BY priority_score DESC
            """,
            (cutoff,),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_clusters_with_items(self, hours: int = 24) -> list[Cluster]:
        cluster_rows = self.get_clusters_since(hours=hours)
        if not cluster_rows:
            return []
        cluster_ids = [row["id"] for row in cluster_rows]
        items = self.get_items_for_clusters(cluster_ids)
        by_cluster: dict[str, list[Item]] = defaultdict(list)
        for item in items:
            by_cluster[item.cluster_id].append(item)

        clusters: list[Cluster] = []
        for row in cluster_rows:
            cluster = Cluster(
                id=row["id"],
                label=row["label"] or "",
                first_seen_at=parse_datetime(row["first_seen_at"]),
                last_seen_at=parse_datetime(row["last_seen_at"]),
                run_count=int(row["run_count"] or 1),
                item_count=int(row["item_count"] or 0),
                source_count=int(row["source_count"] or 0),
                source_ids=json.loads(row["source_ids_json"] or "[]"),
                source_types=json.loads(row["source_types_json"] or "[]"),
                latest_score=float(row["latest_score"] or 0),
                trend_score=float(row["trend_score"] or 0),
                confidence_score=float(row["confidence_score"] or 0),
                priority_score=float(row["priority_score"] or 0),
                relevance_score=float(row["relevance_score"] or 0),
                category=row["category"] or "latest",
                summary=row["summary"] or "",
                items=sorted(by_cluster.get(row["id"], []), key=lambda item: item.published_at, reverse=True),
            )
            if cluster.items:
                clusters.append(cluster)
        return clusters

    def _cluster_to_row(self, cluster: Cluster) -> dict[str, Any]:
        return {
            "id": cluster.id,
            "label": cluster.label,
            "first_seen_at": iso(cluster.first_seen_at),
            "last_seen_at": iso(cluster.last_seen_at),
            "run_count": cluster.run_count,
            "item_count": cluster.item_count,
            "source_count": cluster.source_count,
            "source_ids_json": json.dumps(cluster.source_ids, ensure_ascii=False),
            "source_types_json": json.dumps(cluster.source_types, ensure_ascii=False),
            "latest_score": cluster.latest_score,
            "trend_score": cluster.trend_score,
            "confidence_score": cluster.confidence_score,
            "priority_score": cluster.priority_score,
            "relevance_score": cluster.relevance_score,
            "category": cluster.category,
            "summary": cluster.summary,
        }

    # ------------------------------------------------------------------
    # Digest, health, runs
    # ------------------------------------------------------------------
    def save_digest(self, digest_date: str, clusters: Iterable[Cluster]) -> None:
        self.conn.execute("DELETE FROM digest_items WHERE digest_date = ?", (digest_date,))
        rows = []
        for rank, cluster in enumerate(clusters, start=1):
            rows.append(
                (
                    digest_date,
                    cluster.id,
                    rank,
                    cluster.category,
                    cluster.priority_score,
                )
            )
        self.conn.executemany(
            """
            INSERT INTO digest_items (digest_date, cluster_id, rank, category, priority_score)
            VALUES (?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()

    def record_health(
        self,
        source_id: str,
        source_name: str,
        *,
        success: bool,
        items_count: int,
        latency_ms: float,
        error: str = "",
    ) -> None:
        now = iso(utcnow())
        cur = self.conn.execute(
            "SELECT consecutive_failures FROM source_health WHERE source_id = ?",
            (source_id,),
        )
        row = cur.fetchone()
        failures = int(row["consecutive_failures"] or 0) if row else 0
        failures = 0 if success else failures + 1
        self.conn.execute(
            """
            INSERT INTO source_health (
                source_id, source_name, last_run_at, last_success_at,
                consecutive_failures, last_error, items_last_run, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
                source_name=excluded.source_name,
                last_run_at=excluded.last_run_at,
                last_success_at=COALESCE(excluded.last_success_at, source_health.last_success_at),
                consecutive_failures=excluded.consecutive_failures,
                last_error=excluded.last_error,
                items_last_run=excluded.items_last_run,
                latency_ms=excluded.latency_ms
            """,
            (
                source_id,
                source_name,
                now,
                now if success else None,
                failures,
                error[:1000],
                items_count,
                round(latency_ms, 2),
            ),
        )
        self.conn.commit()

    def get_source_health(self) -> list[dict[str, Any]]:
        cur = self.conn.execute(
            "SELECT * FROM source_health ORDER BY source_id"
        )
        return [dict(row) for row in cur.fetchall()]

    def get_source_health_map(self) -> dict[str, dict[str, Any]]:
        return {row["source_id"]: row for row in self.get_source_health()}

    def get_provider_usage(self, provider: str, usage_date: str) -> dict[str, int]:
        cur = self.conn.execute(
            "SELECT runs, items FROM provider_usage WHERE provider = ? AND usage_date = ?",
            (provider, usage_date),
        )
        row = cur.fetchone()
        if not row:
            return {"runs": 0, "items": 0}
        return {"runs": int(row["runs"] or 0), "items": int(row["items"] or 0)}

    def add_provider_usage(
        self,
        provider: str,
        usage_date: str,
        *,
        runs: int = 0,
        items: int = 0,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO provider_usage (provider, usage_date, runs, items)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(provider, usage_date) DO UPDATE SET
                runs = provider_usage.runs + excluded.runs,
                items = provider_usage.items + excluded.items
            """,
            (provider, usage_date, runs, items),
        )
        self.conn.commit()

    def get_provider_usage_all(self, usage_date: str) -> list[dict[str, Any]]:
        cur = self.conn.execute(
            "SELECT * FROM provider_usage WHERE usage_date = ? ORDER BY provider",
            (usage_date,),
        )
        return [dict(row) for row in cur.fetchall()]

    def record_run(self, started_at: datetime, finished_at: datetime, stats: dict[str, Any]) -> str:
        run_id = f"run_{stable_id(iso(started_at), iso(finished_at))}"
        self.conn.execute(
            "INSERT OR REPLACE INTO runs (id, started_at, finished_at, stats_json) VALUES (?, ?, ?, ?)",
            (run_id, iso(started_at), iso(finished_at), json.dumps(stats, ensure_ascii=False)),
        )
        self.conn.commit()
        return run_id

    def stats(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for table in ("items", "clusters", "digest_items", "runs", "source_health", "provider_usage"):
            cur = self.conn.execute(f"SELECT COUNT(*) AS n FROM {table}")
            result[table] = int(cur.fetchone()["n"])
        cur = self.conn.execute(
            "SELECT MAX(published_at) AS latest_published, MAX(last_seen_at) AS latest_seen FROM items"
        )
        row = cur.fetchone()
        result["latest_published_at"] = row["latest_published"]
        result["latest_seen_at"] = row["latest_seen"]
        return result
