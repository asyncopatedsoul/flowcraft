"""The gather loop: resolve a target to items, pick each item's main media, store bytes."""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

from .fetch import FetchError, Fetcher
from .models import GatherRecord, Item, MediaRef
from .sources import resolve
from .store import BlobStore, Manifest

log = logging.getLogger("media_gatherer.gather")

IMAGE_TYPES = ("image/",)


@dataclass
class GatherOptions:
    out_dir: str
    limit: Optional[int] = None
    dry_run: bool = False
    resume: bool = True
    thumbnails_ok: bool = True  # fall back to a thumbnail when no full-size URL exists
    source: Optional[str] = None
    source_options: Optional[dict] = None
    min_bytes: int = 1024  # below this it is almost certainly a placeholder


@dataclass
class GatherStats:
    items: int = 0
    stored: int = 0
    deduped: int = 0
    skipped: int = 0
    failed: int = 0
    bytes: int = 0

    def summary(self) -> str:
        return (
            f"{self.items} items · {self.stored} stored "
            f"({self.bytes / 1_000_000:.1f} MB) · {self.deduped} duplicate bytes · "
            f"{self.skipped} skipped · {self.failed} failed"
        )


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def choose_media(item: Item, thumbnails_ok: bool) -> Optional[MediaRef]:
    """The 'main image' for an item: best non-thumbnail candidate, thumbnail last."""
    main = [m for m in item.media if m.role != "thumbnail"]
    pool = main or ([m for m in item.media if m.role == "thumbnail"] if thumbnails_ok else [])
    if not pool:
        return None
    return sorted(pool, key=lambda m: (-m.area, m.role != "main"))[0]


class Gatherer:
    def __init__(self, fetcher: Fetcher, options: GatherOptions):
        self.fetcher = fetcher
        self.options = options
        self.store = BlobStore(options.out_dir)
        self.manifest = Manifest(f"{options.out_dir.rstrip('/')}/manifest.jsonl")
        self.stats = GatherStats()

    def iter_items(self, target: str) -> Iterator[Item]:
        source = resolve(
            target, self.fetcher, self.options.source_options, force=self.options.source
        )
        log.info("using source adapter: %s", source.name)
        return source.items(target, limit=self.options.limit)

    def run(self, target: str, on_record: Optional[Callable[[GatherRecord], None]] = None) -> GatherStats:
        for item in self.iter_items(target):
            self.stats.items += 1
            record = self._handle(item)
            if record is not None:
                if not self.options.dry_run:
                    self.manifest.append(record)
                if on_record:
                    on_record(record)
        return self.stats

    # ------------------------------------------------------------------ internals

    def _handle(self, item: Item) -> Optional[GatherRecord]:
        media = choose_media(item, self.options.thumbnails_ok)
        if media is None:
            self.stats.skipped += 1
            log.warning("no media found for %s", item.page_url)
            return GatherRecord(item=item, media=None, blob=None, gathered_at=now_iso(),
                                error="no media candidates")

        if self.options.resume and self.manifest.has_media(media.url):
            self.stats.skipped += 1
            log.debug("already gathered %s", media.url)
            return None

        if self.options.dry_run:
            log.info("would fetch %s -> %s", item.page_url, media.url)
            return GatherRecord(item=item, media=media, blob=None, gathered_at=now_iso())

        try:
            resp = self.fetcher.get(media.url, accept="image/*,*/*")
        except FetchError as exc:
            self.stats.failed += 1
            log.error("download failed %s: %s", media.url, exc)
            return GatherRecord(item=item, media=media, blob=None, gathered_at=now_iso(),
                                error=str(exc))

        if len(resp.body) < self.options.min_bytes:
            self.stats.skipped += 1
            return GatherRecord(item=item, media=media, blob=None, gathered_at=now_iso(),
                                error=f"response too small ({len(resp.body)} bytes)")

        content_type = resp.content_type
        if media.kind == "image" and content_type and not content_type.startswith(IMAGE_TYPES):
            self.stats.skipped += 1
            return GatherRecord(item=item, media=media, blob=None, gathered_at=now_iso(),
                                error=f"unexpected content-type {content_type}")

        blob = self.store.put(resp.body, media.url, content_type)
        if blob.deduped:
            self.stats.deduped += 1
        else:
            self.stats.stored += 1
            self.stats.bytes += blob.bytes
        log.info("%s  %s", "dedup" if blob.deduped else "saved", blob.path)
        return GatherRecord(item=item, media=media, blob=blob, gathered_at=now_iso())
