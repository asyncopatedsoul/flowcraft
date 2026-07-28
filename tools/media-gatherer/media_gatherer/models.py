"""Core records the gatherer passes around.

The shapes mirror the Alluvium capture model (see ../../alluvium/03-capture-and-collect.md):
an `Item` is the provenance-bearing record of one thing found at a source, a `MediaRef`
is a pointer to bytes that have not been fetched yet, and a `StoredBlob` is the
content-addressed result of fetching them.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional


@dataclass
class MediaRef:
    """A candidate media URL discovered for an item, before any bytes are fetched."""

    url: str
    role: str = "main"  # main | thumbnail | alternate
    kind: str = "image"  # image | video | audio | file
    width: Optional[int] = None
    height: Optional[int] = None
    mime: Optional[str] = None
    # Where the URL came from, e.g. "media:content", "og:image", "json-ld", "img[src]".
    origin: Optional[str] = None

    @property
    def area(self) -> int:
        if self.width and self.height:
            return self.width * self.height
        return 0


@dataclass
class Item:
    """One addressable thing at a source: a deviation, an article, a feed entry."""

    source: str
    page_url: str
    title: Optional[str] = None
    author: Optional[str] = None
    published: Optional[str] = None
    rights: Optional[str] = None
    media: list[MediaRef] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def main_media(self) -> Optional[MediaRef]:
        """The best 'main image' candidate: prefer role=main, then largest known area."""
        if not self.media:
            return None
        ranked = sorted(
            self.media,
            key=lambda m: (
                {"main": 0, "alternate": 1, "thumbnail": 2}.get(m.role, 3),
                -m.area,
            ),
        )
        return ranked[0]


@dataclass
class StoredBlob:
    """Bytes committed to the content-addressed store."""

    sha256: str
    path: str
    bytes: int
    content_type: Optional[str]
    deduped: bool = False


@dataclass
class GatherRecord:
    """One manifest line: an item, the media URL chosen for it, and the stored bytes."""

    item: Item
    media: Optional[MediaRef]
    blob: Optional[StoredBlob]
    gathered_at: str
    error: Optional[str] = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "gathered_at": self.gathered_at,
            "source": self.item.source,
            "page_url": self.item.page_url,
            "title": self.item.title,
            "author": self.item.author,
            "published": self.item.published,
            "rights": self.item.rights,
        }
        if self.media:
            out["media_url"] = self.media.url
            out["media_role"] = self.media.role
            out["media_origin"] = self.media.origin
            if self.media.width:
                out["width"] = self.media.width
            if self.media.height:
                out["height"] = self.media.height
        if self.blob:
            out["sha256"] = self.blob.sha256
            out["path"] = self.blob.path
            out["bytes"] = self.blob.bytes
            out["content_type"] = self.blob.content_type
            out["deduped"] = self.blob.deduped
        if self.item.extra:
            out["extra"] = self.item.extra
        if self.error:
            out["error"] = self.error
        return {k: v for k, v in out.items() if v is not None}


def as_dict(obj: Any) -> Any:
    """dataclasses.asdict that tolerates already-plain values."""
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    if isinstance(obj, Iterable) and not isinstance(obj, (str, bytes, dict)):
        return [as_dict(o) for o in obj]
    return obj
