import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from ai_signal.http import (
    RobotsDeniedError,
    RobotsUnavailableError,
    UnsafeDestinationError,
)
import ai_signal.jobs as jobs


class FakeResponseFetcher:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error

    async def get_text(self, url, attempts=4):
        if self.error:
            raise self.error
        return self.response


@pytest.mark.asyncio
async def test_source_result_reports_success_with_jobs():
    fetcher = FakeResponseFetcher(
        response=json.dumps({"jobs": [{"title": "AI Engineer"}]})
    )

    result = await jobs.fetch_source_result(
        fetcher, "Example", "https://example.com/jobs", "ashby"
    )

    assert result["status"] == "success_with_jobs"
    assert len(result["jobs"]) == 1
    assert result["error"] is None


@pytest.mark.asyncio
async def test_source_result_reports_success_zero_jobs():
    fetcher = FakeResponseFetcher(response='{"jobs": []}')

    result = await jobs.fetch_source_result(
        fetcher, "Example", "https://example.com/jobs", "ashby"
    )

    assert result["status"] == "success_zero_jobs"
    assert result["jobs"] == []


@pytest.mark.asyncio
async def test_source_result_distinguishes_invalid_json():
    fetcher = FakeResponseFetcher(response="not valid json")

    result = await jobs.fetch_source_result(
        fetcher, "Example", "https://example.com/jobs", "ashby"
    )

    assert result["status"] == "invalid_json"
    assert result["jobs"] == []
    assert result["error_type"] == "JSONDecodeError"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        "[]",
        '{"unexpected": []}',
        '{"jobs": "not-a-list"}',
    ],
)
async def test_source_result_rejects_invalid_response_structure(response):
    fetcher = FakeResponseFetcher(response=response)

    result = await jobs.fetch_source_result(
        fetcher, "Example", "https://example.com/jobs", "ashby"
    )

    assert result["status"] == "invalid_response"
    assert result["jobs"] == []
    assert result["error"] is not None


@pytest.mark.asyncio
async def test_source_result_reports_network_failure():
    fetcher = FakeResponseFetcher(error=RuntimeError("Mock network failure"))

    result = await jobs.fetch_source_result(
        fetcher, "Example", "https://example.com/jobs", "greenhouse"
    )

    assert result["status"] == "fetch_failed"
    assert result["jobs"] == []
    assert result["error_type"] == "RuntimeError"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_type",
    [
        UnsafeDestinationError,
        RobotsDeniedError,
        RobotsUnavailableError,
    ],
)
async def test_source_result_propagates_security_policy_errors(error_type):
    fetcher = FakeResponseFetcher(error=error_type("Security policy rejection"))

    with pytest.raises(error_type, match="Security policy rejection"):
        await jobs.fetch_source_result(
            fetcher, "Example", "https://example.com/jobs", "greenhouse"
        )


@pytest.mark.asyncio
async def test_collect_jobs_uses_configured_database_and_bounded_concurrency(
    monkeypatch, tmp_path
):
    configured_path = tmp_path / "configured" / "ai_signal.db"
    created_store_paths = []

    class FakeStore:
        def __init__(self, path):
            created_store_paths.append(path)

        async def init(self):
            pass

        async def rows(self, record_type=None):
            assert record_type == "JOB"
            return []

        async def add_record(self, *args, **kwargs):
            raise AssertionError("No records expected in this test.")

    class FakeFetcher:
        def __init__(self, concurrency):
            self.semaphore = asyncio.Semaphore(concurrency)
            self.active = 0
            self.maximum_active = 0
            self.request_count = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def get_text(self, url, attempts=4):
            async with self.semaphore:
                self.active += 1
                self.request_count += 1
                self.maximum_active = max(
                    self.maximum_active, self.active
                )
                try:
                    await asyncio.sleep(0.01)
                    return json.dumps({"jobs": []})
                finally:
                    self.active -= 1

    monkeypatch.setattr(
        jobs,
        'settings',
        SimpleNamespace(
            database_path=str(configured_path),
            max_concurrency=jobs.settings.max_concurrency,
        ),
    )
    monkeypatch.setattr(jobs, "Store", FakeStore)

    fetcher_instances = []

    def fake_fetcher_factory(concurrency):
        fetcher = FakeFetcher(concurrency)
        fetcher_instances.append(fetcher)
        return fetcher

    report = await jobs.collect_jobs(
        now=datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc),
        fetcher_factory=fake_fetcher_factory,
    )

    assert created_store_paths == [str(configured_path)]
    assert len(fetcher_instances) == 1

    fetcher = fetcher_instances[0]
    assert fetcher.request_count == len(jobs.SOURCES)
    assert fetcher.maximum_active > 1
    assert fetcher.maximum_active <= jobs.settings.max_concurrency

    assert len(report["sources"]) == len(jobs.SOURCES)
    assert all(
        item["status"] == "success_zero_jobs"
        for item in report["sources"].values()
    )
    assert report["totals"]["openings_fetched"] == 0
    assert report["totals"]["database_job_records"] == 0
