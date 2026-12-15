"""Settings for a crawl and for article generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .discovery import DEFAULT_SKIP_LABELS

DEFAULT_MODEL = "claude-opus-5-5"

# Elements that usually reveal more of the *same* page when clicked: tabs,
# accordions, disclosure buttons. Clicking these lets us capture states a
# plain page screenshot would miss.
DEFAULT_INTERACTION_SELECTORS: tuple[str, ...] = (
    "[role=tab]",
    "details > summary",
    "button[aria-expanded=false]",
    "button[aria-controls]",
    # Menu buttons, so the help article can show what's inside the menu.
    "button[aria-haspopup]",
    "button[id*=menu i]",
    "button[class*=menu i]",
    "button[class*=burger i]",
    "button[aria-label*=menu i]",
)


@dataclass
class CrawlConfig:
    start_url: str
    output_dir: Path
    max_pages: int = 20
    max_depth: int = 2
    include: list[str] = field(default_factory=list)
    """Regexes; when set, a URL must match at least one to be crawled."""
    exclude: list[str] = field(default_factory=list)
    """Regexes; a URL matching any of these is skipped (e.g. logout links)."""
    viewport_width: int = 1280
    viewport_height: int = 800
    max_interactions_per_page: int = 6
    interaction_selectors: tuple[str, ...] = DEFAULT_INTERACTION_SELECTORS
    max_probes_per_page: int = 12
    """Buttons and JS links to click per page looking for more pages (0 to turn off)."""
    skip_labels: list[str] = field(default_factory=lambda: list(DEFAULT_SKIP_LABELS))
    """Regexes; controls whose label matches are never clicked (logout, delete, ...)."""
    all_variants: bool = False
    """Crawl every `/item?id=N` instead of one page per URL pattern."""
    max_tile_height: int = 1600
    """Full-page screenshots taller than this are split into tiles so the
    model gets readable images instead of one downscaled strip."""
    storage_state: Path | None = None
    """Playwright storage-state file, for crawling behind a login."""
    browser_channel: str | None = None
    """Use an installed browser such as "chrome" instead of Playwright's bundled one."""
    headless: bool = True
    navigation_timeout_ms: int = 20_000
    settle_ms: int = 400
    """Pause after navigation and clicks so animations finish."""


@dataclass
class WriterConfig:
    model: str = DEFAULT_MODEL
    effort: str = "medium"
    max_images_per_section: int = 8
    concurrency: int = 3
    product_name: str | None = None
    audience: str = "end users of the product who are not technical"
