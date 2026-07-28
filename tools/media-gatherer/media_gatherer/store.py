"""Content-addressed blob store plus an append-only JSONL manifest.

Follows the Alluvium blob rule (../../alluvium/02-architecture.md): originals are
immutable and addressed by content hash, so the same bytes captured twice dedupe to one
file while each capture event keeps its own manifest line and provenance.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import urllib.parse
from typing import Iterator, Optional

from .models import GatherRecord, StoredBlob

# Extensions we trust from a Content-Type header, keyed by MIME type.
_MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
    "image/tiff": ".tif",
    "image/bmp": ".bmp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "audio/mpeg": ".mp3",
    "application/pdf": ".pdf",
}


def guess_extension(url: str, content_type: Optional[str]) -> str:
    if content_type and content_type in _MIME_EXT:
        return _MIME_EXT[content_type]
    path = urllib.parse.urlsplit(url).path
    ext = os.path.splitext(path)[1].lower()
    if ext and len(ext) <= 6 and ext[1:].isalnum():
        return ".jpg" if ext == ".jpeg" else ext
    if content_type:
        guessed = mimetypes.guess_extension(content_type)
        if guessed:
            return guessed
    return ".bin"


class BlobStore:
    """Writes bytes to `<root>/blobs/<aa>/<sha256><ext>`; identical bytes land once."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)
        self.blobs = os.path.join(self.root, "blobs")
        os.makedirs(self.blobs, exist_ok=True)

    def put(self, data: bytes, url: str, content_type: Optional[str]) -> StoredBlob:
        digest = hashlib.sha256(data).hexdigest()
        ext = guess_extension(url, content_type)
        rel = os.path.join("blobs", digest[:2], digest + ext)
        abs_path = os.path.join(self.root, rel)
        if os.path.exists(abs_path):
            return StoredBlob(
                sha256=digest,
                path=rel,
                bytes=len(data),
                content_type=content_type,
                deduped=True,
            )
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        tmp = abs_path + ".part"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, abs_path)
        return StoredBlob(sha256=digest, path=rel, bytes=len(data), content_type=content_type)


class Manifest:
    """Append-only JSONL log of gather events, doubling as the resume index."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._seen_pages: set[str] = set()
        self._seen_media: set[str] = set()
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        for row in self.read():
            if row.get("error"):
                continue  # a previous failure should be retried, not skipped
            if row.get("page_url"):
                self._seen_pages.add(row["page_url"])
            if row.get("media_url"):
                self._seen_media.add(row["media_url"])

    def read(self) -> Iterator[dict]:
        if not os.path.exists(self.path):
            return
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue

    def has_page(self, page_url: str) -> bool:
        return page_url in self._seen_pages

    def has_media(self, media_url: str) -> bool:
        return media_url in self._seen_media

    def append(self, record: GatherRecord) -> None:
        row = record.to_json()
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        if not record.error:
            self._seen_pages.add(record.item.page_url)
            if record.media:
                self._seen_media.add(record.media.url)
