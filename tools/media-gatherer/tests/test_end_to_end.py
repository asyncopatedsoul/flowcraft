"""End-to-end tests against a throwaway HTTP server on 127.0.0.1.

These exercise the real `Fetcher` (robots.txt, retries, gzip, redirects), the real gather
loop, and the real blob store — no network egress required.
"""

from __future__ import annotations

import http.server
import json
import os
import struct
import sys
import tempfile
import threading
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from media_gatherer.fetch import FetchError, Fetcher  # noqa: E402
from media_gatherer.gather import Gatherer, GatherOptions  # noqa: E402
from media_gatherer.sources import deviantart  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def make_png(width: int = 8, height: int = 8, pad: int = 2048) -> bytes:
    """A valid PNG, padded with a tEXt chunk so it clears the min-bytes floor."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + bytes([(x * 7 + y * 13) % 256 for x in range(width)] * 3)
                   for y in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"tEXt", b"pad\x00" + b"x" * pad)
        + chunk(b"IEND", b"")
    )


PNG_A = make_png(8, 8)
PNG_B = make_png(16, 16)


def read_fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as fh:
        return fh.read()


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: dict[str, tuple[str, bytes]] = {}
    hits: dict[str, int] = {}

    def do_GET(self):  # noqa: N802 - stdlib naming
        path = self.path.split("?")[0]
        _Handler.hits[path] = _Handler.hits.get(path, 0) + 1
        if path not in self.routes:
            self.send_error(404, "not found")
            return
        content_type, body = self.routes[path]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence the test server
        pass


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        base = cls.base
        rss = read_fixture("deviantart_favby.xml").replace(
            "https://images-wixmp.example", base
        )
        page = read_fixture("page_og.html").replace("https://cdn.example.org", base)
        index = f"""<!doctype html><html><body>
            <a href="{base}/works/a.html">A</a>
            <a href="{base}/works/b.html">B</a>
            <a href="{base}/private/secret.html">private</a>
        </body></html>"""
        work = """<!doctype html><html><head><title>{t}</title>
            <meta property="og:image" content="{base}/f/full/{img}"></head><body></body></html>"""

        _Handler.routes = {
            "/robots.txt": ("text/plain", b"User-agent: *\nDisallow: /private\n"),
            "/rss.xml": ("application/rss+xml", rss.encode("utf-8")),
            "/f/full/tidepool.jpg": ("image/jpeg", PNG_A),
            "/f/full/signal.png": ("image/png", PNG_B),
            "/f/thumb150/tidepool.jpg": ("image/jpeg", PNG_A),
            "/f/thumb300/tidepool.jpg": ("image/jpeg", PNG_A),
            "/f/thumb150/signal.png": ("image/png", PNG_B),
            "/index.html": ("text/html", index.encode("utf-8")),
            "/works/a.html": (
                "text/html",
                work.format(t="A", base=base, img="tidepool.jpg").encode("utf-8"),
            ),
            "/works/b.html": (
                "text/html",
                work.format(t="B", base=base, img="signal.png").encode("utf-8"),
            ),
            "/private/secret.html": ("text/html", b"<html></html>"),
            "/page.html": ("text/html", page.encode("utf-8")),
            "/img/harbour-full.jpg": ("image/jpeg", PNG_A),
            "/tiny.png": ("image/png", make_png(2, 2, pad=0)),
            # an HTML error page served under an image URL, large enough that the
            # size guard is not what rejects it
            "/not-an-image.jpg": ("text/html", b"<html>error page" + b" " * 2048 + b"</html>"),
        }
        _Handler.hits = {}

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def fetcher(self, **kw) -> Fetcher:
        kw.setdefault("delay", 0.0)
        kw.setdefault("timeout", 10.0)
        return Fetcher(**kw)


class FetcherBehaviour(ServerCase):
    def test_robots_allows_and_blocks(self):
        f = self.fetcher()
        self.assertTrue(f.allowed(f"{self.base}/works/a.html"))
        self.assertFalse(f.allowed(f"{self.base}/private/secret.html"))
        with self.assertRaises(FetchError) as ctx:
            f.get(f"{self.base}/private/secret.html")
        self.assertIn("robots", str(ctx.exception))

    def test_ignore_robots_flag(self):
        f = self.fetcher(respect_robots=False)
        self.assertEqual(f.get(f"{self.base}/private/secret.html").status, 200)

    def test_404_raises_with_status(self):
        with self.assertRaises(FetchError) as ctx:
            self.fetcher(retries=0).get(f"{self.base}/nope.html")
        self.assertEqual(ctx.exception.status, 404)

    def test_disk_cache_avoids_second_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = self.fetcher(cache_dir=tmp)
            url = f"{self.base}/page.html"
            before = _Handler.hits.get("/page.html", 0)
            f.get(url)
            f.get(url)
            self.assertEqual(_Handler.hits.get("/page.html", 0), before + 1)


class DeviantArtEndToEnd(ServerCase):
    """The DeviantArt path, with the public backend pointed at the local server."""

    def setUp(self):
        self._real_endpoint = deviantart.RSS_ENDPOINT
        deviantart.RSS_ENDPOINT = f"{self.base}/rss.xml"

    def tearDown(self):
        deviantart.RSS_ENDPOINT = self._real_endpoint

    def _run(self, tmp, **opts):
        options = GatherOptions(
            out_dir=tmp,
            source_options={"da_scope": "favby"},
            **opts,
        )
        gatherer = Gatherer(self.fetcher(), options)
        stats = gatherer.run("https://www.deviantart.com/spiritbalm")
        return stats, gatherer

    def test_gathers_main_images_from_a_favourites_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats, gatherer = self._run(tmp)
            # 3 feed items: two images stored, one journal with no media.
            self.assertEqual(stats.items, 3)
            self.assertEqual(stats.stored, 2)
            self.assertEqual(stats.skipped, 1)
            self.assertEqual(stats.failed, 0)

            rows = list(gatherer.manifest.read())
            self.assertEqual(len(rows), 3)
            stored = [r for r in rows if r.get("sha256")]
            self.assertEqual(
                sorted(r["media_url"] for r in stored),
                sorted([f"{self.base}/f/full/signal.png", f"{self.base}/f/full/tidepool.jpg"]),
            )
            # full-view images were chosen over the thumbnails in the same feed item
            self.assertTrue(all("thumb" not in r["media_url"] for r in stored))

            first = next(r for r in stored if r["title"] == "Tidepool Study")
            self.assertEqual(first["author"], "kelpwright")
            self.assertEqual(first["rights"], "Copyright kelpwright")
            self.assertEqual(first["media_origin"], "media:content")
            self.assertEqual(first["extra"]["collection"], "favby:spiritbalm")
            self.assertTrue(os.path.exists(os.path.join(tmp, first["path"])))
            self.assertEqual(
                json.loads(json.dumps(first))["width"], 1900
            )

            failed = next(r for r in rows if r.get("error"))
            self.assertEqual(failed["error"], "no media candidates")

    def test_limit_stops_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats, _ = self._run(tmp, limit=1)
            self.assertEqual(stats.items, 1)
            self.assertEqual(stats.stored, 1)

    def test_dry_run_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats, _ = self._run(tmp, dry_run=True)
            self.assertEqual(stats.items, 3)
            self.assertEqual(stats.stored, 0)
            self.assertFalse(os.path.exists(os.path.join(tmp, "manifest.jsonl")))
            self.assertEqual(os.listdir(os.path.join(tmp, "blobs")), [])

    def test_resume_skips_already_gathered_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, _ = self._run(tmp)
            self.assertEqual(first.stored, 2)
            second, gatherer = self._run(tmp)
            self.assertEqual(second.stored, 0)
            self.assertEqual(second.skipped, 3)
            # Nothing was re-downloaded. The manifest is an append-only event log, so
            # the media-less journal is re-observed; the two images are not re-recorded.
            rows = list(gatherer.manifest.read())
            self.assertEqual(len([r for r in rows if r.get("sha256")]), 2)
            self.assertEqual(len([r for r in rows if r.get("error")]), 2)


class GenericHtmlEndToEnd(ServerCase):
    def test_single_page_picks_og_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            options = GatherOptions(out_dir=tmp, source="html")
            gatherer = Gatherer(self.fetcher(), options)
            stats = gatherer.run(f"{self.base}/page.html")
            self.assertEqual(stats.stored, 1)
            row = list(gatherer.manifest.read())[0]
            self.assertEqual(row["media_url"], f"{self.base}/img/harbour-full.jpg")
            self.assertEqual(row["media_origin"], "og:image")
            self.assertEqual(row["title"], "Harbour at Dusk — Example Gallery")

    def test_links_mode_follows_one_level_and_dedupes_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            options = GatherOptions(
                out_dir=tmp,
                source="html",
                source_options={"html_mode": "links", "same_host": True},
            )
            gatherer = Gatherer(self.fetcher(), options)
            stats = gatherer.run(f"{self.base}/index.html")
            # /private/secret.html is disallowed by robots and never fetched
            self.assertEqual(stats.items, 2)
            self.assertEqual(stats.stored, 2)
            pages = sorted(r["page_url"] for r in gatherer.manifest.read())
            self.assertEqual(
                pages, [f"{self.base}/works/a.html", f"{self.base}/works/b.html"]
            )

    def test_identical_bytes_dedupe_to_one_blob(self):
        with tempfile.TemporaryDirectory() as tmp:
            options = GatherOptions(out_dir=tmp, source="html", resume=False)
            gatherer = Gatherer(self.fetcher(), options)
            gatherer.run(f"{self.base}/works/a.html")
            gatherer.run(f"{self.base}/page.html")  # different page, same image bytes
            self.assertEqual(gatherer.stats.stored, 1)
            self.assertEqual(gatherer.stats.deduped, 1)
            blobs = [f for _, _, files in os.walk(os.path.join(tmp, "blobs")) for f in files]
            self.assertEqual(len(blobs), 1)


class Guards(ServerCase):
    def _gather_one(self, tmp, url, **opts):
        options = GatherOptions(out_dir=tmp, source="html", **opts)
        gatherer = Gatherer(self.fetcher(), options)
        item_url = url
        from media_gatherer.models import Item, MediaRef

        item = Item(source="html", page_url=item_url, media=[MediaRef(url)])
        return gatherer, gatherer._handle(item)

    def test_tiny_response_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            gatherer, record = self._gather_one(tmp, f"{self.base}/tiny.png")
            self.assertIn("too small", record.error)
            self.assertEqual(gatherer.stats.stored, 0)

    def test_wrong_content_type_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            gatherer, record = self._gather_one(tmp, f"{self.base}/not-an-image.jpg")
            self.assertIn("unexpected content-type", record.error)
            self.assertEqual(gatherer.stats.stored, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
