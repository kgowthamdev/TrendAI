from __future__ import annotations

from urllib.parse import urlencode

from ..config import Settings
from ..http import HttpClient
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import as_int, clean_text, first_present, parse_datetime, truncate, utcnow
from .base import BaseConnector, ConnectorError


class BlueskyConnector(BaseConnector):
    name = "bluesky"

    BASE = "https://public.api.bsky.app/xrpc"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        actors = source.params.get("actors") or []
        if not actors:
            raise ConnectorError(f"{source.id}: missing params.actors")
        limit = as_int(source.params.get("limit_per_actor", 10), 10)
        client = HttpClient(settings.user_agent, timeout=settings.request_timeout_seconds)
        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []
        errors: list[str] = []

        for actor in actors:
            actor = str(actor).strip().lstrip("@")
            if not actor:
                continue
            params = {"actor": actor, "limit": min(max(limit, 1), 50)}
            url = f"{self.BASE}/app.bsky.feed.getAuthorFeed?{urlencode(params)}"
            try:
                data = client.get_json(url)
            except Exception as exc:
                errors.append(f"{actor}: {exc}")
                continue

            feed = data.get("feed", []) if isinstance(data, dict) else []
            for entry in feed[:limit]:
                post = entry.get("post", {}) if isinstance(entry, dict) else {}
                if not isinstance(post, dict):
                    continue
                record = post.get("record", {}) if isinstance(post.get("record"), dict) else {}
                uri = clean_text(post.get("uri"))
                text = clean_text(record.get("text"))
                if not uri or not text:
                    continue
                handle = clean_text((post.get("author") or {}).get("handle") if isinstance(post.get("author"), dict) else "")
                rkey = uri.rsplit("/", 1)[-1]
                web_url = f"https://bsky.app/profile/{handle or actor}/post/{rkey}" if rkey else ""
                created = first_present(record, "createdAt", "created_at", "indexedAt")
                items.append(
                    Item(
                        source_id=source.id,
                        source_name=source.name,
                        source_type=source.type,
                        source_tier=source.tier,
                        source_score=overall,
                        title=truncate(text, 300),
                        url=web_url,
                        published_at=parse_datetime(created) if created else now,
                        fetched_at=now,
                        summary=truncate(text, 1200),
                        author=handle or actor,
                        external_id=uri,
                        language=clean_text(record.get("langs", ["en"])[0] if record.get("langs") else "en"),
                        kind="bluesky_post",
                        engagement={
                            "likes": float(post.get("likeCount") or 0),
                            "reposts": float(post.get("repostCount") or 0),
                            "replies": float(post.get("replyCount") or 0),
                        },
                        tags=list(source.tags),
                        raw={"actor": actor, "uri": uri},
                    )
                )

        if not items and errors:
            raise ConnectorError(f"{source.id}: Bluesky failed: {'; '.join(errors[:3])}")
        return items
