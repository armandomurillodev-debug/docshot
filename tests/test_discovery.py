"""Click discovery on small hand-written pages, in a real headless browser."""

import pytest
import pytest_asyncio
from playwright.async_api import async_playwright

from docshot.discovery import DEFAULT_SKIP_LABELS, list_candidates

PAGE = """
<header>
  <button id="menu-btn" aria-label="Open menu">=</button>
  <a href="/settings">Settings</a>
</header>
<main>
  <a href="#" id="item_1_link">Backpack</a>
  <a href="#" id="item_2_link">Bike light</a>
  <button>Add to cart</button>
  <button>Add to cart</button>
  <button>Log out</button>
  <button>Delete account</button>
  <button style="display:none">Hidden</button>
  <form><input name="q"><button>Search</button></form>
  <div onclick="location.href='/x'">Open report</div>
</main>
"""


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def page(browser_channel):
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(channel=browser_channel)
        except Exception as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip("No browser installed")
            raise
        page = await browser.new_page()
        await page.set_content(PAGE)
        yield page
        await browser.close()


pytestmark = pytest.mark.asyncio(loop_scope="module")


async def test_finds_js_controls_and_skips_the_rest(page):
    labels = [c.label for c in await list_candidates(page, list(DEFAULT_SKIP_LABELS), "t")]
    assert "Open menu" in labels
    assert "Backpack" in labels
    assert "Open report" in labels
    assert "Settings" not in labels  # real link: crawled the normal way
    assert "Log out" not in labels
    assert "Delete account" not in labels
    assert "Hidden" not in labels
    assert "Search" not in labels  # form submit buttons are never clicked


async def test_marks_menu_toggles_and_look_alikes(page):
    cands = {c.label: c for c in await list_candidates(page, list(DEFAULT_SKIP_LABELS), "t")}
    assert cands["Open menu"].is_menu_toggle
    assert cands["Open menu"].in_nav
    assert not cands["Backpack"].is_menu_toggle
    assert cands["Backpack"].key == cands["Bike light"].key  # item_#_link
