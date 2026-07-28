"""HTML parsing: pull media candidates and outbound links out of a page.

Deliberately dependency-free (`html.parser`), and deliberately conservative: it reads the
metadata a site publishes for sharing (OpenGraph, Twitter cards, JSON-LD, `link
rel=image_src`) before falling back to `<img>` elements.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import urljoin, urlsplit

from .models import MediaRef

# Sprite sheets, tracking pixels, avatars and other chrome we never want as "the image".
_JUNK_URL_RE = re.compile(
    r"(sprite|icon|favicon|logo|avatar|placeholder|blank|spacer|pixel|1x1|badge)",
    re.IGNORECASE,
)

_META_IMAGE_KEYS = {
    "og:image": ("main", "og:image"),
    "og:image:url": ("main", "og:image"),
    "og:image:secure_url": ("main", "og:image"),
    "twitter:image": ("main", "twitter:image"),
    "twitter:image:src": ("main", "twitter:image"),
    "thumbnail": ("thumbnail", "meta[thumbnail]"),
}


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.metas: list[tuple[str, str]] = []  # (key, content)
        self.meta_dims: dict[str, str] = {}  # og:image:width / :height
        self.images: list[dict[str, str]] = []
        self.links: list[str] = []
        self.title: Optional[str] = None
        self.jsonld: list[str] = []
        self._in_title = False
        self._in_jsonld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            content = a.get("content", "")
            if not key or not content:
                return
            if key in ("og:image:width", "og:image:height"):
                self.meta_dims[key] = content
            elif key in _META_IMAGE_KEYS or key == "og:image:alt":
                self.metas.append((key, content))
        elif tag == "link":
            rel = a.get("rel", "").lower()
            href = a.get("href", "")
            if href and "image_src" in rel:
                self.metas.append(("link:image_src", href))
        elif tag == "img":
            if a.get("src") or a.get("srcset") or a.get("data-src"):
                self.images.append(a)
        elif tag == "source":
            if a.get("srcset"):
                self.images.append(a)
        elif tag == "a":
            href = a.get("href", "")
            if href:
                self.links.append(href)
        elif tag == "title":
            self._in_title = True
            self._buf = []
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._in_jsonld = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._in_title:
            self.title = "".join(self._buf).strip() or None
            self._in_title = False
            self._buf = []
        elif tag == "script" and self._in_jsonld:
            self.jsonld.append("".join(self._buf))
            self._in_jsonld = False
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title or self._in_jsonld:
            self._buf.append(data)


def _parse_srcset(srcset: str, base_url: str) -> list[tuple[str, Optional[int]]]:
    """Return [(absolute_url, width_or_None)] from a srcset attribute."""
    out: list[tuple[str, Optional[int]]] = []
    for candidate in srcset.split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        url = urljoin(base_url, parts[0])
        width: Optional[int] = None
        if len(parts) > 1 and parts[1].endswith("w"):
            try:
                width = int(parts[1][:-1])
            except ValueError:
                width = None
        out.append((url, width))
    return out


def _int_or_none(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    match = re.match(r"\d+", str(value).strip())
    return int(match.group(0)) if match else None


def _jsonld_images(blob: str, base_url: str) -> list[str]:
    """Pull `image` values out of a JSON-LD blob, at any nesting depth."""
    try:
        data = json.loads(blob)
    except (json.JSONDecodeError, ValueError):
        return []

    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("image", "contentUrl", "thumbnailUrl"):
                    if isinstance(value, str):
                        found.append(urljoin(base_url, value))
                    elif isinstance(value, list):
                        found.extend(
                            urljoin(base_url, v) for v in value if isinstance(v, str)
                        )
                    elif isinstance(value, dict) and isinstance(value.get("url"), str):
                        found.append(urljoin(base_url, value["url"]))
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return found


class PageExtract:
    """What a single HTML page yielded."""

    def __init__(self, title: Optional[str], media: list[MediaRef], links: list[str]):
        self.title = title
        self.media = media
        self.links = links


def extract_page(html: str, base_url: str, include_images: bool = True) -> PageExtract:
    """Extract the title, ranked media candidates and absolute outbound links."""
    parser = _PageParser()
    parser.feed(html)

    media: list[MediaRef] = []
    seen: set[str] = set()

    def add(url: str, role: str, origin: str, width=None, height=None) -> None:
        if not url:
            return
        absolute = urljoin(base_url, url.strip())
        scheme = urlsplit(absolute).scheme
        if scheme not in ("http", "https"):
            return
        if absolute in seen:
            return
        seen.add(absolute)
        media.append(
            MediaRef(url=absolute, role=role, origin=origin, width=width, height=height)
        )

    og_w = _int_or_none(parser.meta_dims.get("og:image:width"))
    og_h = _int_or_none(parser.meta_dims.get("og:image:height"))
    for key, content in parser.metas:
        if key == "link:image_src":
            add(content, "main", "link[rel=image_src]")
            continue
        role_origin = _META_IMAGE_KEYS.get(key)
        if role_origin:
            role, origin = role_origin
            is_og = origin == "og:image"
            add(content, role, origin, og_w if is_og else None, og_h if is_og else None)

    for blob in parser.jsonld:
        for url in _jsonld_images(blob, base_url):
            add(url, "main", "json-ld")

    if include_images:
        for attrs in parser.images:
            srcset = attrs.get("srcset") or attrs.get("data-srcset")
            if srcset:
                for url, width in _parse_srcset(srcset, base_url):
                    if not _JUNK_URL_RE.search(url):
                        add(url, "alternate", "srcset", width=width)
            src = attrs.get("src") or attrs.get("data-src")
            if src and not _JUNK_URL_RE.search(src):
                add(
                    src,
                    "alternate",
                    "img[src]",
                    width=_int_or_none(attrs.get("width")),
                    height=_int_or_none(attrs.get("height")),
                )

    links: list[str] = []
    link_seen: set[str] = set()
    for href in parser.links:
        absolute = urljoin(base_url, href.strip())
        absolute, _, _ = absolute.partition("#")
        if urlsplit(absolute).scheme in ("http", "https") and absolute not in link_seen:
            link_seen.add(absolute)
            links.append(absolute)

    return PageExtract(title=parser.title, media=media, links=links)
