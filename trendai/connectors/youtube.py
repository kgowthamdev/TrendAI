from __future__ import annotations

from dataclasses import replace

from ..config import Settings
from ..models import Item, SourceConfig
from .base import BaseConnector, ConnectorError
from .rss import RSSConnector

CHANNEL_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"


class YouTubeConnector(BaseConnector):
    """Read public YouTube uploads through the channel RSS feeds.

    This needs no API key and is enough to detect that a monitored channel has
    published a new video. Video stats/comments would require the YouTube Data
    API and are intentionally left out of the source layer.
    """

    name = "youtube"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        channel_ids = [
            str(value).strip()
            for value in source.params.get("channel_ids", [])
            if str(value).strip()
        ]
        if not channel_ids:
            raise ConnectorError(f"{source.id}: missing params.channel_ids")

        max_items = int(source.params.get("max_items_per_channel", 5))
        rss = RSSConnector()
        items: list[Item] = []
        errors: list[str] = []

        for channel_id in channel_ids:
            feed_source = replace(
                source,
                params={
                    **source.params,
                    "url": CHANNEL_FEED.format(channel_id=channel_id),
                    "max_items": max_items,
                    "item_kind": "video",
                },
            )
            try:
                channel_items = rss.fetch(feed_source, settings)
            except Exception as exc:
                errors.append(f"{channel_id}: {exc}")
                continue
            for item in channel_items:
                item.tags = list(item.tags) + [f"youtube:{channel_id}"]
                items.append(item)

        if not items and errors:
            raise ConnectorError(f"{source.id}: YouTube feeds failed: {'; '.join(errors[:3])}")
        return items
