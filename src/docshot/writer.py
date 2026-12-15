"""Turn each crawled section into a help article with Claude.

Each section is sent as one request: its screenshots as images, plus the
headings and control labels the crawler read from the DOM. Claude answers
with a structured `HelpArticle` (enforced by structured outputs), which the
renderer turns into Markdown.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import anthropic

from .config import WriterConfig
from .images import image_block
from .models import CrawlManifest, HelpArticle, Section

log = logging.getLogger(__name__)

# The fallback beta re-runs a request that a safety classifier declines on
# another model, server side, instead of returning an empty refusal.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """\
You are a technical writer producing help desk articles for {product}.
Your readers are {audience}.

You will get screenshots of one section of the product, in the order they were
captured, plus the headings and control labels read from the page.

Write one help article for that section:
- Describe only what the screenshots show. Do not invent features, settings,
  limits or behaviour you cannot see.
- Use the exact on-screen labels for buttons, tabs and fields, in bold.
- Organise the article around tasks a user would come to this page to do.
  Each step is one action.
- When a step matches a screenshot, set screenshot_index to that screenshot's
  0-based position in the list you were given.
- If something is ambiguous (for example a button whose effect is not shown),
  add it to open_questions instead of guessing.
"""


@dataclass
class ArticleResult:
    section: Section
    article: HelpArticle | None
    error: str | None = None


ProgressFn = Callable[[str], None]


def build_user_content(section: Section, output_dir: Path, max_images: int) -> list[dict]:
    """The user turn for one section: labelled screenshots, then page context."""
    content: list[dict] = []
    for i, shot in enumerate(section.screenshots[:max_images]):
        content.append({"type": "text", "text": f"Screenshot {i}: {shot.caption}"})
        content.append(image_block(output_dir / shot.path))

    context = [
        f"Section: {section.title}",
        f"URL: {section.url}",
    ]
    if section.headings:
        context.append("Headings on the page: " + "; ".join(section.headings))
    if section.controls:
        context.append("Controls and labels on the page: " + "; ".join(section.controls))
    context.append("Write the help article for this section.")
    content.append({"type": "text", "text": "\n".join(context)})
    return content


async def write_article(
    client: anthropic.AsyncAnthropic,
    section: Section,
    output_dir: Path,
    config: WriterConfig,
) -> ArticleResult:
    system = SYSTEM_PROMPT.format(
        product=config.product_name or "this web application",
        audience=config.audience,
    )
    try:
        response = await client.beta.messages.parse(
            model=config.model,
            max_tokens=16_000,
            system=system,
            thinking={"type": "adaptive"},
            output_config={"effort": config.effort},
            betas=[FALLBACK_BETA],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": build_user_content(
                        section, output_dir, config.max_images_per_section
                    ),
                }
            ],
            output_format=HelpArticle,
        )
    except anthropic.APIStatusError as exc:
        return ArticleResult(section, None, f"API error {exc.status_code}: {exc.message}")
    except anthropic.APIConnectionError as exc:
        return ArticleResult(section, None, f"Connection error: {exc}")

    if response.stop_reason == "refusal":
        return ArticleResult(section, None, "The model declined to write this article.")
    if response.stop_reason == "max_tokens":
        return ArticleResult(section, None, "The article was cut off at the token limit.")
    if response.parsed_output is None:
        return ArticleResult(section, None, "The response did not contain an article.")
    return ArticleResult(section, response.parsed_output)


async def write_articles(
    manifest: CrawlManifest,
    output_dir: Path,
    config: WriterConfig,
    client: anthropic.AsyncAnthropic | None = None,
    on_progress: ProgressFn | None = None,
) -> list[ArticleResult]:
    """Write one article per section, a few at a time."""
    notify = on_progress or (lambda msg: log.info(msg))
    client = client or anthropic.AsyncAnthropic()
    limit = asyncio.Semaphore(config.concurrency)

    async def one(section: Section) -> ArticleResult:
        async with limit:
            notify(f"Writing: {section.title}")
            result = await write_article(client, section, output_dir, config)
            notify(
                f"  {'done' if result.article else 'failed'}: {section.title}"
                + (f" ({result.error})" if result.error else "")
            )
            return result

    return await asyncio.gather(*(one(s) for s in manifest.sections if s.screenshots))
