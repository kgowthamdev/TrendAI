from __future__ import annotations

from .base import BaseConnector, ConnectorError
from .bluesky import BlueskyConnector
from .gdelt import GDELTConnector
from .manual_json import ManualJsonConnector
from .reddit_arctic import RedditArcticConnector
from .reddit_praw import RedditPrawConnector
from .rss import RSSConnector
from .x_twexapi import TwexAPIConnector
from .x_twscrape import TwscrapeConnector
from .youtube import YouTubeConnector

CONNECTORS: dict[str, type[BaseConnector]] = {
    "rss": RSSConnector,
    "gdelt": GDELTConnector,
    "reddit_arctic": RedditArcticConnector,
    "reddit_praw": RedditPrawConnector,
    "bluesky": BlueskyConnector,
    "x_twscrape": TwscrapeConnector,
    "x_twexapi": TwexAPIConnector,
    "youtube": YouTubeConnector,
    "manual_json": ManualJsonConnector,
}


def get_connector(name: str) -> BaseConnector:
    try:
        connector_cls = CONNECTORS[name]
    except KeyError as exc:
        raise ConnectorError(f"Unknown connector: {name}") from exc
    return connector_cls()
