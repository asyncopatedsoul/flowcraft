# media-gatherer

Collect media from public websites and APIs into a content-addressed store with a
provenance manifest. Standard library only — Python 3.10+, no install, no API keys.

It follows Alluvium's capture rules ([`../../alluvium/03-capture-and-collect.md`](../../alluvium/03-capture-and-collect.md)):
originals are immutable and addressed by content hash, identical bytes dedupe to one
file, and every gather event is an append-only manifest line carrying where the bytes
came from.

## Quick start

```bash
cd tools/media-gatherer

# See what a target resolves to — item links and the main-image URL for each. No downloads.
python3 -m media_gatherer plan https://www.deviantart.com/spiritbalm -n 5

# Fetch the main image behind every item in that collection.
python3 -m media_gatherer gather https://www.deviantart.com/spiritbalm -o ./media-out

python3 -m media_gatherer sources     # list adapters
python3 -m unittest discover -s tests # 41 tests, all offline
```

Output layout:

```
media-out/
  manifest.jsonl                      # one JSON line per gather event
  blobs/38/38242a66…ffea01.jpg        # blobs/<first 2 hex>/<sha256><ext>
```

A manifest line:

```json
{"gathered_at":"2026-07-28T14:53:03+00:00","source":"deviantart",
 "page_url":"https://www.deviantart.com/kelpwright/art/Tidepool-Study-901234567",
 "title":"Tidepool Study","author":"kelpwright","rights":"Copyright kelpwright",
 "media_url":"https://images-wixmp…/tidepool.jpg","media_origin":"media:content",
 "width":1900,"height":2400,
 "sha256":"…","path":"blobs/…jpg","bytes":2439,"content_type":"image/jpeg","deduped":false,
 "extra":{"collection":"favby:spiritbalm"}}
```

Re-running is safe: media URLs already in the manifest are skipped (`--no-resume` to
force), and identical bytes from different pages collapse to one blob.

## Sources

| Adapter | Claims | How it gets media |
|---|---|---|
| `deviantart` | `*.deviantart.com` | public RSS backend + oEmbed (below) |
| `rss` | `*.xml`, `*.rss`, `*.atom`, `/feed`, `/rss` | RSS 2.0 / Atom with Media RSS `media:content`, `media:thumbnail`, `enclosure` |
| `html` | anything else | `og:image` → `twitter:image` → `link rel=image_src` → JSON-LD `image` → `<img>`/`srcset` |

`--source NAME` forces an adapter; otherwise the first one that claims the URL wins.

### DeviantArt

Two public endpoints, neither of which needs an account or an API key:

- `backend.deviantart.com/rss.xml?type=deviation&q=<query>` — the deviation feed.
  Queries used: `favby:user`, `favby:user/<folder-id>`, `gallery:user`,
  `gallery:user/<folder-id>`. Each entry carries `media:content` (the full view) plus
  `media:thumbnail`s, so a whole collection resolves to main-image URLs without loading a
  single rendered page. Paginated 60 at a time via `offset`.
- `backend.deviantart.com/oembed?url=<deviation>` — per-deviation resolution, used for
  single `/art/` links and as the fallback when a folder has no feed.

URL shapes understood:

| URL | Resolves to |
|---|---|
| `/spiritbalm` | `favby:spiritbalm` (override with `--da-scope gallery`) |
| `/spiritbalm/favourites/all` (or `/favorites`) | `favby:spiritbalm` |
| `/spiritbalm/favourites/78945612/seascapes` | `favby:spiritbalm/78945612` |
| `/spiritbalm/gallery/11223344/prints` | `gallery:spiritbalm/11223344` |
| `/kelpwright/art/Tidepool-Study-901234567` | that one deviation, via oEmbed |

A bare profile URL has no single obvious meaning, so it defaults to that user's
**favourites** — the collection a profile link is usually shared for.

The main `www.deviantart.com` site is a JavaScript app behind a bot filter; scraping it is
unreliable and unfriendly, which is why the adapter uses the documented endpoints instead.
Private collections and higher rate limits would need DeviantArt's OAuth API — deliberately
out of scope for a public-source gatherer.

### Generic pages

```bash
# one page's main image
python3 -m media_gatherer gather https://example.org/works/harbour

# an index page: follow each same-host link one level and take its main image
python3 -m media_gatherer gather https://example.org/gallery --html-mode links
```

## Being a good citizen

- **robots.txt is respected** by default, per host, for the configured user agent.
  `--ignore-robots` exists for content you are permitted to fetch; it is off by default.
- **One request per host per second** by default (`--delay`), never concurrent.
- **Retries** with exponential backoff on 408/429/5xx, honouring `Retry-After`, capped at 60s.
- **Identifying user agent**, overridable with `--user-agent`.
- `--cache-dir` caches responses so reruns and experiments do not re-hit the origin.
- Only public, unauthenticated endpoints are used. The manifest records `author` and
  `rights` where the source publishes them — gathering is not licensing, and redistributing
  someone else's artwork is a separate question the manifest is there to help you answer.

## Options worth knowing

| Flag | Effect |
|---|---|
| `-n/--limit N` | stop after N items |
| `--dry-run` / `plan` | resolve items and media URLs, download nothing |
| `--no-resume` | re-fetch media already in the manifest |
| `--no-thumbnails` | skip items that only offer a thumbnail |
| `--delay`, `--timeout`, `--retries` | politeness and resilience |
| `-v` / `-q` | verbose / warnings-only |

## Library use

```python
from media_gatherer import Fetcher, Gatherer, GatherOptions

gatherer = Gatherer(Fetcher(delay=1.0), GatherOptions(out_dir="./media-out", limit=20))
stats = gatherer.run("https://www.deviantart.com/spiritbalm")
print(stats.summary())
```

`Gatherer.iter_items(url)` yields `Item`s (page URL, title, author, rights, ranked
`MediaRef`s) if you only want resolution and intend to do your own fetching.

## Adding a source

Subclass `Source` in `media_gatherer/sources/`, implement `handles(url)` and
`items(url, limit)` yielding `Item`s, and add the class to `REGISTRY` ahead of
`HtmlSource`. Prefer a documented feed or API over parsing rendered HTML.

## Tests

```bash
python3 -m unittest discover -s tests
```

41 tests, no network required: URL/feed/HTML parsing against fixtures, plus end-to-end
runs (including the DeviantArt path, with the backend pointed at a throwaway
`127.0.0.1` server) covering robots enforcement, caching, resume, content-addressed
dedup, and the size/content-type guards.
