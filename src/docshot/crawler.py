"""Walk a site with Playwright and capture screenshots of every section.

The crawl is breadth first from the start URL and stays on the same origin.
On each page it:

1. waits for the page to settle and takes a full-page screenshot,
2. clicks in-page controls (tabs, accordions, disclosure buttons) and takes a
   screenshot of each revealed state,
3. records headings and control labels so the writer can use exact UI wording,
4. queues the page's links for the next level, including pages that are only
   reachable by clicking (menus, JS buttons; see `discovery.py`).

Pages whose URLs differ only by an id (`/item?id=4`, `/item?id=7`) are treated
as one screen and crawled once, unless `all_variants` is set.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque
from collections.abc import Callable

from playwright.async_api import Browser, Page, async_playwright
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from .config import CrawlConfig
from .discovery import discover_click_targets
from .images import split_tall_image
from .models import CrawlManifest, Screenshot, Section
from .urls import is_crawlable, normalize, origin_of, slugify, url_template

log = logging.getLogger(__name__)

# Collects text the writer can quote: headings and the labels of controls.
_OUTLINE_JS = """
() => {
  const text = el => (el.getAttribute('aria-label') || el.innerText || el.value ||
                      el.placeholder || '').replace(/\\s+/g, ' ').trim();
  const uniq = xs => [...new Set(xs.filter(x => x && x.length <= 80))];
  const headings = uniq([...document.querySelectorAll('h1, h2, h3')].map(text));
  const controls = uniq([...document.querySelectorAll(
      'button, [role=button], [role=tab], nav a, label, summary, input[type=submit]'
  )].map(text));
  return { headings: headings.slice(0, 40), controls: controls.slice(0, 80) };
}
"""

# Tags each visible element that matches the selectors with a stable index so
# it can be clicked later even after the DOM changes around it.
_TAG_INTERACTIONS_JS = """
([selectors, limit, skipPatterns]) => {
  const skip = skipPatterns.map(p => new RegExp(p, 'i'));
  const seen = new Set();
  const out = [];
  for (const sel of selectors) {
    for (const el of document.querySelectorAll(sel)) {
      if (seen.has(el) || out.length >= limit) continue;
      seen.add(el);
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (el.closest('a[href]')) continue;  // links are crawled as pages instead
      if (el.getAttribute('aria-selected') === 'true') continue;  // already showing
      const label = (el.getAttribute('aria-label') || el.innerText || '')
                      .replace(/\\s+/g, ' ').trim().slice(0, 60);
      if (!label || skip.some(re => re.test(label))) continue;
      const id = String(out.length);
      el.setAttribute('data-docshot-i', id);
      out.push({ id, label });
    }
  }
  return out;
}
"""

_LINKS_JS = "() => [...document.querySelectorAll('a[href]')].map(a => a.href)"

ProgressFn = Callable[[str], None]


async def crawl(config: CrawlConfig, on_progress: ProgressFn | None = None) -> CrawlManifest:
    """Crawl `config.start_url` and write screenshots plus a manifest to `config.output_dir`."""
    notify = on_progress or (lambda msg: log.info(msg))
    shots_dir = config.output_dir / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    origin = origin_of(config.start_url)
    start = normalize(config.start_url)
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    seen: set[str] = {start}
    seen_templates: set[str] = {url_template(start)}
    probed: set[str] = set()
    slugs: set[str] = set()
    sections: list[Section] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=config.headless, channel=config.browser_channel)
        try:
            context = await _new_context(browser, config)
            # Clicks can open new tabs (target=_blank, window.open). Close them
            # so the crawl stays on one page.
            page = await context.new_page()
            context.on("page", lambda popup: popup != page and asyncio.ensure_future(popup.close()))
            page.set_default_timeout(config.navigation_timeout_ms)

            while queue and len(sections) < config.max_pages:
                url, depth = queue.popleft()
                notify(f"[{len(sections) + 1}/{config.max_pages}] {url}")
                try:
                    section, links = await _capture_page(page, url, depth, config, slugs)
                    if depth < config.max_depth:
                        links += await _discover(page, url, config, probed)
                except (PlaywrightError, PlaywrightTimeout) as exc:
                    notify(f"  skipped: {exc.message.splitlines()[0]}")
                    continue
                sections.append(section)

                if depth >= config.max_depth:
                    continue
                for link in links:
                    link = normalize(link)
                    if link in seen:
                        continue
                    if not is_crawlable(link, origin, config.include, config.exclude):
                        continue
                    seen.add(link)
                    template = url_template(link)
                    if template in seen_templates and not config.all_variants:
                        continue
                    seen_templates.add(template)
                    queue.append((link, depth + 1))
        finally:
            await browser.close()

    manifest = CrawlManifest(start_url=config.start_url, sections=sections)
    manifest.save(config.output_dir)
    return manifest


async def _new_context(browser: Browser, config: CrawlConfig):
    return await browser.new_context(
        viewport={"width": config.viewport_width, "height": config.viewport_height},
        storage_state=str(config.storage_state) if config.storage_state else None,
    )


async def _goto(page: Page, url: str, config: CrawlConfig) -> None:
    await page.goto(url, wait_until="domcontentloaded")
    # Pages with polling or websockets never go idle; the DOM is enough then.
    with contextlib.suppress(PlaywrightTimeout):
        await page.wait_for_load_state("networkidle", timeout=5_000)
    await page.wait_for_timeout(config.settle_ms)


async def _capture_page(
    page: Page, url: str, depth: int, config: CrawlConfig, slugs: set[str]
) -> tuple[Section, list[str]]:
    await _goto(page, url, config)
    slug = slugify(page.url, slugs)
    shots_dir = config.output_dir / "screenshots"

    title = (await page.title()).strip() or slug
    outline = await page.evaluate(_OUTLINE_JS)
    links: list[str] = await page.evaluate(_LINKS_JS)

    screenshots: list[Screenshot] = []
    full = shots_dir / f"{slug}.png"
    await page.screenshot(path=str(full), full_page=True)
    for i, tile in enumerate(split_tall_image(full, config.max_tile_height)):
        caption = "Page on load" if i == 0 else f"Page on load (continued, part {i + 1})"
        screenshots.append(Screenshot(path=_rel(tile, config), caption=caption))

    screenshots += await _capture_interactions(page, url, slug, config)

    section = Section(
        slug=slug,
        url=page.url,
        title=title,
        depth=depth,
        headings=outline["headings"],
        controls=outline["controls"],
        screenshots=screenshots,
    )
    return section, links


async def _capture_interactions(
    page: Page, url: str, slug: str, config: CrawlConfig
) -> list[Screenshot]:
    if config.max_interactions_per_page <= 0:
        return []
    targets = await page.evaluate(
        _TAG_INTERACTIONS_JS,
        [
            list(config.interaction_selectors),
            config.max_interactions_per_page,
            config.skip_labels,
        ],
    )
    shots: list[Screenshot] = []
    for n, target in enumerate(targets, start=1):
        locator = page.locator(f'[data-docshot-i="{target["id"]}"]')
        try:
            await locator.scroll_into_view_if_needed(timeout=2_000)
            await locator.click(timeout=3_000)
        except (PlaywrightError, PlaywrightTimeout):
            continue
        await page.wait_for_timeout(config.settle_ms)

        if normalize(page.url) == normalize(url):
            path = config.output_dir / "screenshots" / f"{slug}-click{n}.png"
            await page.screenshot(path=str(path))
            caption = f'After clicking "{target["label"]}"'
            shots.append(Screenshot(path=_rel(path, config), caption=caption))
        # Otherwise the control navigated away; that page is crawled on its own.

        if n < len(targets):
            # Start each click from a clean page so an open modal or menu from
            # the previous click can't cover the next control.
            await _goto(page, url, config)
            await page.evaluate(
                _TAG_INTERACTIONS_JS,
                [
                    list(config.interaction_selectors),
                    config.max_interactions_per_page,
                    config.skip_labels,
                ],
            )
    return shots


async def _discover(page: Page, url: str, config: CrawlConfig, probed: set[str]) -> list[str]:
    """Pages reached by clicking menus and JS-driven controls on `url`."""

    async def reload() -> None:
        await _goto(page, url, config)

    try:
        return await discover_click_targets(
            page,
            url,
            reload,
            skip_labels=config.skip_labels,
            max_probes=config.max_probes_per_page,
            probed=probed,
            page_key=url_template(url),
        )
    except (PlaywrightError, PlaywrightTimeout) as exc:
        log.warning("Click discovery failed on %s: %s", url, exc.message.splitlines()[0])
        return []


def _rel(path, config: CrawlConfig) -> str:
    return path.relative_to(config.output_dir).as_posix()
