from types import SimpleNamespace

from PIL import Image

from docshot.config import WriterConfig
from docshot.models import FAQ, CrawlManifest, HelpArticle, Screenshot, Section, Step, Task
from docshot.render import render_article, write_markdown
from docshot.writer import build_user_content, write_articles


def _section(tmp_path, slug="settings", n_shots=2) -> Section:
    (tmp_path / "screenshots").mkdir(exist_ok=True)
    shots = []
    for i in range(n_shots):
        rel = f"screenshots/{slug}-{i}.png"
        Image.new("RGB", (40, 30), "white").save(tmp_path / rel)
        shots.append(Screenshot(path=rel, caption=f"State {i}"))
    return Section(
        slug=slug,
        url=f"http://x/{slug}",
        title=slug.title(),
        depth=0,
        headings=["Settings"],
        controls=["Save changes", "Billing"],
        screenshots=shots,
    )


ARTICLE = HelpArticle(
    title="Manage your settings",
    summary="Change your profile and billing.",
    tasks=[
        Task(
            heading="Change your plan",
            steps=[
                Step(instruction="Click **Billing**.", screenshot_index=1),
                Step(instruction="Click **Change plan**."),
            ],
        )
    ],
    tips=["Changes save right away."],
    faqs=[FAQ(question="Can I cancel?", answer="Yes.")],
    open_questions=["What does Change plan open?"],
)


class FakeMessages:
    """Stands in for client.beta.messages and records each request."""

    def __init__(self, stop_reason="end_turn", article=ARTICLE):
        self.calls = []
        self.stop_reason = stop_reason
        self.article = article

    async def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason=self.stop_reason, parsed_output=self.article)


def _client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


def test_user_content_interleaves_captions_and_images(tmp_path):
    content = build_user_content(_section(tmp_path), tmp_path, max_images=8)
    kinds = [b["type"] for b in content]
    assert kinds == ["text", "image", "text", "image", "text"]
    assert "Save changes" in content[-1]["text"]


def test_user_content_respects_image_cap(tmp_path):
    content = build_user_content(_section(tmp_path, n_shots=5), tmp_path, max_images=2)
    assert sum(b["type"] == "image" for b in content) == 2


async def test_write_articles_sends_one_request_per_section(tmp_path):
    manifest = CrawlManifest(
        start_url="http://x/",
        sections=[
            _section(tmp_path, "settings"),
            _section(tmp_path, "projects"),
        ],
    )
    messages = FakeMessages()
    results = await write_articles(manifest, tmp_path, WriterConfig(), client=_client(messages))

    assert [r.article for r in results] == [ARTICLE, ARTICLE]
    assert len(messages.calls) == 2
    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is HelpArticle
    assert call["thinking"] == {"type": "adaptive"}
    assert call["fallbacks"] == "default"


async def test_refusal_is_reported_not_raised(tmp_path):
    manifest = CrawlManifest(start_url="http://x/", sections=[_section(tmp_path)])
    messages = FakeMessages(stop_reason="refusal", article=None)
    [result] = await write_articles(manifest, tmp_path, WriterConfig(), client=_client(messages))
    assert result.article is None
    assert "declined" in result.error


def test_render_embeds_matching_screenshots(tmp_path):
    md = render_article(ARTICLE, _section(tmp_path))
    assert md.startswith("# Manage your settings")
    assert "![State 0](../screenshots/settings-0.png)" in md
    assert "![State 1](../screenshots/settings-1.png)" in md
    assert "1. Click **Billing**." in md
    assert "<!-- Open questions" in md


def test_write_markdown_creates_index_and_lists_failures(tmp_path):
    from docshot.writer import ArticleResult

    ok = ArticleResult(_section(tmp_path, "settings"), ARTICLE)
    bad = ArticleResult(_section(tmp_path, "help"), None, "API error 500")
    write_markdown([ok, bad], tmp_path)

    index = (tmp_path / "articles" / "index.md").read_text()
    assert "[Manage your settings](settings.md)" in index
    assert "API error 500" in index
    assert (tmp_path / "articles" / "settings.json").exists()
