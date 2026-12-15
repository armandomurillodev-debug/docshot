"""Command line interface.

docshot run   https://app.example.com -o docs-out     # crawl, then write articles
docshot crawl https://app.example.com -o docs-out     # screenshots only, no API calls
docshot write docs-out                                # articles from an earlier crawl
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .config import DEFAULT_MODEL, CrawlConfig, WriterConfig
from .crawler import crawl
from .discovery import DEFAULT_SKIP_LABELS
from .models import CrawlManifest
from .render import write_markdown
from .writer import write_articles


def _print(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _add_crawl_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("url", help="Page to start crawling from.")
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("docs-out"),
        help="Output folder (default: docs-out).",
    )
    p.add_argument("--max-pages", type=int, default=20, help="Stop after this many pages.")
    p.add_argument("--max-depth", type=int, default=2, help="How many links deep to follow.")
    p.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="REGEX",
        help="Only crawl URLs matching this. Repeatable.",
    )
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="REGEX",
        help="Skip URLs matching this, e.g. 'logout'. Repeatable.",
    )
    p.add_argument(
        "--max-clicks",
        type=int,
        default=6,
        help="Tabs/accordions to click per page (0 to disable).",
    )
    p.add_argument(
        "--max-probes",
        type=int,
        default=12,
        help="Buttons/JS links to click per page looking for more pages (0 to disable).",
    )
    p.add_argument(
        "--skip-label",
        action="append",
        default=[],
        metavar="REGEX",
        help="Never click controls whose label matches (adds to the built-in "
        "list: logout, reset, delete, pay, ...). Repeatable.",
    )
    p.add_argument(
        "--all-variants",
        action="store_true",
        help="Crawl every /item?id=N page instead of one per URL pattern.",
    )
    p.add_argument("--viewport", default="1280x800", help="Browser size, WIDTHxHEIGHT.")
    p.add_argument(
        "--auth",
        type=Path,
        metavar="STATE.json",
        help="Playwright storage state for crawling behind a login.",
    )
    p.add_argument("--channel", help='Use an installed browser, e.g. "chrome" or "msedge".')
    p.add_argument("--headed", action="store_true", help="Show the browser while crawling.")


def _add_write_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--model", default=DEFAULT_MODEL, help=f"Claude model (default: {DEFAULT_MODEL})."
    )
    p.add_argument(
        "--effort",
        default="medium",
        choices=["low", "medium", "high", "xhigh", "max"],
        help="How hard the model thinks (default: medium).",
    )
    p.add_argument("--product", help="Product name to use in the articles.")
    p.add_argument(
        "--audience",
        default="end users of the product who are not technical",
        help="Who the articles are for.",
    )
    p.add_argument("--concurrency", type=int, default=3, help="Articles written in parallel.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docshot",
        description="Screenshot a web app with Playwright and have Claude write help articles.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Crawl a site, then write articles.")
    _add_crawl_args(run)
    _add_write_args(run)

    crawl_p = sub.add_parser("crawl", help="Crawl and take screenshots only.")
    _add_crawl_args(crawl_p)

    write = sub.add_parser("write", help="Write articles from an earlier crawl.")
    write.add_argument("output", type=Path, help="Folder that holds manifest.json.")
    _add_write_args(write)
    return parser


def _crawl_config(args: argparse.Namespace) -> CrawlConfig:
    try:
        width, height = (int(x) for x in args.viewport.lower().split("x"))
    except ValueError:
        raise SystemExit(f"--viewport must look like 1280x800, got {args.viewport!r}") from None
    return CrawlConfig(
        start_url=args.url,
        output_dir=args.output,
        max_pages=args.max_pages,
        max_depth=args.max_depth,
        include=args.include,
        exclude=args.exclude,
        max_interactions_per_page=args.max_clicks,
        max_probes_per_page=args.max_probes,
        skip_labels=[*DEFAULT_SKIP_LABELS, *args.skip_label],
        all_variants=args.all_variants,
        viewport_width=width,
        viewport_height=height,
        storage_state=args.auth,
        browser_channel=args.channel,
        headless=not args.headed,
    )


def _writer_config(args: argparse.Namespace) -> WriterConfig:
    return WriterConfig(
        model=args.model,
        effort=args.effort,
        product_name=args.product,
        audience=args.audience,
        concurrency=args.concurrency,
    )


NO_CREDENTIALS = """\
No Anthropic credentials found. Sign in with `ant auth login`, or set ANTHROPIC_API_KEY.
Your screenshots are saved; run `docshot write {output}` once you're signed in."""


async def _write(manifest: CrawlManifest, output: Path, config: WriterConfig) -> int:
    try:
        results = await write_articles(manifest, output, config, on_progress=_print)
    except TypeError as exc:
        # The SDK raises TypeError when it can't find an API key or sign-in.
        if "authentication" not in str(exc):
            raise
        _print(NO_CREDENTIALS.format(output=output))
        return 2
    write_markdown(results, output)
    ok = sum(1 for r in results if r.article)
    _print(f"\n{ok}/{len(results)} articles written to {output / 'articles'}")
    return 0 if ok == len(results) else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command in ("run", "crawl"):
        manifest = asyncio.run(crawl(_crawl_config(args), on_progress=_print))
        shots = sum(len(s.screenshots) for s in manifest.sections)
        _print(
            f"\nCaptured {len(manifest.sections)} sections, {shots} screenshots in {args.output}"
        )
        if args.command == "crawl":
            return 0
        return asyncio.run(_write(manifest, args.output, _writer_config(args)))

    manifest = CrawlManifest.load(args.output)
    return asyncio.run(_write(manifest, args.output, _writer_config(args)))


if __name__ == "__main__":
    raise SystemExit(main())
