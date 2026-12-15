"""Crawls the bundled demo site in a real headless browser."""

import pytest
import pytest_asyncio

from docshot.config import CrawlConfig
from docshot.crawler import crawl
from docshot.models import CrawlManifest


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def manifest(tmp_path_factory, demo_site_url, browser_channel):
    out = tmp_path_factory.mktemp("crawl")
    config = CrawlConfig(
        start_url=demo_site_url,
        output_dir=out,
        exclude=["logout"],
        browser_channel=browser_channel,
    )
    try:
        result = await crawl(config)
    except Exception as exc:  # no browser installed
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Run `playwright install chromium` or set DOCSHOT_TEST_CHANNEL=chrome")
        raise
    return out, result


pytestmark = pytest.mark.asyncio(loop_scope="module")


async def test_crawls_linked_pages_and_pages_behind_js(manifest):
    _, result = manifest
    assert [s.slug for s in result.sections] == [
        "index",
        "projects",
        "settings",
        "help",
        "reports",  # only reachable through the JS hamburger menu
        "project-id-1",  # table rows that navigate with onclick
    ]


async def test_never_clicks_destructive_controls(manifest):
    _, result = manifest
    urls = " ".join(s.url for s in result.sections)
    assert "reset" not in urls  # "Reset demo data" menu item
    assert "logout" not in urls  # "Sign out" menu item and the excluded link


async def test_look_alike_pages_are_crawled_once(manifest):
    _, result = manifest
    assert sum("project.html?id=" in s.url for s in result.sections) == 1


async def test_clicks_tabs_and_accordions(manifest):
    _, result = manifest
    by_slug = {s.slug: s for s in result.sections}
    captions = [s.caption for s in by_slug["settings"].screenshots]
    assert 'After clicking "Billing"' in captions
    help_captions = [s.caption for s in by_slug["help"].screenshots]
    assert 'After clicking "Can I export my tasks?"' in help_captions
    assert 'After clicking "Open menu"' in help_captions


async def test_screenshots_and_manifest_are_written(manifest):
    out, result = manifest
    for section in result.sections:
        for shot in section.screenshots:
            assert (out / shot.path).stat().st_size > 0
    assert CrawlManifest.load(out) == result
