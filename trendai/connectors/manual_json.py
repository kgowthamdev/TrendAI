from __future__ import annotations

from typing import Any

from ..config import Settings, resolve_path
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import parse_datetime, truncate, utcnow
from .base import BaseConnector, ConnectorError


class ManualJsonConnector(BaseConnector):
    """Read manually added links from a local JSON file.

    Useful as a zero-risk fallback for X or any source that temporarily fails.
    The file must contain a list of objects with at least title and url.
    """

    name = "manual_json"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        import json

        path_value = source.params.get("path")
        if not path_value:
            raise ConnectorError(f"{source.id}: missing params.path")
        path = resolve_path(str(path_value))
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("items", [])
        if not isinstance(data, list):
            raise ConnectorError(f"{source.id}: manual JSON must be a list or {{'items': []}}")

        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []
        for entry in data:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            url = str(entry.get("url") or "").strip()
            if not title or not url:
                continue
            items.append(
                Item(
                    source_id=source.id,
                    source_name=source.name,
                    source_type=source.type,
                    source_tier=source.tier,
                    source_score=overall,
                    title=truncate(title, 300),
                    url=url,
                    published_at=parse_datetime(entry.get("published_at")),
                    fetched_at=now,
                    summary=truncate(entry.get("summary", ""), 1200),
                    author=str(entry.get("author") or ""),
                    external_id=str(entry.get("id") or url),
                    language=str(entry.get("language") or "en"),
                    kind=str(entry.get("kind") or "manual"),
                    engagement=dict(entry.get("engagement") or {}),
                    tags=list(source.tags),
                    raw={"manual": True},
                )
            )
        return items
