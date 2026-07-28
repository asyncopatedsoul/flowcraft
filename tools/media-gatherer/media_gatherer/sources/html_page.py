"""Generic web-page adapter: OpenGraph/JSON-LD on one page, or crawl one link level.

This is the fallback for any site without a dedicated adapter. In `page` mode it yields a
single Item for the target URL. In `links` mode it treats the target as an index, follows
same-host links one level deep, and yields an Item per linked page — the shape of "grab
the main image behind every link in this collection".
"""

from __future__ import annotations

import logging
import urllib.parse
from typing import Iterator, Optional

from ..extract import extract_page
from ..fetch import FetchError
from ..models import Item
from .base import Source

log = logging.getLogger("media_gatherer.html")

SKIP_SUFFIXES = (
    ".css", ".js", ".json", ".xml", ".zip", ".gz", ".pdf", ".ico",
    ".mp3", ".mp4", ".woff", ".woff2", ".svg",
)


class HtmlSource(Source):
    """Any web page: OpenGraph/JSON-LD metadata, or one link level with --html-mode links."""

    name = "html"

    @classmethod
    def handles(cls, url: str) -> bool:
        return urllib.parse.urlsplit(url).scheme in ("http", "https")

    def items(self, url: str, limit: Optional[int] = None) -> Iterator[Item]:
        mode = self.options.get("html_mode", "page")
        if mode == "links":
            yield from self._crawl_links(url, limit)
        else:
            item = self.item_for_page(url)
            if item:
                yield item

    def item_for_page(self, url: str) -> Optional[Item]:
        try:
            resp = self.fetcher.get(url, accept="text/html,application/xhtml+xml")
        except FetchError as exc:
            log.error("skipping %s: %s", url, exc)
            return None
        if resp.content_type and not resp.content_type.startswith(("text/html", "application/xhtml")):
            log.debug("skipping non-HTML %s (%s)", url, resp.content_type)
            return None
        extract = extract_page(resp.text(), resp.url)
        if not extract.media:
            log.debug("no media candidates on %s", url)
            return None
        return Item(
            source=self.name,
            page_url=resp.url,
            title=extract.title,
            media=extract.media,
        )

    def _crawl_links(self, url: str, limit: Optional[int]) -> Iterator[Item]:
        try:
            resp = self.fetcher.get(url, accept="text/html,application/xhtml+xml")
        except FetchError as exc:
            log.error("index page failed %s: %s", url, exc)
            return
        index = extract_page(resp.text(), resp.url)
        host = urllib.parse.urlsplit(resp.url).netloc.lower()
        same_host = self.options.get("same_host", True)

        seen: set[str] = {resp.url}
        count = 0
        for link in index.links:
            if limit is not None and count >= limit:
                return
            if link in seen:
                continue
            seen.add(link)
            parts = urllib.parse.urlsplit(link)
            if same_host and parts.netloc.lower() != host:
                continue
            if parts.path.lower().endswith(SKIP_SUFFIXES):
                continue
            item = self.item_for_page(link)
            if item:
                yield item
                count += 1
