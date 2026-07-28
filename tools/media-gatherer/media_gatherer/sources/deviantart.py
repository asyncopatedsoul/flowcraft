"""DeviantArt adapter built on the site's two public, no-auth endpoints.

  * `backend.deviantart.com/rss.xml?q=<query>` — the public deviation feed. Queries used
    here: `gallery:user`, `gallery:user/folderid`, `favby:user`, `favby:user/folderid`.
    Each item carries `media:content` (the full-view image) and `media:thumbnail`, so a
    collection resolves to main-image URLs without touching a rendered page.
  * `backend.deviantart.com/oembed?url=<deviation>` — per-deviation oEmbed, used to
    resolve individual links (the fallback path when a folder has no feed).

The main site is a JavaScript app behind a bot filter; parsing it is unreliable and
unfriendly. These endpoints are the supported way in, and neither needs an API key.
For an OAuth-backed run (private collections, higher limits) DeviantArt's DeviantArt API
would be the next step — deliberately out of scope for a public gatherer.
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
from dataclasses import dataclass
from typing import Iterator, Optional

from ..fetch import FetchError
from ..models import Item, MediaRef
from .base import Source
from .rss import parse_feed

log = logging.getLogger("media_gatherer.deviantart")

RSS_ENDPOINT = "https://backend.deviantart.com/rss.xml"
OEMBED_ENDPOINT = "https://backend.deviantart.com/oembed"
PAGE_SIZE = 60  # what the RSS backend returns per offset step

_DEVIATION_PATH_RE = re.compile(r"^/[^/]+/(art|journal)/[^/]+$")


@dataclass
class Target:
    """A parsed DeviantArt URL."""

    kind: str  # "collection" | "deviation"
    username: Optional[str] = None
    scope: Optional[str] = None  # "favby" | "gallery"
    folder_id: Optional[str] = None
    folder_name: Optional[str] = None
    deviation_url: Optional[str] = None

    @property
    def query(self) -> str:
        base = f"{self.scope}:{self.username}"
        return f"{base}/{self.folder_id}" if self.folder_id else base

    def describe(self) -> str:
        if self.kind == "deviation":
            return f"deviation {self.deviation_url}"
        label = "favourites" if self.scope == "favby" else "gallery"
        folder = f" folder {self.folder_name or self.folder_id}" if self.folder_id else ""
        return f"{self.username}'s {label}{folder} (q={self.query})"


def parse_target(url: str, default_scope: str = "favby") -> Target:
    """Turn any deviantart.com URL into a feed query or a single-deviation target.

    A bare profile URL (`/spiritbalm`) has no one obvious meaning, so it follows
    `default_scope` — favourites by default, since that is the collection a profile link
    is usually shared for. Pass `--da-scope gallery` for the user's own artwork.
    """
    parts = urllib.parse.urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    if not segments:
        raise ValueError(f"no DeviantArt user in URL: {url}")

    username = segments[0]
    if username in ("users", "browse", "tag", "search"):
        raise ValueError(f"unsupported DeviantArt URL shape: {url}")

    if len(segments) >= 3 and segments[1] in ("art", "journal"):
        return Target(kind="deviation", username=username, deviation_url=url)

    scope_segment = segments[1].lower() if len(segments) > 1 else None
    if scope_segment in ("favourites", "favorites"):
        scope = "favby"
    elif scope_segment == "gallery":
        scope = "gallery"
    elif scope_segment is None:
        scope = default_scope
    else:
        raise ValueError(f"unsupported DeviantArt URL shape: {url}")

    folder_id = None
    folder_name = None
    if len(segments) > 2 and segments[2].lower() != "all":
        # /user/favourites/<folder-id>/<folder-slug>
        if segments[2].isdigit():
            folder_id = segments[2]
            folder_name = segments[3] if len(segments) > 3 else None
        else:
            folder_name = segments[2]
            log.warning(
                "folder %r has no numeric id in the URL; falling back to the whole "
                "%s feed and filtering is not possible",
                folder_name,
                "favourites" if scope == "favby" else "gallery",
            )

    return Target(
        kind="collection",
        username=username,
        scope=scope,
        folder_id=folder_id,
        folder_name=folder_name,
    )


def rss_url(query: str, offset: int = 0) -> str:
    params = {"type": "deviation", "q": query}
    if offset:
        params["offset"] = str(offset)
    return f"{RSS_ENDPOINT}?{urllib.parse.urlencode(params)}"


def oembed_url(deviation_url: str) -> str:
    params = {"url": deviation_url, "format": "json"}
    return f"{OEMBED_ENDPOINT}?{urllib.parse.urlencode(params)}"


def item_from_oembed(payload: dict, page_url: str) -> Item:
    """Build an Item from an oEmbed photo/rich response."""
    media: list[MediaRef] = []
    if payload.get("url"):
        media.append(
            MediaRef(
                url=payload["url"],
                role="main",
                kind="image" if payload.get("type") != "video" else "video",
                width=_int(payload.get("width")),
                height=_int(payload.get("height")),
                origin="oembed:url",
            )
        )
    if payload.get("thumbnail_url"):
        media.append(
            MediaRef(
                url=payload["thumbnail_url"],
                role="thumbnail",
                width=_int(payload.get("thumbnail_width")),
                height=_int(payload.get("thumbnail_height")),
                origin="oembed:thumbnail_url",
            )
        )
    return Item(
        source="deviantart",
        page_url=page_url,
        title=payload.get("title"),
        author=payload.get("author_name"),
        published=payload.get("pubdate"),
        rights=payload.get("copyright") or payload.get("license"),
        media=media,
        extra={
            k: payload[k]
            for k in ("category", "safety", "community", "tags")
            if payload.get(k)
        },
    )


def _int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class DeviantArtSource(Source):
    """DeviantArt galleries, favourites collections and single deviations (no API key)."""

    name = "deviantart"

    @classmethod
    def handles(cls, url: str) -> bool:
        host = urllib.parse.urlsplit(url).netloc.lower()
        return host.endswith("deviantart.com")

    # -------------------------------------------------------------------- items

    def items(self, url: str, limit: Optional[int] = None) -> Iterator[Item]:
        target = parse_target(url, default_scope=self.options.get("da_scope") or "favby")
        log.info("deviantart target: %s", target.describe())

        if target.kind == "deviation":
            item = self.resolve_deviation(url)
            if item:
                yield item
            return

        yielded = 0
        seen: set[str] = set()
        offset = 0
        empty_pages = 0

        while limit is None or yielded < limit:
            feed_url = rss_url(target.query, offset)
            try:
                resp = self.fetcher.get(
                    feed_url, accept="application/rss+xml, application/xml, text/xml"
                )
            except FetchError as exc:
                log.error("feed request failed at offset %s: %s", offset, exc)
                break

            try:
                page_items = parse_feed(resp.text(), self.name)
            except Exception as exc:  # noqa: BLE001 - a malformed page ends pagination
                log.error("could not parse feed at offset %s: %s", offset, exc)
                break

            fresh = [i for i in page_items if i.page_url not in seen]
            if not fresh:
                empty_pages += 1
                if empty_pages >= 2 or not page_items:
                    break
            else:
                empty_pages = 0

            for item in fresh:
                seen.add(item.page_url)
                item.extra.setdefault("collection", target.query)
                yield item
                yielded += 1
                if limit is not None and yielded >= limit:
                    return

            if len(page_items) < PAGE_SIZE:
                break
            offset += PAGE_SIZE

    # ------------------------------------------------------------ single links

    def resolve_deviation(self, deviation_url: str) -> Optional[Item]:
        """Resolve one deviation link to its main image via oEmbed."""
        try:
            resp = self.fetcher.get(oembed_url(deviation_url), accept="application/json")
            payload = json.loads(resp.text())
        except (FetchError, json.JSONDecodeError) as exc:
            log.error("oembed failed for %s: %s", deviation_url, exc)
            return None
        if not isinstance(payload, dict) or not payload.get("url"):
            log.warning("oembed returned no media for %s", deviation_url)
            return None
        return item_from_oembed(payload, deviation_url)

    def resolve_links(self, links: list[str], limit: Optional[int] = None) -> Iterator[Item]:
        """Resolve a list of deviation links (the HTML-page fallback path)."""
        count = 0
        for link in links:
            if not self.handles(link):
                continue
            path = urllib.parse.urlsplit(link).path
            if not _DEVIATION_PATH_RE.match(path):
                continue
            item = self.resolve_deviation(link)
            if item:
                yield item
                count += 1
                if limit is not None and count >= limit:
                    return
