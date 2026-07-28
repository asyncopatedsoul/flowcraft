"""Generic RSS 2.0 / Atom feed parsing, including Media RSS (`media:*`) extensions."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Iterator, Optional

from ..models import Item, MediaRef
from .base import Source

NS = {
    "media": "http://search.yahoo.com/mrss/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "atom": "http://www.w3.org/2005/Atom",
    "content": "http://purl.org/rss/1.0/modules/content/",
}


def _int(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _text(node: Optional[ET.Element]) -> Optional[str]:
    if node is None:
        return None
    text = (node.text or "").strip()
    return text or None


def media_from_element(node: ET.Element) -> list[MediaRef]:
    """Read `media:content`, `media:thumbnail` and `enclosure` children into MediaRefs."""
    refs: list[MediaRef] = []
    for el in node.findall("media:content", NS):
        url = el.get("url")
        if not url:
            continue
        medium = (el.get("medium") or "image").lower()
        refs.append(
            MediaRef(
                url=url,
                role="main",
                kind=medium,
                width=_int(el.get("width")),
                height=_int(el.get("height")),
                mime=el.get("type"),
                origin="media:content",
            )
        )
    for el in node.findall("media:thumbnail", NS):
        url = el.get("url")
        if url:
            refs.append(
                MediaRef(
                    url=url,
                    role="thumbnail",
                    width=_int(el.get("width")),
                    height=_int(el.get("height")),
                    origin="media:thumbnail",
                )
            )
    for el in node.findall("enclosure"):
        url = el.get("url")
        mime = (el.get("type") or "").lower()
        if url and mime.startswith(("image/", "video/", "audio/")):
            refs.append(
                MediaRef(
                    url=url,
                    role="main",
                    kind=mime.split("/")[0],
                    mime=mime,
                    origin="enclosure",
                )
            )
    return refs


def parse_feed(xml_text: str, source_name: str = "rss") -> list[Item]:
    """Parse an RSS or Atom document into Items."""
    root = ET.fromstring(xml_text)
    items: list[Item] = []

    entries = root.findall(".//item")
    if entries:
        for node in entries:
            link = _text(node.find("link")) or _text(node.find("guid"))
            if not link:
                continue
            items.append(
                Item(
                    source=source_name,
                    page_url=link,
                    title=_text(node.find("title")) or _text(node.find("media:title", NS)),
                    author=_text(node.find("dc:creator", NS))
                    or _text(node.find("author"))
                    or _credit(node),
                    published=_text(node.find("pubDate")),
                    rights=_copyright(node),
                    media=media_from_element(node),
                )
            )
        return items

    for node in root.findall("atom:entry", NS):
        link_el = node.find("atom:link[@rel='alternate']", NS) or node.find("atom:link", NS)
        link = link_el.get("href") if link_el is not None else None
        if not link:
            continue
        author_el = node.find("atom:author/atom:name", NS)
        items.append(
            Item(
                source=source_name,
                page_url=link,
                title=_text(node.find("atom:title", NS)),
                author=_text(author_el),
                published=_text(node.find("atom:published", NS))
                or _text(node.find("atom:updated", NS)),
                media=media_from_element(node),
            )
        )
    return items


def _credit(node: ET.Element) -> Optional[str]:
    for el in node.findall("media:credit", NS):
        if (el.get("role") or "").lower() == "author":
            return _text(el)
    return None


def _copyright(node: ET.Element) -> Optional[str]:
    el = node.find("media:copyright", NS)
    return _text(el) if el is not None else None


class RssSource(Source):
    """Fallback adapter for any URL that looks like a feed."""

    name = "rss"

    @classmethod
    def handles(cls, url: str) -> bool:
        lowered = url.lower()
        return (
            lowered.endswith((".rss", ".xml", ".atom"))
            or "/rss" in lowered
            or "/feed" in lowered
        )

    def items(self, url: str, limit: Optional[int] = None) -> Iterator[Item]:
        resp = self.fetcher.get(url, accept="application/rss+xml, application/xml, text/xml")
        for count, item in enumerate(parse_feed(resp.text(), self.name)):
            if limit is not None and count >= limit:
                return
            yield item
