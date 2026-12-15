"""URL helpers: normalising, scoping and turning URLs into file-safe slugs."""

from __future__ import annotations

import re
from urllib.parse import urldefrag, urlparse, urlunparse

_SKIP_SCHEMES = ("mailto:", "tel:", "javascript:", "data:")
_SKIP_EXTENSIONS = (
    ".pdf",
    ".zip",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".mp4",
    ".css",
    ".js",
)


def normalize(url: str) -> str:
    """Drop the fragment and a trailing slash so one page has one key."""
    url, _ = urldefrag(url)
    parts = urlparse(url)
    path = parts.path.rstrip("/") or "/"
    return urlunparse((parts.scheme, parts.netloc.lower(), path, "", parts.query, ""))


def is_crawlable(
    url: str, origin: str, include: list[str] | None = None, exclude: list[str] | None = None
) -> bool:
    if url.lower().startswith(_SKIP_SCHEMES):
        return False
    parts = urlparse(url)
    if parts.scheme not in ("http", "https", "file"):
        return False
    if f"{parts.scheme}://{parts.netloc}".lower() != origin.lower():
        return False
    if parts.path.lower().endswith(_SKIP_EXTENSIONS):
        return False
    if exclude and any(re.search(p, url) for p in exclude):
        return False
    return not include or any(re.search(p, url) for p in include)


def origin_of(url: str) -> str:
    parts = urlparse(url)
    return f"{parts.scheme}://{parts.netloc}"


def slugify(url: str, taken: set[str] | None = None) -> str:
    """Turn a URL into a short unique slug such as `settings-billing`."""
    parts = urlparse(url)
    raw = parts.path
    if parts.query:
        raw += "-" + parts.query
    raw = re.sub(r"\.(html?|php|aspx?)$", "", raw.strip("/"), flags=re.I)
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")[:60] or "home"
    if taken is not None:
        base, n = slug, 2
        while slug in taken:
            slug, n = f"{base}-{n}", n + 1
        taken.add(slug)
    return slug
