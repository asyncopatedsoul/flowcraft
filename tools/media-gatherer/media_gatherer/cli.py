"""Command line interface: `python -m media_gatherer ...`."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Optional

from .fetch import DEFAULT_USER_AGENT, Fetcher
from .gather import Gatherer, GatherOptions
from .models import GatherRecord
from .sources import BY_NAME


def _add_common_args(gather: argparse.ArgumentParser) -> None:
    gather.add_argument("url", help="collection, feed, profile or page URL")
    gather.add_argument("-o", "--out", default="./media-out", help="output directory")
    gather.add_argument("-n", "--limit", type=int, default=None, help="stop after N items")
    gather.add_argument(
        "--source",
        choices=sorted(BY_NAME),
        default=None,
        help="force an adapter instead of auto-detecting",
    )
    gather.add_argument(
        "--no-resume",
        action="store_true",
        help="re-fetch media already recorded in the manifest",
    )
    gather.add_argument(
        "--no-thumbnails",
        action="store_true",
        help="skip items that only offer a thumbnail",
    )
    gather.add_argument(
        "--da-scope",
        choices=("favby", "gallery"),
        default="favby",
        help="what a bare DeviantArt profile URL means (default: favourites)",
    )
    gather.add_argument(
        "--html-mode",
        choices=("page", "links"),
        default="page",
        help="generic adapter: one page, or follow its links one level (default: page)",
    )
    gather.add_argument("--any-host", action="store_true",
                        help="in --html-mode links, follow off-host links too")
    gather.add_argument("--delay", type=float, default=1.0,
                        help="minimum seconds between requests per host (default: 1.0)")
    gather.add_argument("--timeout", type=float, default=30.0, help="per-request timeout")
    gather.add_argument("--retries", type=int, default=3, help="retries per request")
    gather.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    gather.add_argument(
        "--ignore-robots",
        action="store_true",
        help="do not consult robots.txt (only for content you are permitted to fetch)",
    )
    gather.add_argument("--cache-dir", default=None,
                        help="cache HTTP responses here to make reruns cheap")
    gather.add_argument("-v", "--verbose", action="store_true")
    gather.add_argument("-q", "--quiet", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="media-gatherer",
        description="Gather media from public websites and APIs into a content-addressed store.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gather = sub.add_parser("gather", help="fetch media from a target URL")
    _add_common_args(gather)
    gather.add_argument(
        "--dry-run",
        action="store_true",
        help="resolve items and media URLs, download nothing",
    )

    plan = sub.add_parser("plan", help="show what a target resolves to (downloads nothing)")
    _add_common_args(plan)

    sub.add_parser("sources", help="list available source adapters")
    return parser


def _configure_logging(verbose: bool, quiet: bool) -> None:
    level = logging.DEBUG if verbose else (logging.WARNING if quiet else logging.INFO)
    logging.basicConfig(level=level, format="%(levelname)-7s %(message)s", stream=sys.stderr)


def _print_record(record: GatherRecord) -> None:
    if record.error:
        print(f"!  {record.item.page_url}  ({record.error})")
        return
    media_url = record.media.url if record.media else "-"
    if record.blob:
        print(f"✓  {record.blob.path}  ←  {media_url}")
    else:
        print(f"·  {record.item.page_url}\n     → {media_url}")


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "sources":
        for name, cls in sorted(BY_NAME.items()):
            doc = (cls.__doc__ or "").strip().splitlines()
            print(f"{name:12} {doc[0] if doc else ''}")
        return 0

    _configure_logging(args.verbose, args.quiet)

    fetcher = Fetcher(
        user_agent=args.user_agent,
        delay=args.delay,
        timeout=args.timeout,
        retries=args.retries,
        respect_robots=not args.ignore_robots,
        cache_dir=args.cache_dir,
    )

    options = GatherOptions(
        out_dir=args.out,
        limit=args.limit,
        dry_run=args.command == "plan" or getattr(args, "dry_run", False),
        resume=not args.no_resume,
        thumbnails_ok=not args.no_thumbnails,
        source=args.source,
        source_options={
            "da_scope": args.da_scope,
            "html_mode": args.html_mode,
            "same_host": not args.any_host,
        },
    )

    gatherer = Gatherer(fetcher, options)
    try:
        stats = gatherer.run(args.url, on_record=_print_record)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted; manifest is safe to resume from", file=sys.stderr)
        return 130

    print(f"\n{stats.summary()}", file=sys.stderr)
    if not options.dry_run:
        print(f"manifest: {os.path.join(os.path.abspath(options.out_dir), 'manifest.jsonl')}",
              file=sys.stderr)
    if stats.items == 0:
        print("no items found — try --verbose, or --source to force an adapter",
              file=sys.stderr)
        return 1
    return 0


def dump_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
