"""Data shapes shared by the crawler, the writer and the renderer."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

MANIFEST_NAME = "manifest.json"


# --- Crawl output -----------------------------------------------------------


class Screenshot(BaseModel):
    path: str
    """Path relative to the output directory."""
    caption: str
    """What the screenshot shows, e.g. "Page on load" or "After clicking 'Billing' tab"."""


class Section(BaseModel):
    """One area of the site. Today a section is one page plus its clickable states."""

    slug: str
    url: str
    title: str
    depth: int
    headings: list[str] = Field(default_factory=list)
    controls: list[str] = Field(default_factory=list)
    """Labels of buttons, links and form fields, to ground the model's wording."""
    screenshots: list[Screenshot] = Field(default_factory=list)


class CrawlManifest(BaseModel):
    start_url: str
    sections: list[Section]

    def save(self, output_dir: Path) -> Path:
        path = output_dir / MANIFEST_NAME
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, output_dir: Path) -> CrawlManifest:
        path = output_dir / MANIFEST_NAME
        if not path.exists():
            raise FileNotFoundError(
                f"No {MANIFEST_NAME} in {output_dir}. Run `docshot crawl` first."
            )
        return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))


# --- Article (structured output from Claude) ---------------------------------


class Step(BaseModel):
    instruction: str = Field(description="One action, imperative mood, naming the exact UI label.")
    screenshot_index: int | None = Field(
        default=None,
        description="0-based index of the screenshot that best illustrates this step, if any.",
    )


class Task(BaseModel):
    heading: str = Field(description='A task the user wants to do, e.g. "Change your password".')
    steps: list[Step]


class FAQ(BaseModel):
    question: str
    answer: str


class HelpArticle(BaseModel):
    title: str
    summary: str = Field(description="Two or three sentences on what this section is for.")
    tasks: list[Task]
    tips: list[str] = Field(default_factory=list)
    faqs: list[FAQ] = Field(default_factory=list)
    open_questions: list[str] = Field(
        default_factory=list,
        description="Things the screenshots don't make clear, for a human writer to check.",
    )
