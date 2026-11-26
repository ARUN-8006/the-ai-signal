import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from ai_signal import news


FIXED_NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def install_collector_fakes(monkeypatch):
    store_paths = []
    init_calls = []
    fetch_calls = []
    reports = []

    class FakeStore:
        def __init__(self, path):
            store_paths.append(path)

        async def init(self):
            init_calls.append(True)

    class FakeFetcher:
        def __init__(self, concurrency):
            assert concurrency == 5

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get_text(self, url):
            fetch_calls.append(url)
            return "<rss></rss>"

    monkeypatch.setattr(news, "Store", FakeStore)
    monkeypatch.setattr(news, "AsyncFetcher", FakeFetcher)

    monkeypatch.setattr(
        news.feedparser,
        "parse",
        lambda text: SimpleNamespace(entries=[]),
    )

    monkeypatch.setattr(
        news,
        "_write_report",
        lambda report_json: reports.append(report_json),
    )

    monkeypatch.setattr(
        news,
        "NEWS_SOURCES",
        {"Test Feed": "https://example.invalid/rss"},
    )

    monkeypatch.setattr(
        news,
        "settings",
        SimpleNamespace(database_path="configured-test.db"),
    )

    return store_paths, init_calls, fetch_calls, reports


def run(coro):
    return asyncio.run(coro)


def test_default_database_path_and_legacy_now_argument(monkeypatch):
    store_paths, init_calls, fetch_calls, reports = (
        install_collector_fakes(monkeypatch)
    )

    report = run(news.collect_news(now=FIXED_NOW))

    assert store_paths == ["configured-test.db"]
    assert len(init_calls) == 1
    assert fetch_calls == ["https://example.invalid/rss"]
    assert report["sources"]["Test Feed"]["feed_status"] == "fetched"
    assert len(reports) == 1


def test_explicit_database_path_overrides_configured_default(monkeypatch):
    store_paths, init_calls, _, _ = install_collector_fakes(monkeypatch)

    report = run(
        news.collect_news(
            now=FIXED_NOW,
            database_path="override-test.db",
        )
    )

    assert store_paths == ["override-test.db"]
    assert len(init_calls) == 1
    assert report["totals"]["stored"] == 0


def test_empty_mocked_feed_completes_and_captures_report(monkeypatch):
    store_paths, init_calls, fetch_calls, reports = (
        install_collector_fakes(monkeypatch)
    )

    report = run(news.collect_news())

    assert store_paths == ["configured-test.db"]
    assert len(init_calls) == 1
    assert len(fetch_calls) == 1

    source_stats = report["sources"]["Test Feed"]

    assert source_stats["fetched"] == 0
    assert source_stats["parsed"] == 0
    assert source_stats["stored"] == 0
    assert source_stats["feed_status"] == "fetched"

    assert len(reports) == 1

    captured_report = json.loads(reports[0])
    assert captured_report["totals"]["stored"] == 0
    assert captured_report["sources"]["Test Feed"]["parsed"] == 0
