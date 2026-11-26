import json

import pytest

from ai_signal import products


def harpd_item(name, website, profile_url=None):
    return {
        "name": name,
        "website": website,
        "url": profile_url or website,
        "categoryName": "AI",
    }


def tiorai_item(name, website):
    return {
        "name": name,
        "official_url": website,
        "primary_category": "AI",
    }


class FakeFetcher:
    datasets = {}

    def __init__(self, timeout_seconds=90):
        self.timeout_seconds = timeout_seconds

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get_text(self, url):
        return json.dumps(self.datasets[url])


@pytest.fixture
def mock_datasets(monkeypatch):
    harpd = {"products": []}
    tiorai = []

    FakeFetcher.datasets = {
        products.HARPd_URL: harpd,
        products.TIORAI_URL: tiorai,
    }

    monkeypatch.setattr(products, "AsyncFetcher", FakeFetcher)

    return harpd, tiorai


@pytest.mark.asyncio
async def test_collect_products_deduplicates_across_sources(mock_datasets):
    harpd, tiorai = mock_datasets

    harpd["products"].extend([
        harpd_item("Alpha AI", "https://alpha.ai"),
        harpd_item("Beta AI", "https://beta.ai"),
    ])

    tiorai.extend([
        tiorai_item(" alpha   ai ", "https://different-alpha.ai"),
        tiorai_item("Gamma AI", "https://gamma.ai"),
    ])

    records = await products.collect_products(limit=2)

    assert len(records) == 2
    assert [r["content"]["product_name"] for r in records] == [
        "Alpha AI",
        "Beta AI",
    ]


@pytest.mark.asyncio
async def test_collect_products_deduplicates_official_urls(mock_datasets):
    harpd, tiorai = mock_datasets

    harpd["products"].extend([
        harpd_item("Alpha", "https://www.alpha.ai/"),
        harpd_item("Beta", "https://alpha.ai"),
        harpd_item("Gamma", "https://gamma.ai"),
    ])

    records = await products.collect_products(limit=2)

    assert len(records) == 2
    assert [r["content"]["product_name"] for r in records] == [
        "Alpha",
        "Gamma",
    ]


@pytest.mark.asyncio
async def test_collect_products_skips_missing_and_invalid_records(mock_datasets):
    harpd, _ = mock_datasets

    harpd["products"].extend([
        harpd_item("", "https://empty-name.ai"),
        harpd_item("Missing Website", None),
        harpd_item("Invalid URL", "not-a-url"),
        harpd_item("Valid", "https://valid.ai"),
    ])

    records = await products.collect_products(limit=1)

    assert len(records) == 1
    assert records[0]["content"]["product_name"] == "Valid"


@pytest.mark.asyncio
async def test_collect_products_preserves_profile_url(mock_datasets):
    harpd, _ = mock_datasets

    harpd["products"].append(
        harpd_item(
            "Alpha",
            "https://alpha.ai",
            "https://dataset.example/products/alpha",
        )
    )

    records = await products.collect_products(limit=1)

    assert records[0]["source"]["url"].rstrip("/") == (
        "https://dataset.example/products/alpha"
    )
    assert records[0]["content"]["official_url"] == "https://alpha.ai"
    assert records[0]["content"]["profile_url"] == (
        "https://dataset.example/products/alpha"
    )


@pytest.mark.asyncio
async def test_collect_products_rejects_invalid_dataset_roots(mock_datasets):
    FakeFetcher.datasets[products.HARPd_URL] = []

    with pytest.raises(TypeError, match="Harpd dataset root"):
        await products.collect_products(limit=1)


@pytest.mark.asyncio
async def test_collect_products_rejects_invalid_harpd_products(mock_datasets):
    harpd, _ = mock_datasets
    harpd["products"] = {}

    with pytest.raises(TypeError, match="Harpd product schema"):
        await products.collect_products(limit=1)


@pytest.mark.asyncio
async def test_collect_products_rejects_invalid_tiorai_root(mock_datasets):
    FakeFetcher.datasets[products.TIORAI_URL] = {}

    with pytest.raises(TypeError, match="TiorAI product schema"):
        await products.collect_products(limit=1)


@pytest.mark.asyncio
async def test_collect_products_skips_non_dictionary_entries(mock_datasets):
    harpd, _ = mock_datasets

    harpd["products"].extend([
        None,
        "invalid",
        123,
        harpd_item("Valid", "https://valid.ai"),
    ])

    records = await products.collect_products(limit=1)

    assert len(records) == 1
    assert records[0]["content"]["product_name"] == "Valid"


@pytest.mark.asyncio
async def test_collect_products_raises_when_limit_unavailable(mock_datasets):
    harpd, _ = mock_datasets
    harpd["products"].append(
        harpd_item("Only Product", "https://only.ai")
    )

    with pytest.raises(RuntimeError, match="Only 1 unique products available"):
        await products.collect_products(limit=2)


@pytest.mark.parametrize("limit", [0, -1])
@pytest.mark.asyncio
async def test_collect_products_rejects_non_positive_limit(mock_datasets, limit):
    with pytest.raises(ValueError):
        await products.collect_products(limit=limit)


@pytest.mark.parametrize("limit", [True, False, 1.5, "2", None])
@pytest.mark.asyncio
async def test_collect_products_rejects_non_integer_limit(mock_datasets, limit):
    with pytest.raises(TypeError):
        await products.collect_products(limit=limit)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("HTTPS://WWW.Example.COM/", "https://example.com"),
        ("https://example.com:443/path/", "https://example.com/path"),
        ("http://example.com:80/path", "http://example.com/path"),
        ("https://example.com:8443/path", "https://example.com:8443/path"),
        ("https://example.com/Path", "https://example.com/Path"),
        ("https://example.com/path#fragment", "https://example.com/path"),
        ("https://example.com/path?a=1", "https://example.com/path?a=1"),
        ("https://example.com/path?A=1", "https://example.com/path?A=1"),
    ],
)
def test_normalize_url(url, expected):
    assert products.normalize_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not-a-url",
        "ftp://example.com",
        "https://",
        "https://user:password@example.com",
        "https://example.com:invalid",
    ],
)
def test_normalize_url_rejects_invalid_urls(url):
    assert products.normalize_url(url) is None


def test_normalize_name_collapses_whitespace_and_case():
    assert products.normalize_name("  Alpha   AI  ") == "alpha ai"


def test_normalize_url_does_not_merge_case_sensitive_paths():
    first = products.normalize_url("https://example.com/Product")
    second = products.normalize_url("https://example.com/product")

    assert first != second


@pytest.mark.asyncio
async def test_collect_products_preserves_cross_source_distinct_products(mock_datasets):
    harpd, tiorai = mock_datasets

    harpd["products"].append(
        harpd_item("Alpha", "https://alpha.ai")
    )
    tiorai.append(
        tiorai_item("Beta", "https://beta.ai")
    )

    records = await products.collect_products(limit=2)

    assert len(records) == 2
    assert {r["content"]["product_name"] for r in records} == {
        "Alpha",
        "Beta",
    }
