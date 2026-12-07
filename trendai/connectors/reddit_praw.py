from __future__ import annotations

import os

from ..config import Settings
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import as_int, clean_text, parse_datetime, strip_html, truncate, utcnow
from .base import BaseConnector, ConnectorError


class RedditPrawConnector(BaseConnector):
    """Official Reddit API adapter (read-only) through PRAW.

    Enable this only after Reddit approves API access for the project. It needs
    REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET and a descriptive user agent. Arctic
    Shift remains the default fallback.
    """

    name = "reddit_praw"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        try:
            import praw  # type: ignore
        except Exception as exc:
            raise ConnectorError(
                "praw is not installed. Run: pip install praw"
            ) from exc

        client_id = os.environ.get("REDDIT_CLIENT_ID", "").strip()
        client_secret = os.environ.get("REDDIT_CLIENT_SECRET", "").strip()
        user_agent = os.environ.get(
            "REDDIT_USER_AGENT",
            f"TrendAI/0.1 by /u/{os.environ.get('REDDIT_USERNAME', 'trendai_local')}",
        ).strip()
        if not client_id or not client_secret:
            raise ConnectorError(
                f"{source.id}: REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET are not set"
            )

        subreddits = source.params.get("subreddits") or []
        if not subreddits:
            raise ConnectorError(f"{source.id}: missing params.subreddits")
        limit = as_int(source.params.get("limit_per_subreddit", 15), 15)
        sort = str(source.params.get("sort", "new")).lower()
        if sort not in {"new", "hot", "top", "rising"}:
            sort = "new"

        try:
            reddit = praw.Reddit(
                client_id=client_id,
                client_secret=client_secret,
                user_agent=user_agent,
                check_for_async=False,
            )
            reddit.read_only = True
        except Exception as exc:
            raise ConnectorError(f"{source.id}: PRAW setup failed: {exc}") from exc

        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []
        errors: list[str] = []

        for subreddit_name in subreddits:
            subreddit_name = str(subreddit_name).strip().lstrip("r/")
            if not subreddit_name:
                continue
            try:
                subreddit = reddit.subreddit(subreddit_name)
                listing = getattr(subreddit, sort)
                for post in listing(limit=max(1, limit)):
                    title = clean_text(getattr(post, "title", ""))
                    permalink = clean_text(getattr(post, "permalink", ""))
                    link = (
                        f"https://www.reddit.com{permalink}"
                        if permalink
                        else clean_text(getattr(post, "url", ""))
                    )
                    if not title or not link:
                        continue
                    created = getattr(post, "created_utc", None)
                    items.append(
                        Item(
                            source_id=source.id,
                            source_name=source.name,
                            source_type=source.type,
                            source_tier=source.tier,
                            source_score=overall,
                            title=truncate(title, 300),
                            url=link,
                            published_at=parse_datetime(created) if created else now,
                            fetched_at=now,
                            summary=truncate(
                                strip_html(getattr(post, "selftext", "")), 1200
                            ),
                            author=clean_text(str(getattr(post, "author", "") or "")),
                            external_id=clean_text(getattr(post, "id", "")) or link,
                            language="en",
                            kind="reddit_post",
                            engagement={
                                "upvotes": float(getattr(post, "score", 0) or 0),
                                "comments": float(
                                    getattr(post, "num_comments", 0) or 0
                                ),
                            },
                            tags=list(source.tags) + [f"r/{subreddit_name}"],
                            raw={"subreddit": subreddit_name, "sort": sort},
                        )
                    )
            except Exception as exc:
                errors.append(f"r/{subreddit_name}: {exc}")

        if not items and errors:
            raise ConnectorError(f"{source.id}: PRAW failed: {'; '.join(errors[:3])}")
        return items
