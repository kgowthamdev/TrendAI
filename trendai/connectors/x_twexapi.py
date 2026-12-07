from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

from ..config import Settings
from ..http import HttpClient
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import (
    as_float,
    as_int,
    clean_text,
    deep_get,
    first_present,
    parse_datetime,
    truncate,
    utcnow,
)
from .base import BaseConnector, ConnectorError


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("tweets", "data", "results", "items", "posts"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = _extract_items(value)
            if nested:
                return nested
    return []


def _first(mapping: Any, *keys: str, default: Any = None) -> Any:
    return first_present(mapping, *keys, default=default)


class TwexAPIConnector(BaseConnector):
    name = "x_twexapi"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        key_env = str(source.params.get("api_key_env") or settings.providers.get("twexapi_key_env", "TWEXAPI_API_KEY"))
        api_key = os.environ.get(key_env, "").strip()
        if not api_key:
            raise ConnectorError(f"{source.id}: {key_env} is not set")

        base_url = str(source.params.get("base_url", "https://api.twexapi.io")).rstrip("/")
        queries = [str(value).strip() for value in source.params.get("search_queries", []) if str(value).strip()]
        limit = as_int(source.params.get("per_query_limit", 20), 20)
        max_items = as_int(source.params.get("max_items", 80), 80)
        sort_by = str(source.params.get("sort_by", "Latest"))
        trend_country = str(source.params.get("trend_country", "")).strip()
        overall = source_overall(source, settings.scoring.get("source_weights"))
        client = HttpClient(settings.user_agent, timeout=settings.request_timeout_seconds)
        headers = {"Authorization": f"Bearer {api_key}"}
        now = utcnow()
        items: list[Item] = []
        errors: list[str] = []

        for query in queries:
            body = {
                "searchTerms": [query],
                "maxItems": limit,
                "sortBy": sort_by,
            }
            try:
                payload = client.post_json(
                    f"{base_url}/twitter/advanced_search/page",
                    body,
                    headers=headers,
                )
            except Exception as exc:
                errors.append(f"{query}: {exc}")
                continue
            for tweet in _extract_items(payload)[:limit]:
                item = self._tweet_to_item(tweet, source, overall, now)
                if item:
                    items.append(item)
            if len(items) >= max_items:
                break

        if trend_country and len(items) < max_items:
            try:
                payload = client.get_json(
                    f"{base_url}/twitter/global-trending/tweets?country={quote(trend_country)}",
                    headers=headers,
                )
                for tweet in _extract_items(payload)[: max_items - len(items)]:
                    item = self._tweet_to_item(tweet, source, overall, now, kind="x_trend")
                    if item:
                        item.tags.append("trend")
                        items.append(item)
            except Exception as exc:
                errors.append(f"trends: {exc}")

        if not items and errors:
            raise ConnectorError(f"{source.id}: TwexAPI failed: {'; '.join(errors[:3])}")
        return items[:max_items]

    def _tweet_to_item(
        self,
        tweet: dict[str, Any],
        source: SourceConfig,
        overall: float,
        now: Any,
        kind: str = "x_post",
    ) -> Item | None:
        text = clean_text(
            _first(tweet, "text", "full_text", "content", "tweet_text", default="")
        )
        if not text:
            return None
        user = tweet.get("user") if isinstance(tweet.get("user"), dict) else {}
        author = clean_text(
            _first(tweet, "author", "username", "screen_name", default="")
            or _first(user, "screen_name", "username", "name", default="")
        )
        tweet_id = str(
            _first(tweet, "tweet_id", "id", "id_str", default="")
        )
        created = _first(tweet, "created_at", "createdAt", "date", "tweet_created_at")
        url = clean_text(_first(tweet, "url", "tweet_url", default=""))
        if not url:
            if author and tweet_id:
                url = f"https://x.com/{author}/status/{tweet_id}"
            else:
                url = f"https://x.com/search?q={quote(text[:80])}"

        return Item(
            source_id=source.id,
            source_name=source.name,
            source_type=source.type,
            source_tier=source.tier,
            source_score=overall,
            title=truncate(text, 300),
            url=url,
            published_at=parse_datetime(created) if created else now,
            fetched_at=now,
            summary=truncate(text, 1200),
            author=author,
            external_id=tweet_id or url,
            language=clean_text(_first(tweet, "lang", "language", default="en")) or "en",
            kind=kind,
            engagement={
                "likes": as_float(_first(tweet, "favorite_count", "like_count", "likes", default=0)),
                "reposts": as_float(_first(tweet, "retweet_count", "repost_count", "reposts", default=0)),
                "replies": as_float(_first(tweet, "reply_count", "replies", default=0)),
                "views": as_float(_first(tweet, "view_count", "views", default=0)),
            },
            tags=list(source.tags) + (["trend"] if kind == "x_trend" else []),
            raw={"tweet_id": tweet_id, "author": author},
        )
