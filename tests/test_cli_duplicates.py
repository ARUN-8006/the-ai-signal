import pytest

from ai_signal import cli
from ai_signal.storage import Store


def make_startup(name, profile_url, source_url, source_name="Startup Dataset"):
    return {
        "source": {"name": source_name, "url": source_url},
        "content": {"company_name": name, "profile_url": profile_url},
    }


def make_product(name, official_url, profile_url, source_name="Product Dataset"):
    return {
        "source": {"name": source_name, "url": profile_url},
        "content": {
            "product_name": name,
            "official_url": official_url,
            "profile_url": profile_url,
        },
    }


@pytest.mark.asyncio
async def test_startups_skip_existing_company_name(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "startups.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    store = Store(str(db_path))
    await store.init()
    await store.add_record(
        "STARTUP",
        "Startup Dataset",
        "https://source.example/old",
        make_startup(
            "Example AI",
            "https://source.example/old",
            "https://source.example/old",
        ),
    )

    monkeypatch.setattr(
        cli,
        "collect_startups",
        lambda limit: _return_records([
            make_startup(
                " example   ai ",
                "https://source.example/new",
                "https://source.example/new",
            )
        ]),
    )

    await cli._startups(1)

    rows = await store.rows("STARTUP")
    assert len(rows) == 1
    assert "Existing/duplicate records skipped: 1" in capsys.readouterr().out



@pytest.mark.asyncio
async def test_products_skip_existing_product_name(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "products.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    store = Store(str(db_path))
    await store.init()
    await store.add_record(
        "PRODUCT",
        "Product Dataset",
        "https://profiles.example/old",
        make_product(
            "Example Tool",
            "https://example.com",
            "https://profiles.example/old",
        ),
    )

    monkeypatch.setattr(
        cli,
        "collect_products",
        lambda limit: _return_records([
            make_product(
                " EXAMPLE   TOOL ",
                "https://different-example.com",
                "https://profiles.example/new",
            )
        ]),
    )

    await cli._products(1)

    rows = await store.rows("PRODUCT")
    assert len(rows) == 1
    assert "Existing/duplicate records skipped: 1" in capsys.readouterr().out



@pytest.mark.asyncio
async def test_products_deduplicate_official_url_across_sources(
    tmp_path, monkeypatch, capsys
):
    db_path = tmp_path / "cross_source.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    records = [
        make_product(
            "First Product",
            "https://shared.example",
            "https://source-a.example/product",
            "Source A",
        ),
        make_product(
            "Second Product",
            "https://shared.example/",
            "https://source-b.example/product",
            "Source B",
        ),
    ]
    monkeypatch.setattr(
        cli, "collect_products", lambda limit: _return_records(records)
    )

    store = Store(str(db_path))
    await cli._products(2)

    rows = await store.rows("PRODUCT")
    assert len(rows) == 1
    assert "New records inserted: 1" in capsys.readouterr().out



@pytest.mark.asyncio
async def test_products_preserve_case_sensitive_official_url_paths(
    tmp_path, monkeypatch, capsys
):
    db_path = tmp_path / "case_sensitive.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    records = [
        make_product(
            "Uppercase Product",
            "https://example.com/Product",
            "https://profiles.example/upper",
        ),
        make_product(
            "Lowercase Product",
            "https://example.com/product",
            "https://profiles.example/lower",
        ),
    ]
    monkeypatch.setattr(
        cli, "collect_products", lambda limit: _return_records(records)
    )

    store = Store(str(db_path))
    await cli._products(2)

    rows = await store.rows("PRODUCT")
    assert len(rows) == 2
    assert "New records inserted: 2" in capsys.readouterr().out



def test_cli_url_normalization_preserves_path_case():
    assert cli.normalize_url("https://example.com/Product") != (
        cli.normalize_url("https://example.com/product")
    )


async def _return_records(records):
    return records
