from docshot.urls import is_crawlable, normalize, slugify

ORIGIN = "https://app.example.com"


def test_normalize_drops_fragment_and_trailing_slash():
    assert (
        normalize("https://App.example.com/settings/#billing") == "https://app.example.com/settings"
    )
    assert normalize("https://app.example.com") == "https://app.example.com/"


def test_normalize_keeps_query():
    assert normalize("https://app.example.com/p?id=3#x") == "https://app.example.com/p?id=3"


def test_crawlable_same_origin_only():
    assert is_crawlable("https://app.example.com/settings", ORIGIN)
    assert not is_crawlable("https://other.com/settings", ORIGIN)
    assert not is_crawlable("mailto:help@example.com", ORIGIN)
    assert not is_crawlable("https://app.example.com/report.pdf", ORIGIN)


def test_include_and_exclude():
    assert not is_crawlable(f"{ORIGIN}/logout", ORIGIN, exclude=["logout"])
    assert is_crawlable(f"{ORIGIN}/settings/billing", ORIGIN, include=[r"/settings"])
    assert not is_crawlable(f"{ORIGIN}/projects", ORIGIN, include=[r"/settings"])


def test_slugify_is_readable_and_unique():
    taken: set[str] = set()
    assert slugify("https://x.com/", taken) == "home"
    assert slugify("https://x.com/settings/billing.html", taken) == "settings-billing"
    assert slugify("https://x.com/settings/billing", taken) == "settings-billing-2"
