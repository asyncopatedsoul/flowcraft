"""Offline unit tests: URL parsing, feed parsing, HTML extraction, blob store, manifest."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media_gatherer.extract import extract_page  # noqa: E402
from media_gatherer.gather import choose_media  # noqa: E402
from media_gatherer.models import GatherRecord, Item, MediaRef  # noqa: E402
from media_gatherer.sources import resolve  # noqa: E402
from media_gatherer.sources.deviantart import (  # noqa: E402
    DeviantArtSource,
    item_from_oembed,
    parse_target,
    rss_url,
)
from media_gatherer.sources.html_page import HtmlSource  # noqa: E402
from media_gatherer.sources.rss import RssSource, parse_feed  # noqa: E402
from media_gatherer.store import BlobStore, Manifest, guess_extension  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as fh:
        return fh.read()


class DeviantArtTargets(unittest.TestCase):
    def test_bare_profile_defaults_to_favourites(self):
        target = parse_target("https://www.deviantart.com/spiritbalm")
        self.assertEqual(target.kind, "collection")
        self.assertEqual(target.username, "spiritbalm")
        self.assertEqual(target.query, "favby:spiritbalm")

    def test_bare_profile_scope_override(self):
        target = parse_target("https://www.deviantart.com/spiritbalm", default_scope="gallery")
        self.assertEqual(target.query, "gallery:spiritbalm")

    def test_favourites_all(self):
        target = parse_target("https://www.deviantart.com/spiritbalm/favourites/all")
        self.assertEqual(target.query, "favby:spiritbalm")

    def test_american_spelling(self):
        target = parse_target("https://www.deviantart.com/spiritbalm/favorites")
        self.assertEqual(target.query, "favby:spiritbalm")

    def test_named_collection_folder(self):
        target = parse_target(
            "https://www.deviantart.com/spiritbalm/favourites/78945612/seascapes"
        )
        self.assertEqual(target.query, "favby:spiritbalm/78945612")
        self.assertEqual(target.folder_name, "seascapes")

    def test_gallery_folder(self):
        target = parse_target("https://www.deviantart.com/spiritbalm/gallery/11223344/prints")
        self.assertEqual(target.query, "gallery:spiritbalm/11223344")

    def test_single_deviation(self):
        url = "https://www.deviantart.com/kelpwright/art/Tidepool-Study-901234567"
        target = parse_target(url)
        self.assertEqual(target.kind, "deviation")
        self.assertEqual(target.deviation_url, url)

    def test_unsupported_shape(self):
        with self.assertRaises(ValueError):
            parse_target("https://www.deviantart.com/tag/watercolour")

    def test_rss_url_encoding(self):
        url = rss_url("favby:spiritbalm/78945612", offset=60)
        self.assertIn("q=favby%3Aspiritbalm%2F78945612", url)
        self.assertIn("offset=60", url)
        self.assertIn("type=deviation", url)

    def test_registry_routes_deviantart(self):
        source = resolve("https://www.deviantart.com/spiritbalm", fetcher=None)
        self.assertIsInstance(source, DeviantArtSource)

    def test_registry_routes_feed_and_page(self):
        self.assertIsInstance(resolve("https://example.org/feed.xml", None), RssSource)
        self.assertIsInstance(resolve("https://example.org/gallery", None), HtmlSource)


class FeedParsing(unittest.TestCase):
    def setUp(self):
        self.items = parse_feed(fixture("deviantart_favby.xml"), "deviantart")

    def test_all_items_parsed(self):
        self.assertEqual(len(self.items), 3)

    def test_metadata_and_provenance(self):
        first = self.items[0]
        self.assertEqual(first.title, "Tidepool Study")
        self.assertEqual(first.author, "kelpwright")
        self.assertEqual(first.rights, "Copyright kelpwright")
        self.assertEqual(
            first.page_url,
            "https://www.deviantart.com/kelpwright/art/Tidepool-Study-901234567",
        )

    def test_main_image_beats_thumbnails(self):
        main = self.items[0].main_media()
        self.assertEqual(main.url, "https://images-wixmp.example/f/full/tidepool.jpg")
        self.assertEqual(main.role, "main")
        self.assertEqual((main.width, main.height), (1900, 2400))

    def test_item_without_media(self):
        journal = self.items[2]
        self.assertEqual(journal.media, [])
        self.assertIsNone(choose_media(journal, thumbnails_ok=True))


class MediaSelection(unittest.TestCase):
    def test_largest_main_wins(self):
        item = Item(
            source="t",
            page_url="https://example.org/a",
            media=[
                MediaRef("https://cdn/small.jpg", role="main", width=400, height=300),
                MediaRef("https://cdn/big.jpg", role="main", width=2000, height=1500),
                MediaRef("https://cdn/thumb.jpg", role="thumbnail", width=150, height=150),
            ],
        )
        self.assertEqual(choose_media(item, True).url, "https://cdn/big.jpg")

    def test_thumbnail_only_respects_flag(self):
        item = Item(
            source="t",
            page_url="https://example.org/a",
            media=[MediaRef("https://cdn/thumb.jpg", role="thumbnail")],
        )
        self.assertIsNotNone(choose_media(item, thumbnails_ok=True))
        self.assertIsNone(choose_media(item, thumbnails_ok=False))


class OEmbed(unittest.TestCase):
    def test_item_from_oembed(self):
        payload = {
            "type": "photo",
            "title": "Signal Fire",
            "author_name": "nocturnalis",
            "url": "https://images-wixmp.example/f/full/signal.png",
            "width": 1600,
            "height": 1600,
            "thumbnail_url": "https://images-wixmp.example/f/thumb150/signal.png",
            "thumbnail_width": 150,
            "category": "Digital Art",
        }
        url = "https://www.deviantart.com/nocturnalis/art/Signal-Fire-812345678"
        item = item_from_oembed(payload, url)
        self.assertEqual(item.author, "nocturnalis")
        self.assertEqual(item.main_media().url, payload["url"])
        self.assertEqual(item.extra["category"], "Digital Art")


class HtmlExtraction(unittest.TestCase):
    def setUp(self):
        self.extract = extract_page(fixture("page_og.html"), "https://example.org/works/harbour")

    def test_title(self):
        self.assertEqual(self.extract.title, "Harbour at Dusk — Example Gallery")

    def test_og_image_is_first_and_absolute(self):
        first = self.extract.media[0]
        self.assertEqual(first.url, "https://example.org/img/harbour-full.jpg")
        self.assertEqual((first.width, first.height), (2000, 1333))
        self.assertEqual(first.role, "main")

    def test_all_metadata_sources_found(self):
        urls = [m.url for m in self.extract.media]
        for expected in (
            "https://cdn.example.org/img/harbour-card.jpg",
            "https://cdn.example.org/img/harbour-legacy.jpg",
            "https://cdn.example.org/img/harbour-jsonld.jpg",
            "https://cdn.example.org/img/harbour-tiny.jpg",
            "https://example.org/img/harbour-1600.jpg",
        ):
            self.assertIn(expected, urls)

    def test_srcset_widths_parsed(self):
        by_url = {m.url: m for m in self.extract.media}
        self.assertEqual(by_url["https://example.org/img/harbour-800.jpg"].width, 800)
        self.assertEqual(by_url["https://example.org/img/harbour-1600.jpg"].width, 1600)

    def test_chrome_images_skipped(self):
        self.assertNotIn(
            "https://example.org/assets/logo.svg", [m.url for m in self.extract.media]
        )

    def test_links_absolute_deduped_and_http_only(self):
        self.assertEqual(
            self.extract.links,
            [
                "https://example.org/works/one",
                "https://example.org/works/two",
                "https://elsewhere.example/off-site",
            ],
        )


class Store(unittest.TestCase):
    def test_extension_guessing(self):
        self.assertEqual(guess_extension("https://x/y", "image/jpeg"), ".jpg")
        self.assertEqual(guess_extension("https://x/y.PNG", None), ".png")
        self.assertEqual(guess_extension("https://x/y.jpeg", None), ".jpg")
        self.assertEqual(guess_extension("https://x/y?a=b", None), ".bin")

    def test_content_addressing_dedupes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BlobStore(tmp)
            first = store.put(b"same bytes", "https://x/a.jpg", "image/jpeg")
            second = store.put(b"same bytes", "https://x/b.jpg", "image/jpeg")
            self.assertFalse(first.deduped)
            self.assertTrue(second.deduped)
            self.assertEqual(first.sha256, second.sha256)
            self.assertTrue(os.path.exists(os.path.join(tmp, first.path)))
            self.assertEqual(first.path[:6], "blobs/")
            written = [f for _, _, files in os.walk(tmp) for f in files]
            self.assertEqual(len(written), 1)

    def test_manifest_roundtrip_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "manifest.jsonl")
            manifest = Manifest(path)
            item = Item(source="deviantart", page_url="https://d/art/1", title="One")
            media = MediaRef("https://cdn/1.jpg")
            manifest.append(
                GatherRecord(item=item, media=media, blob=None, gathered_at="2025-01-01T00:00:00+00:00")
            )
            self.assertTrue(manifest.has_media("https://cdn/1.jpg"))

            reopened = Manifest(path)
            self.assertTrue(reopened.has_page("https://d/art/1"))
            self.assertTrue(reopened.has_media("https://cdn/1.jpg"))
            self.assertFalse(reopened.has_media("https://cdn/2.jpg"))

            rows = list(reopened.read())
            self.assertEqual(rows[0]["title"], "One")
            self.assertEqual(json.loads(json.dumps(rows[0]))["source"], "deviantart")

    def test_failed_records_are_retried_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "manifest.jsonl")
            manifest = Manifest(path)
            manifest.append(
                GatherRecord(
                    item=Item(source="s", page_url="https://d/art/9"),
                    media=MediaRef("https://cdn/9.jpg"),
                    blob=None,
                    gathered_at="2025-01-01T00:00:00+00:00",
                    error="HTTP 503",
                )
            )
            self.assertFalse(Manifest(path).has_media("https://cdn/9.jpg"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
