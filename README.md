# docshot

**Point it at a web app, get a help center back.**

docshot drives a real browser through your site with [Playwright](https://playwright.dev/python/),
screenshots every page and the tabs, accordions and dialogs inside it, and sends those
screenshots to [Claude](https://docs.claude.com/) to write a step-by-step help desk article
for each section.

**See a real result:** [the help article docshot wrote for Swag Labs' product page](examples/sample-output/saucedemo/articles/inventory.md),
generated from a run against the public [saucedemo.com](https://www.saucedemo.com/) demo store.

```text
$ docshot run http://localhost:8000/index.html --exclude logout --product "Pinecrest Tasks"
[1/20] http://localhost:8000/index.html
[2/20] http://localhost:8000/projects.html
[3/20] http://localhost:8000/settings.html
[4/20] http://localhost:8000/help.html

Captured 4 sections, 9 screenshots in docs-out
Writing: Settings · Pinecrest Tasks
...
4/4 articles written to docs-out/articles
```

| The crawler opens the dialog behind **New project**... | ...and clicks through each settings tab |
| --- | --- |
| ![Projects page with the New project dialog open](docs/images/crawl-projects-modal.png) | ![Settings page on the Billing tab](docs/images/crawl-settings-billing.png) |

## Why

Help docs go stale the moment the UI changes, and writing them from scratch is slow.
docshot gives a docs or support team a first draft for every screen in minutes: real
screenshots, the exact button labels, and a list of open questions where the screenshots
don't tell the whole story.

## How it works

```mermaid
flowchart LR
    A[Start URL] --> B[Playwright crawler]
    B -->|full-page + per-click screenshots,<br/>headings, control labels| C[(manifest.json<br/>+ screenshots/)]
    C --> D[Claude<br/>vision + structured output]
    D -->|HelpArticle JSON| E[Markdown renderer]
    E --> F[articles/*.md<br/>articles/index.md]
```

1. **Crawl** (`crawler.py`). Breadth-first from the start URL, same origin only, with
   include/exclude regexes and page/depth limits. On each page it takes a full-page
   screenshot (split into tiles if the page is very tall), then clicks in-page controls
   such as tabs (`[role=tab]`), accordions (`<summary>`) and disclosure buttons
   (`aria-expanded`, `aria-controls`, menu buttons) and screenshots each state. It also
   reads the page's headings and control labels from the DOM.

   Plenty of apps don't use real links: a hamburger menu full of `<a href="#">`, product
   tiles with click handlers, a cart icon with no `href`. So docshot also **probes**
   those controls. It reloads the page, opens the menu if needed, clicks one control
   and records where it led. Menu items go first, look-alike controls (six
   **Add to cart** buttons, `item_1_link` / `item_2_link`) are clicked once, and pages
   that differ only by an id (`/item?id=4`, `/item?id=7`) are treated as one screen.
2. **Write** (`writer.py`). One request per section: the screenshots in order with
   captions, plus the headings and labels so the model quotes the UI exactly. The
   response is constrained to a `HelpArticle` schema with
   [structured outputs](https://docs.claude.com/en/docs/build-with-claude/structured-outputs),
   so there's no fragile parsing of free text. Sections are written in parallel.
3. **Render** (`render.py`). Each article becomes Markdown with its screenshots embedded
   next to the steps they illustrate, plus an `index.md`. The structured JSON is saved
   next to it so you can push articles into Zendesk, Intercom or any other help desk
   without calling the model again.

Crawling and writing are separate steps, so you can re-run the writer with a different
model, audience or prompt without crawling again.

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/armandomurillodev-debug/docshot.git
cd docshot
python -m venv .venv && source .venv/bin/activate
pip install -e .
playwright install chromium
```

Then give it access to Claude. Either sign in with the Anthropic CLI (`ant auth login`), or
create an API key in the [Claude Console](https://console.anthropic.com/) and export it:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

## Usage

```bash
# Crawl and write in one go
docshot run https://app.example.com -o docs-out --exclude logout

# Just take screenshots (no API calls, free)
docshot crawl https://app.example.com -o docs-out --max-pages 50

# Write articles from an earlier crawl
docshot write docs-out --product "Pinecrest Tasks" --audience "new team admins"
```

### Try it on the bundled demo app

`examples/demo-site` is a small fake task manager with tabs, an accordion and a modal.

```bash
python -m http.server 8000 --directory examples/demo-site &
docshot run http://localhost:8000/index.html --exclude logout --product "Pinecrest Tasks"
open docs-out/articles/index.md
```

### Crawling behind a login

Save a signed-in browser session once with Playwright, then pass it in:

```bash
playwright codegen https://app.example.com --save-storage=auth.json   # sign in, then close
docshot run https://app.example.com/dashboard --auth auth.json --exclude logout
```

docshot never clicks controls labelled like log out, sign out, reset, delete, remove,
cancel, pay, purchase, place order, finish, confirm, submit or send, and never submits
forms. Still, point it at a test account: it does click other buttons (such as
**Add to cart**). Some apps expire sessions quickly (saucedemo after about 10 minutes),
so save `auth.json` again right before a crawl if pages start redirecting to the login.

### Options

| Option | Default | What it does |
| --- | --- | --- |
| `-o, --output` | `docs-out` | Where screenshots, `manifest.json` and `articles/` go |
| `--max-pages` | `20` | Stop after this many pages |
| `--max-depth` | `2` | How many links away from the start page to go |
| `--include REGEX` | | Only crawl matching URLs (repeatable) |
| `--exclude REGEX` | | Skip matching URLs, e.g. `logout` (repeatable) |
| `--max-clicks` | `6` | Tabs/accordions/dialogs/menus to screenshot per page, `0` to turn off |
| `--max-probes` | `12` | Buttons and JS links to click per page looking for more pages, `0` to turn off |
| `--skip-label REGEX` | | Never click controls with this label, on top of the built-in list (repeatable) |
| `--all-variants` | | Crawl every `/item?id=N` page instead of one per URL pattern |
| `--viewport` | `1280x800` | Browser window size |
| `--auth FILE` | | Playwright storage state for signed-in crawls |
| `--channel` | | Use an installed browser, e.g. `chrome` |
| `--headed` | | Watch the browser while it crawls |
| `--model` | `claude-opus-5-5` | Claude model that writes the articles |
| `--effort` | `medium` | `low` to `max`: how much the model thinks |
| `--product` | | Product name used in the articles |
| `--audience` | non-technical end users | Who the articles are written for |
| `--concurrency` | `3` | Articles written in parallel |

### Output

```text
docs-out/
├── manifest.json            # every section: URL, title, labels, screenshots
├── screenshots/
│   ├── settings.png
│   ├── settings-click1.png  # after clicking "Notifications"
│   └── ...
└── articles/
    ├── index.md
    ├── settings.md          # the article, screenshots embedded
    └── settings.json        # the same article as structured data
```

### Use it as a library

```python
import asyncio
from pathlib import Path

from docshot import CrawlConfig, WriterConfig, crawl, write_articles, write_markdown


async def main():
    out = Path("docs-out")
    manifest = await crawl(CrawlConfig(start_url="https://app.example.com", output_dir=out))
    results = await write_articles(manifest, out, WriterConfig(product_name="Acme"))
    write_markdown(results, out)


asyncio.run(main())
```

## Design notes

- **Grounded, not creative.** The prompt tells Claude to describe only what the screenshots
  show and to put anything uncertain in `open_questions`, which is rendered as a hidden
  HTML comment for the docs team rather than shown to readers.
- **Readable images.** Very tall pages are cut into tiles instead of being sent as one long
  strip the model would have to shrink.
- **Safe, cheap probing.** Clicks that might navigate are tried one at a time from a freshly
  loaded page, matched by id pattern and label rather than position, and capped per page.
  Controls in headers, navs and menus are tried once per crawl, not once per page.
- **Fresh state per click.** The page is reloaded between clicks so a dialog opened by one
  control can't cover the next one.
- **Failures don't stop the run.** API errors, refusals and truncated answers are collected
  and listed at the bottom of `index.md`; every other article is still written.

## Development

```bash
pip install -e ".[dev]"
playwright install chromium
pytest            # unit tests + a real headless crawl of the demo site
ruff check . && ruff format --check .
```

The writer tests use a fake client, so the suite never calls the API.

## Roadmap

- Group several URLs into one article (e.g. all of `/settings/*`)
- Re-crawl and only rewrite articles whose screenshots changed
- Export straight to Zendesk / Intercom / Notion
- Annotate screenshots with numbered callouts that match the steps

## License

MIT
