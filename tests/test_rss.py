from __future__ import annotations

import pytest

from trendai.config import Settings
from trendai.connectors import rss as rss_module
from trendai.connectors.base import ConnectorError
from trendai.models import SourceConfig

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
  <channel>
    <title>Example Politics</title>
    <item>
      <title>Senate passes budget bill</title>
      <link>https://example.com/story-one?utm_source=rss</link>
      <guid>story-1</guid>
      <pubDate>Sat, 06 Dec 2026 10:30:00 GMT</pubDate>
      <description><![CDATA[<p>The <b>Senate</b> passed the bill.</p>]]></description>
      <media:thumbnail url="https://example.com/one.jpg" />
    </item>
    <item>
      <title>Court hears election case</title>
      <link>https://example.com/story-two</link>
      <guid>story-2</guid>
      <pubDate>Sat, 06 Dec 2026 09:00:00 GMT</pubDate>
      <description>Justices heard arguments.</description>
    </item>
  </channel>
</rss>
"""


class FakeClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def get_text(self, url: str) -> str:
        return FEED


def test_rss_connector_parses_items(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rss_module, "HttpClient", FakeClient)
    source = SourceConfig(
        id="feed",
        name="Feed",
        connector="rss",
        type="outlet",
        tier=2,
        trust=80,
        params={"url": "https://example.com/feed.xml", "max_items": 5},
    )
    items = rss_module.RSSConnector().fetch(source, Settings.from_dict({}))
    assert len(items) == 2
    assert items[0].title == "Senate passes budget bill"
    assert items[0].url == "https://example.com/story-one?utm_source=rss"
    assert items[0].summary == "The Senate passed the bill."
    assert items[0].external_id == "story-1"
    assert items[0].raw.get("image") == "https://example.com/one.jpg"
    assert items[0].source_score > 0


def test_rss_connector_rejects_invalid_xml(monkeypatch: pytest.MonkeyPatch) -> None:
    class BadClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def get_text(self, url: str) -> str:
            return "<not-xml"

    monkeypatch.setattr(rss_module, "HttpClient", BadClient)
    source = SourceConfig(
        id="bad",
        name="Bad",
        connector="rss",
        params={"url": "https://example.com/feed.xml"},
    )
    with pytest.raises(ConnectorError):
        rss_module.RSSConnector().fetch(source, Settings.from_dict({}))


def test_rss_connector_requires_url() -> None:
    source = SourceConfig(id="nourl", name="No URL", connector="rss")
    with pytest.raises(ConnectorError):
        rss_module.RSSConnector().fetch(source, Settings.from_dict({}))
