from __future__ import annotations

import time
from urllib.error import HTTPError
from urllib.parse import urlencode

from ..config import Settings
from ..http import HttpClient
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import as_int, clean_text, first_present, parse_datetime, strip_html, truncate, utcnow
from .base import BaseConnector, ConnectorError


class RedditArcticConnector(BaseConnector):
    name = "reddit_arctic"

    BASE = "https://arctic-shift.photon-reddit.com/api"

    @staticmethod
    def _get_json(client: HttpClient, url: str):
        # Arctic Shift occasionally returns a transient 422 under load even for
        # a valid query. Retry it a couple of times before treating it as real.
        for attempt in range(3):
            try:
                return client.get_json(url)
            except HTTPError as exc:
                if exc.code != 422 or attempt == 2:
                    raise
                time.sleep(2.0 * (attempt + 1))
        raise RuntimeError("unreachable")

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        subreddits = source.params.get("subreddits") or []
        if not subreddits:
            raise ConnectorError(f"{source.id}: missing params.subreddits")
        limit = as_int(source.params.get("limit_per_subreddit", 15), 15)
        sort = str(source.params.get("sort", "desc"))
        client = HttpClient(settings.user_agent, timeout=settings.request_timeout_seconds)
        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []
        errors: list[str] = []

        for subreddit in subreddits:
            subreddit = str(subreddit).strip().lstrip("r/")
            if not subreddit:
                continue
            params = {
                "subreddit": subreddit,
                "limit": min(max(limit, 1), 100),
                "sort": sort,
            }
            url = f"{self.BASE}/posts/search?{urlencode(params)}"
            try:
                data = self._get_json(client, url)
            except Exception as exc:
                errors.append(f"r/{subreddit}: {exc}")
                continue

            posts = data.get("data", []) if isinstance(data, dict) else []
            if not isinstance(posts, list):
                continue
            for post in posts[:limit]:
                if not isinstance(post, dict):
                    continue
                title = clean_text(post.get("title"))
                permalink = clean_text(post.get("permalink"))
                link = f"https://www.reddit.com{permalink}" if permalink else clean_text(post.get("url"))
                if not title or not link:
                    continue
                created = first_present(post, "created_utc", "created", "createdAt")
                published_at = parse_datetime(created) if created else now
                selftext = strip_html(post.get("selftext") or "")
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
                        summary=truncate(selftext, 1200),
                        author=clean_text(post.get("author")),
                        external_id=clean_text(post.get("id")) or link,
                        language="en",
                        kind="reddit_post",
                        engagement={
                            "upvotes": float(post.get("score") or 0),
                            "comments": float(post.get("num_comments") or 0),
                        },
                        tags=list(source.tags) + [f"r/{subreddit}"],
                        raw={"subreddit": subreddit, "permalink": permalink},
                    )
                )

        if not items and errors:
            raise ConnectorError(f"{source.id}: Arctic Shift failed: {'; '.join(errors[:3])}")
        return items
