from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

from ..config import Settings
from ..http import HttpClient
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import as_int, clean_text, parse_datetime, truncate, utcnow
from .base import BaseConnector, ConnectorError


class GDELTConnector(BaseConnector):
    name = "gdelt"

    BASE = "https://api.gdeltproject.org/api/v2/doc/doc"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        queries = source.params.get("queries") or [source.params.get("query", "politics")]
        max_items = as_int(source.params.get("max_items_per_query", 8), 8)
        timespan = str(source.params.get("timespan", "1d"))
        sort = str(source.params.get("sort", "hybridrel"))
        client = HttpClient(settings.user_agent, timeout=settings.request_timeout_seconds)
        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []
        errors: list[str] = []

        for query in queries:
            query = str(query).strip()
            if not query:
                continue
            params = {
                "query": query,
                "mode": "artlist",
                "maxrecords": max_items,
                "format": "json",
                "timespan": timespan,
                "sort": sort,
            }
            url = f"{self.BASE}?{urlencode(params)}"
            try:
                data = client.get_json(url)
            except Exception as exc:
                errors.append(f"{query}: {exc}")
                continue

            articles = data.get("articles", []) if isinstance(data, dict) else []
            for article in articles[:max_items]:
                if not isinstance(article, dict):
                    continue
                title = clean_text(article.get("title"))
                link = clean_text(article.get("url"))
                if not title or not link:
                    continue
                published_at = parse_datetime(article.get("seendate") or article.get("date"))
                domain = clean_text(article.get("domain"))
                items.append(
                    Item(
                        source_id=source.id,
                        source_name=source.name,
                        source_type=source.type,
                        source_tier=source.tier,
                        source_score=overall,
                        title=truncate(title, 300),
                        url=link,
                        published_at=published_at,
                        fetched_at=now,
                        summary="",
                        author=domain,
                        external_id=link,
                        language=clean_text(article.get("language")) or "en",
                        kind="article",
                        tags=list(source.tags),
                        raw={
                            "query": query,
                            "domain": domain,
                            "sourcecountry": article.get("sourcecountry"),
                        },
                    )
                )

        if not items and errors:
            raise ConnectorError(f"{source.id}: GDELT failed: {'; '.join(errors[:3])}")
        return items
