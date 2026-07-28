"""Source registry: URL -> adapter."""

from __future__ import annotations

from typing import Optional

from ..fetch import Fetcher
from .base import Source
from .deviantart import DeviantArtSource
from .html_page import HtmlSource
from .rss import RssSource

# Ordered most specific first; HtmlSource claims everything and must stay last.
REGISTRY: list[type[Source]] = [DeviantArtSource, RssSource, HtmlSource]

BY_NAME = {cls.name: cls for cls in REGISTRY}


def resolve(url: str, fetcher: Fetcher, options: Optional[dict] = None,
            force: Optional[str] = None) -> Source:
    """Return the adapter for `url`, or the one named by `force`."""
    if force:
        try:
            return BY_NAME[force](fetcher, options)
        except KeyError as exc:
            raise ValueError(
                f"unknown source {force!r}; known: {', '.join(sorted(BY_NAME))}"
            ) from exc
    for cls in REGISTRY:
        if cls.handles(url):
            return cls(fetcher, options)
    raise ValueError(f"no source adapter handles {url}")


__all__ = ["Source", "DeviantArtSource", "RssSource", "HtmlSource", "REGISTRY", "BY_NAME", "resolve"]
