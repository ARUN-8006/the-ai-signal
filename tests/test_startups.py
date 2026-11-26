import asyncio

import pytest
from pydantic import ValidationError

from ai_signal import startups


CSV_HEADER = (
    "company_name,category,country_code,year_founded,"
    "funding_range,profile_url\n"
)


class FakeFetcher:
    response = ""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def get_text(self, url):
        return self.response


def install_fake_fetcher(monkeypatch, csv_text):
    FakeFetcher.response = csv_text
    monkeypatch.setattr(startups, "AsyncFetcher", FakeFetcher)


def test_collect_startups_deduplicates_names_and_profile_urls(monkeypatch):
    csv_text = CSV_HEADER + (
        "OpenAI,AI,US,2015,Series C,https://example.com/openai\n"
        " openai ,AI,US,2015,Series C,https://example.com/another\n"
        "Another Company,AI,US,2020,Seed,https://example.com/openai/\n"
        "Unique Company,AI,GB,2022,Seed,https://example.com/unique\n"
    )
    install_fake_fetcher(monkeypatch, csv_text)

    records = asyncio.run(startups.collect_startups())

    assert len(records) == 2
    assert records[0]["content"]["company_name"] == "OpenAI"
    assert records[1]["content"]["company_name"] == "Unique Company"


def test_collect_startups_respects_limit(monkeypatch):
    csv_text = CSV_HEADER + (
        "Company One,AI,US,2020,Seed,https://example.com/one\n"
        "Company Two,AI,GB,2021,Seed,https://example.com/two\n"
    )
    install_fake_fetcher(monkeypatch, csv_text)

    records = asyncio.run(startups.collect_startups(limit=1))

    assert len(records) == 1
    assert records[0]["content"]["company_name"] == "Company One"


@pytest.mark.parametrize("limit", [0, -1])
def test_collect_startups_rejects_non_positive_limit(limit):
    with pytest.raises(ValueError):
        asyncio.run(startups.collect_startups(limit=limit))


def test_collect_startups_rejects_missing_required_columns(monkeypatch):
    install_fake_fetcher(
        monkeypatch,
        "company_name,profile_url\n"
        "Example,https://example.com\n",
    )

    with pytest.raises(ValueError, match="schema"):
        asyncio.run(startups.collect_startups())


def test_collect_startups_rejects_malformed_http_url(monkeypatch):
    csv_text = CSV_HEADER + (
        "Invalid Company,AI,US,2020,Seed,https://\n"
    )
    install_fake_fetcher(monkeypatch, csv_text)

    with pytest.raises(ValidationError):
        asyncio.run(startups.collect_startups())
