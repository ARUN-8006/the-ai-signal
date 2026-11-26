import pytest

from ai_signal import cli
from ai_signal.storage import Store


async def return_records(records):
    return records


@pytest.mark.parametrize(
    "kind,runner,collector,valid_name_field,valid_url_field,report_line",
    [
        (
            "STARTUP",
            "_startups",
            "collect_startups",
            "company_name",
            "profile_url",
            "Existing/duplicate records skipped: 1",
        ),
        (
            "PRODUCT",
            "_products",
            "collect_products",
            "product_name",
            "official_url",
            "Invalid records skipped: 1",
        ),
    ],
)
@pytest.mark.parametrize(
    "bad_field,bad_value",
    [
        ("name", "   "),
        ("url", "not-a-valid-url"),
    ],
)
@pytest.mark.asyncio
async def test_cli_rejects_blank_names_and_malformed_urls(
    tmp_path,
    monkeypatch,
    capsys,
    kind,
    runner,
    collector,
    valid_name_field,
    valid_url_field,
    report_line,
    bad_field,
    bad_value,
):
    db_path = tmp_path / f"{kind.lower()}_validation.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    content = {
        valid_name_field: "Valid Record",
        valid_url_field: "https://valid.example/item",
    }

    content[
        valid_name_field if bad_field == "name" else valid_url_field
    ] = bad_value

    record = {
        "source": {
            "name": "Test Source",
            "url": "https://source.example/dataset",
        },
        "content": content,
    }

    monkeypatch.setattr(
        cli,
        collector,
        lambda limit: return_records([record]),
    )

    await getattr(cli, runner)(1)

    store = Store(str(db_path))
    rows = await store.rows(kind)

    assert rows == []
    assert report_line in capsys.readouterr().out

@pytest.mark.parametrize(
    "kind,runner,collector,name_field,url_field",
    [
        ("STARTUP", "_startups", "collect_startups", "company_name", "profile_url"),
        ("PRODUCT", "_products", "collect_products", "product_name", "official_url"),
    ],
)
@pytest.mark.parametrize(
    "bad_source_url",
    [
        "not-a-valid-url",
        "ftp://source.example/dataset",
        "https://source.example:invalid/dataset",
        "   ",
    ],
)
@pytest.mark.asyncio
async def test_cli_rejects_malformed_source_urls(
    tmp_path,
    monkeypatch,
    kind,
    runner,
    collector,
    name_field,
    url_field,
    bad_source_url,
):
    db_path = tmp_path / f"{kind.lower()}_source_validation.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    record = {
        "source": {
            "name": "Test Source",
            "url": bad_source_url,
        },
        "content": {
            name_field: "Valid Record",
            url_field: "https://valid.example/item",
        },
    }

    monkeypatch.setattr(
        cli,
        collector,
        lambda limit: return_records([record]),
    )

    await getattr(cli, runner)(1)

    store = Store(str(db_path))
    rows = await store.rows(kind)

    assert rows == []

@pytest.mark.parametrize(
    "kind,runner,collector,name_field,url_field",
    [
        ("STARTUP", "_startups", "collect_startups", "company_name", "profile_url"),
        ("PRODUCT", "_products", "collect_products", "product_name", "official_url"),
    ],
)
@pytest.mark.parametrize(
    "target,bad_value",
    [
        ("name", 123),
        ("content_url", 123),
        ("source_url", 123),
        ("content_url", "https:///missing-host"),
        ("source_url", "https:///missing-host"),
        ("content_url", "https://user:password@example.com/item"),
        ("source_url", "https://user:password@example.com/dataset"),
    ],
)
@pytest.mark.asyncio
async def test_cli_rejects_non_string_and_invalid_urls(
    tmp_path,
    monkeypatch,
    kind,
    runner,
    collector,
    name_field,
    url_field,
    target,
    bad_value,
):
    db_path = tmp_path / f"{kind.lower()}_strict_validation.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    record = {
        "source": {
            "name": "Test Source",
            "url": "https://source.example/dataset",
        },
        "content": {
            name_field: "Valid Record",
            url_field: "https://valid.example/item",
        },
    }

    if target == "name":
        record["content"][name_field] = bad_value
    elif target == "content_url":
        record["content"][url_field] = bad_value
    else:
        record["source"]["url"] = bad_value

    monkeypatch.setattr(
        cli,
        collector,
        lambda limit: return_records([record]),
    )

    await getattr(cli, runner)(1)

    store = Store(str(db_path))
    rows = await store.rows(kind)

    assert rows == []


@pytest.mark.parametrize(
    "kind,runner,collector,name_field,url_field",
    [
        ("STARTUP", "_startups", "collect_startups", "company_name", "profile_url"),
        ("PRODUCT", "_products", "collect_products", "product_name", "official_url"),
    ],
)
@pytest.mark.asyncio
async def test_cli_accepts_valid_uppercase_http_urls(
    tmp_path,
    monkeypatch,
    kind,
    runner,
    collector,
    name_field,
    url_field,
):
    db_path = tmp_path / f"{kind.lower()}_valid_url.db"
    monkeypatch.setattr(cli, "Store", lambda path: Store(str(db_path)))

    record = {
        "source": {
            "name": "Test Source",
            "url": "HTTPS://SOURCE.EXAMPLE/dataset",
        },
        "content": {
            name_field: "Valid Record",
            url_field: "HTTPS://VALID.EXAMPLE/CaseSensitivePath",
        },
    }

    monkeypatch.setattr(
        cli,
        collector,
        lambda limit: return_records([record]),
    )

    await getattr(cli, runner)(1)

    store = Store(str(db_path))
    rows = await store.rows(kind)

    assert len(rows) == 1
