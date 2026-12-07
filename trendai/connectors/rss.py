from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import urljoin

from ..config import Settings
from ..http import HttpClient
from ..models import Item, SourceConfig
from ..scoring import source_overall
from ..text import (
    as_int,
    clean_text,
    first_present,
    parse_datetime,
    strip_html,
    truncate,
    utcnow,
)
from .base import BaseConnector, ConnectorError


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(element) if _local(child.tag) == name]


def _first_child(element: ET.Element, *names: str) -> ET.Element | None:
    wanted = {name.lower() for name in names}
    for child in list(element):
        if _local(child.tag).lower() in wanted:
            return child
    return None


def _text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return clean_text("".join(element.itertext()))


def _find_text(element: ET.Element, *names: str) -> str:
    for name in names:
        child = _first_child(element, name)
        value = _text(child)
        if value:
            return value
    return ""


def _find_link(element: ET.Element, base_url: str) -> str:
    links = _children(element, "link")
    if not links:
        return ""
    for link in links:
        href = clean_text(link.attrib.get("href"))
        rel = clean_text(link.attrib.get("rel")).lower()
        if href and (not rel or rel == "alternate"):
            return urljoin(base_url, href)
    raw = _text(links[0])
    return urljoin(base_url, raw) if raw else ""


def _find_image(element: ET.Element) -> str:
    for child in list(element):
        name = _local(child.tag).lower()
        if name in {"content", "thumbnail"} and child.attrib.get("url"):
            return clean_text(child.attrib["url"])
        if name in {"group", "thumbnail"}:
            for grandchild in list(child):
                if _local(grandchild.tag).lower() in {"content", "thumbnail"} and grandchild.attrib.get("url"):
                    return clean_text(grandchild.attrib["url"])
        if name == "enclosure" and child.attrib.get("url"):
            media_type = clean_text(child.attrib.get("type")).lower()
            if not media_type or media_type.startswith("image/"):
                return clean_text(child.attrib["url"])
    return ""


class RSSConnector(BaseConnector):
    name = "rss"

    def fetch(self, source: SourceConfig, settings: Settings) -> list[Item]:
        url = str(source.params.get("url", "")).strip()
        if not url:
            raise ConnectorError(f"{source.id}: missing params.url")

        max_items = as_int(source.params.get("max_items", 20), 20)
        client = HttpClient(settings.user_agent, timeout=settings.request_timeout_seconds)
        text = client.get_text(url)
        if not text.strip():
            raise ConnectorError(f"{source.id}: empty RSS response")

        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise ConnectorError(f"{source.id}: invalid XML: {exc}") from exc

        entries: list[ET.Element] = []
        for element in root.iter():
            if _local(element.tag).lower() in {"item", "entry"}:
                entries.append(element)
        if not entries:
            raise ConnectorError(f"{source.id}: no RSS/Atom entries")

        item_kind = str(source.params.get("item_kind", "article"))
        language = str(source.params.get("language", "en"))
        overall = source_overall(source, settings.scoring.get("source_weights"))
        now = utcnow()
        items: list[Item] = []

        for entry in entries[:max_items]:
            title = _find_text(entry, "title")
            link = _find_link(entry, url)
            if not title or not link:
                continue

            summary = _find_text(entry, "description", "summary", "content", "encoded")
            if not summary:
                # YouTube feeds often put description in media:group/media:description.
                for child in entry.iter():
                    if _local(child.tag).lower() == "description":
                        summary = _text(child)
                        if summary:
                            break

            author = _find_text(entry, "creator", "author", "name")
            published_raw = _find_text(entry, "pubDate", "published", "updated", "date")
            published_at = parse_datetime(published_raw) if published_raw else now
            external_id = _find_text(entry, "guid", "id")
            image = _find_image(entry)

            raw: dict[str, Any] = {"feed_url": url}
            if image:
                raw["image"] = image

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
                    summary=truncate(strip_html(summary), 1200),
                    author=truncate(author, 200),
                    external_id=external_id or link,
                    language=language,
                    kind=item_kind,
                    tags=list(source.tags),
                    raw=raw,
                )
            )
        return items
