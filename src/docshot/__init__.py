"""docshot: screenshot a web app with Playwright and have Claude write its help articles."""

from .config import CrawlConfig, WriterConfig
from .crawler import crawl
from .models import CrawlManifest, HelpArticle, Section
from .render import render_article, write_markdown
from .writer import write_articles

__all__ = [
    "CrawlConfig",
    "CrawlManifest",
    "HelpArticle",
    "Section",
    "WriterConfig",
    "crawl",
    "render_article",
    "write_articles",
    "write_markdown",
]
__version__ = "0.1.0"
