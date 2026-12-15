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


async def test_crawls_every_linked_page_except_excluded(manifest):
    _, result = manifest
    assert [s.slug for s in result.sections] == ["index", "projects", "settings", "help"]


async def test_clicks_tabs_and_accordions(manifest):
    _, result = manifest
    by_slug = {s.slug: s for s in result.sections}
    captions = [s.caption for s in by_slug["settings"].screenshots]
    assert 'After clicking "Billing"' in captions
    assert len(by_slug["help"].screenshots) == 3


async def test_screenshots_and_manifest_are_written(manifest):
    out, result = manifest
    for section in result.sections:
        for shot in section.screenshots:
            assert (out / shot.path).stat().st_size > 0
    assert CrawlManifest.load(out) == result
