from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from ..config import Settings, resolve_path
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


def _pick(obj: Any, *attrs: str, default: Any = None) -> Any:
    for attr in attrs:
        if isinstance(obj, dict) and attr in obj:
            return obj[attr]
        if hasattr(obj, attr):
            value = getattr(obj, attr)
            if value is not None:
                return value
    return default


def _tweet_to_item(tweet: Any, source: SourceConfig, overall: float) -> Item | None:
    raw = getattr(tweet, "raw", None) or {}
    user = _pick(tweet, "user", default={}) or {}
    username = (
        _pick(user, "username", "screen_name", "screenName")
        or deep_get(raw, "user.screen_name")
        or deep_get(raw, "core.user_results.result.legacy.screen_name")
        or ""
    )
    tweet_id = (
        _pick(tweet, "id", "id_str", "tweet_id")
        or deep_get(raw, "id_str")
        or deep_get(raw, "rest_id")
        or ""
    )
    text = (
        _pick(tweet, "rawContent", "text", "full_text", "content")
        or deep_get(raw, "legacy.full_text")
        or ""
    )
    if not text:
        return None

    created = (
        _pick(tweet, "date", "created_at", "createdAt")
        or deep_get(raw, "created_at")
        or deep_get(raw, "legacy.created_at")
    )
    url = _pick(tweet, "url", default="")
    if not url and username and tweet_id:
        url = f"https://x.com/{username}/status/{tweet_id}"

    likes = _pick(tweet, "likeCount", "favorite_count", "favourites_count", default=0)
    reposts = _pick(tweet, "retweetCount", "retweet_count", default=0)
    replies = _pick(tweet, "replyCount", "reply_count", default=0)
    views = _pick(tweet, "viewCount", "views_count", "views", default=0)

    return Item(
        source_id=source.id,
        source_name=source.name,
        source_type=source.type,
        source_tier=source.tier,
        source_score=overall,
        title=truncate(clean_text(text), 300),
        url=clean_text(url),
        published_at=parse_datetime(created) if created else utcnow(),
        fetched_at=utcnow(),
        summary=truncate(clean_text(text), 1200),
        author=clean_text(username),
        external_id=str(tweet_id) or clean_text(url),
        language="en",
        kind="x_post",
        engagement={
            "likes": as_float(likes),
            "reposts": as_float(reposts),
            "replies": as_float(replies),
            "views": as_float(views),
        },
        tags=list(source.tags),
        raw={"tweet_id": str(tweet_id), "username": username},
    )


def _trend_to_item(trend: Any, source: SourceConfig, overall: float) -> Item | None:
    name = _pick(trend, "name", "trend", "query", default="")
    query = _pick(trend, "query", default=name)
    if not name:
        return None
    tweet_count = _pick(trend, "tweet_count", "tweetCount", "count", default=0)
    url = f"https://x.com/search?q={quote(str(query or name))}"
    return Item(
        source_id=source.id,
        source_name=source.name,
        source_type=source.type,
        source_tier=source.tier,
        source_score=overall,
        title=truncate(clean_text(name), 300),
        url=url,
        published_at=utcnow(),
        fetched_at=utcnow(),
        summary=truncate(clean_text(f"X trend: {name}. Query: {query}"), 1200),
        author="X Trends",
        external_id=clean_text(str(query or name)),
        language="en",
        kind="x_trend",
        engagement={"posts": as_float(tweet_count)},
        tags=list(source.tags) + ["trend"],
        raw={"name": name, "query": query, "tweet_count": tweet_count},
    )


class TwscrapeConnector(BaseConnector):
    name = "x_twscrape"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        try:
            from twscrape import API, gather  # type: ignore
        except Exception as exc:
            raise ConnectorError(
                "twscrape is not installed. Run: pip install twscrape"
            ) from exc

        db_path = source.params.get("db_path") or settings.providers.get("twscrape_db")
        if not db_path:
            raise ConnectorError(f"{source.id}: missing params.db_path")
        db_path = resolve_path(str(db_path))
        if not db_path.exists():
            raise ConnectorError(
                f"{source.id}: twscrape account DB not found at {db_path}. "
                "Create it with twscrape before enabling this source."
            )

        list_ids = [str(value).strip() for value in source.params.get("list_ids", []) if str(value).strip()]
        queries = [str(value).strip() for value in source.params.get("search_queries", []) if str(value).strip()]
        trend_categories = [str(value).strip() for value in source.params.get("trend_categories", []) if str(value).strip()]
        limit = as_int(source.params.get("per_query_limit", 20), 20)
        max_items = as_int(source.params.get("max_items", 80), 80)
        overall = source_overall(source, settings.scoring.get("source_weights"))

        placeholders = [value for value in list_ids if not value.isdigit()]
        if placeholders:
            raise ConnectorError(
                f"{source.id}: list_ids must be numeric X list IDs, got {placeholders}. "
                "Create a private X list and put its numeric ID in config/sources.json."
            )
        if not list_ids and not queries and not trend_categories:
            raise ConnectorError(f"{source.id}: no list_ids, search_queries or trend_categories")

        async def _collect(value: Any) -> list[Any]:
            import inspect

            if inspect.isawaitable(value):
                value = await value
            if hasattr(value, "__aiter__"):
                return list(await gather(value))
            return list(value or [])

        async def _run() -> list[Any]:
            api = API(str(db_path))
            results: list[Any] = []
            for list_id in list_ids:
                results.extend(
                    await _collect(api.list_timeline(list_id=int(list_id), limit=limit))
                )
            for query in queries:
                results.extend(await _collect(api.search(query, limit=limit)))
            for category in trend_categories:
                results.extend(await _collect(api.trends(category, limit=limit)))
            return results

        try:
            raw_items = asyncio.run(_run())
        except Exception as exc:
            raise ConnectorError(f"{source.id}: twscrape failed: {exc}") from exc

        items: list[Item] = []
        for raw in raw_items:
            if raw is None:
                continue
            if _pick(raw, "name", "trend", "query") and not _pick(raw, "rawContent", "text", "content"):
                item = _trend_to_item(raw, source, overall)
            else:
                item = _tweet_to_item(raw, source, overall)
            if item:
                items.append(item)
            if len(items) >= max_items:
                break
        return items
