from docshot.urls import is_crawlable, normalize, slugify, url_template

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


def test_slugify_includes_query():
    assert slugify("https://x.com/inventory-item.html?id=4") == "inventory-item-id-4"


def test_url_template_collapses_ids():
    t = url_template
    assert t("https://x.com/item.html?id=4") == t("https://x.com/item.html?id=7")
    assert t("https://x.com/orders/123/edit") == t("https://x.com/orders/987/edit")
    assert t("https://x.com/u/3f9a1c2e-0b4d-4e6f-9a8b-1c2d3e4f5a6b") == t(
        "https://x.com/u/0f9a1c2e-0b4d-4e6f-9a8b-1c2d3e4f5a6c"
    )


def test_url_template_keeps_meaningful_parts():
    t = url_template
    assert t("https://x.com/settings?tab=billing") != t("https://x.com/settings?tab=profile")
    assert t("https://x.com/settings") != t("https://x.com/reports")
