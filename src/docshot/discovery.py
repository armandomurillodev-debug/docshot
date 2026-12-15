"""Find pages that are only reachable by clicking, not through <a href> links.

Many apps navigate with JavaScript: a hamburger menu whose items are
`<a href="#">`, product tiles with click handlers, a cart icon with no href.
A link-only crawler never leaves the first page of such an app.

This module "probes" those controls: it reloads the page, clicks one control
(opening a menu first if the control lives inside one), and records the URL
if the click navigated. Probing never clicks controls whose label looks
destructive (log out, reset, delete, pay...) and never submits forms.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from .urls import normalize

log = logging.getLogger(__name__)

DEFAULT_SKIP_LABELS: tuple[str, ...] = (
    r"log ?out",
    r"sign ?out",
    r"reset",
    r"delete",
    r"remove",
    r"destroy",
    r"deactivate",
    r"unsubscribe",
    r"cancel",
    r"archive",
    r"purchase",
    r"\bbuy\b",
    r"\bpay\b",
    r"place order",
    r"\bfinish\b",
    r"\bconfirm\b",
    r"\bsubmit\b",
    r"\bsend\b",
)

# Lists the visible controls that might navigate with JavaScript. Each gets a
# `data-docshot-p` index so it can be clicked by selector, and a `key` that is
# the same for look-alike controls (item_4_title_link / item_0_title_link) so
# only one of a repeated set is probed.
_CANDIDATES_JS = r"""
([skipPatterns, prefix]) => {
  const skip = skipPatterns.map(p => new RegExp(p, 'i'));
  const realHref = a => {
    const h = (a.getAttribute('href') || '').trim();
    return h && h !== '#' && !h.toLowerCase().startsWith('javascript:');
  };
  const labelOf = el => {
    const img = el.querySelector('img[alt]');
    return (el.getAttribute('aria-label') || el.innerText || el.title ||
            (img && img.alt) || el.getAttribute('data-test') ||
            el.getAttribute('data-testid') || el.id || '')
      .replace(/\s+/g, ' ').trim().slice(0, 60);
  };
  const isVisible = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const pageWidth = document.documentElement.scrollWidth;
    if (r.right <= 0 || r.bottom <= 0 || r.left >= pageWidth) return false;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.display === 'none' || Number(s.opacity) === 0) return false;
    if (el.closest('[aria-hidden=true], [inert]')) return false;
    // Off-canvas menus often sit "visible" but under or behind other content.
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (cx >= 0 && cy >= 0 && cx < innerWidth && cy < innerHeight) {
      const hit = document.elementFromPoint(cx, cy);
      if (hit && hit !== el && !el.contains(hit) && !hit.contains(el)) return false;
    }
    return true;
  };
  const els = document.querySelectorAll(
    'a, button, [role=button], [role=link], [role=menuitem], [role=tab], [onclick]');
  const out = [];
  document.querySelectorAll(`[data-docshot-p^="${prefix}"]`)
          .forEach(e => e.removeAttribute('data-docshot-p'));
  for (const el of els) {
    if (el.tagName === 'A' && realHref(el)) continue;  // crawled as a normal link
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    if (el.closest('form') && (el.type === 'submit' || el.matches('input[type=submit]'))) continue;
    if (!isVisible(el)) continue;
    const label = labelOf(el);
    if (!label || skip.some(re => re.test(label) || re.test(el.id || ''))) continue;
    const ident = (el.id || el.getAttribute('data-test') || el.getAttribute('data-testid') ||
                   label).toLowerCase().replace(/\d+/g, '#');
    const text = (el.getAttribute('aria-label') || el.id || el.className || '') + ' ' + label;
    const isButton = el.tagName === 'BUTTON' || el.getAttribute('role') === 'button';
    const isMenuToggle = el.getAttribute('aria-haspopup') !== null ||
      (isButton && /\b(menu|burger|hamburger|nav toggle|drawer)\b/i
        .test(text.replace(/[-_]/g, ' ')));
    const inNav = !!el.closest('nav, header, aside, [role=navigation], [role=menu]');
    const id = prefix + out.length;
    el.setAttribute('data-docshot-p', id);
    out.push({
      id, label, isMenuToggle, inNav,
      key: el.tagName + ':' + ident,
      labelKey: el.tagName + ':' + label.toLowerCase().replace(/\d+/g, '#'),
    });
  }
  return out;
}
"""


@dataclass(frozen=True)
class Candidate:
    id: str
    label: str
    key: str
    label_key: str
    is_menu_toggle: bool
    in_nav: bool


async def list_candidates(page: Page, skip_labels: list[str], prefix: str) -> list[Candidate]:
    raw = await page.evaluate(_CANDIDATES_JS, [skip_labels, prefix])
    return [
        Candidate(r["id"], r["label"], r["key"], r["labelKey"], r["isMenuToggle"], r["inNav"])
        for r in raw
    ]


def label_is_skipped(label: str, skip_labels: list[str]) -> bool:
    return any(re.search(p, label, re.I) for p in skip_labels)


Reload = Callable[[], Awaitable[None]]


async def discover_click_targets(
    page: Page,
    url: str,
    reload: Reload,
    *,
    skip_labels: list[str],
    max_probes: int,
    probed: set[str],
    page_key: str,
) -> list[str]:
    """Click controls on `url` one at a time and return the URLs they lead to.

    `probed` is shared across the crawl: controls in navigation areas (header,
    nav, menus) are probed once per crawl, others once per page template.
    """
    if max_probes <= 0:
        return []
    found: list[str] = []
    start = normalize(url)

    # Plan: (menu toggle or None, candidate) pairs. Menu items come first since
    # menus are where apps keep their main navigation, then header/nav
    # controls, then everything else in page order.
    plan: list[tuple[Candidate | None, Candidate]] = []
    await reload()  # start clean: an earlier step may have left a menu open
    top = await list_candidates(page, skip_labels, "t")

    for toggle in [c for c in top if c.is_menu_toggle][:2]:
        await reload()
        if not await _click_matching(page, toggle, skip_labels, "t"):
            continue
        before = {c.key for c in top}
        for cand in await list_candidates(page, skip_labels, "m"):
            if cand.key not in before:
                plan.append((toggle, cand))
    plan += [(None, c) for c in top if c.in_nav] + [(None, c) for c in top if not c.in_nav]

    probes = 0
    for toggle, cand in plan:
        if probes >= max_probes:
            break
        if cand.is_menu_toggle and toggle is None:
            continue  # opening a menu doesn't navigate; its items are probed instead
        # Look-alike controls ("Add to cart" x 6, item_1_link / item_2_link)
        # are probed once: match on either the id pattern or the label.
        scope = "nav" if (toggle or cand.in_nav) else page_key
        prefix = f"{scope}|{toggle.key if toggle else ''}|"
        keys = {prefix + cand.key, prefix + cand.label_key}
        seen_before = bool(keys & probed)
        probed.update(keys)
        if seen_before:
            continue
        probes += 1

        await reload()
        if toggle and not await _click_matching(page, toggle, skip_labels, "t"):
            continue
        via = f"{toggle.label} > " if toggle else ""
        if not await _click_matching(page, cand, skip_labels, "m" if toggle else "t"):
            log.debug("probe %s%r: click failed", via, cand.label)
            continue
        try:
            await page.wait_for_url(lambda u: normalize(u) != start, timeout=1_500)
        except PlaywrightTimeout:
            log.debug("probe %s%r: stayed on page", via, cand.label)
            continue
        log.debug("probe %s%r: went to %s", via, cand.label, page.url)
        found.append(page.url)

    return found


async def _click_matching(
    page: Page, target: Candidate, skip_labels: list[str], prefix: str
) -> bool:
    """Find `target` again on the freshly loaded page (by id pattern and label,
    not position, since the DOM can differ between loads) and click it."""
    for cand in await list_candidates(page, skip_labels, prefix):
        if cand.key == target.key and cand.label == target.label:
            return await _click(page, cand.id)
    return False


async def _click(page: Page, candidate_id: str) -> bool:
    locator = page.locator(f'[data-docshot-p="{candidate_id}"]')
    try:
        await locator.click(timeout=2_000)
    except (PlaywrightError, PlaywrightTimeout):
        return False
    await page.wait_for_timeout(300)
    return True
