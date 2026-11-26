import pytest

from ai_signal import cli
from ai_signal.storage import Store


async def return_records(records):
    return records


@pytest.mark.parametrize(
    "malformed",
    [
        None,
        "not-a-record",
        {"source": None, "content": {}},
        {"source": [], "content": {}},
        {"source": {}, "content": None},
        {"source": {}, "content": []},
    ],
)
@pytest.mark.parametrize(
    "kind,collector_name,runner,valid_record,report_line",
    [
        (
            "STARTUP",
            "collect_startups",
            "_startups",
            {
                "source": {
                    "name": "Test Source",
                    "url": "https://source.example/startup",
                },
                "content": {
                    "company_name": "Valid Startup",
                    "profile_url": "https://startup.example",
                },
            },
            "Existing/duplicate records skipped: 1",
        ),
        (
            "PRODUCT",
            "collect_products",
            "_products",
            {
                "source": {
                    "name": "Test Source",
                    "url": "https://source.example/product",
                },
                "content": {
                    "product_name": "Valid Product",
                    "official_url": "https://product.example",
                },
            },
            "Invalid records skipped: 1",
        ),
    ],
)
@pytest.mark.asyncio
async def test_malformed_collector_record_does_not_stop_collection(
    tmp_path,
    monkeypatch,
    capsys,
    malformed,
    kind,
    collector_name,
    runner,
    valid_record,
    report_line,
):
    db_path = tmp_path / f"{kind.lower()}.db"

    monkeypatch.setattr(
        cli,
        "Store",
        lambda path: Store(str(db_path)),
    )

    monkeypatch.setattr(
        cli,
        collector_name,
        lambda limit: return_records([malformed, valid_record]),
    )

    await getattr(cli, runner)(2)

    store = Store(str(db_path))
    rows = await store.rows(kind)

    assert len(rows) == 1
    assert report_line in capsys.readouterr().out
