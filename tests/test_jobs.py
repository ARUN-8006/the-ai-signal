import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

import p2_jobs_collect as jobs


def run(coro):
    return asyncio.run(coro)


def test_extract_greenhouse_job():
    raw = {
        "title": "Machine Learning Engineer",
        "first_published": "2026-11-24T02:00:00Z",
        "absolute_url": "https://example.com/jobs/123",
        "location": {"name": "Remote"},
        "content": "<p>Build machine learning models.</p>",
        "departments": [{"name": "Research"}],
    }

    result = jobs.extract_job("Example", raw, "greenhouse")

    assert result is not None
    assert result["title"] == "Machine Learning Engineer"
    assert result["url"] == "https://example.com/jobs/123"
    assert result["location"] == "Remote"
    assert "Build machine learning models." in result["description"]
    assert result["department"] == "Research"
    assert result["published"].tzinfo is not None


def test_extract_ashby_job():
    raw = {
        "title": "AI Engineer",
        "publishedAt": "2026-11-24T02:00:00Z",
        "jobUrl": "https://example.com/jobs/456",
        "location": "India",
        "descriptionPlain": "Develop artificial intelligence systems.",
        "department": "Engineering",
        "team": "AI",
        "employmentType": "FullTime",
        "workplaceType": "Remote",
        "isRemote": True,
        "isListed": True,
    }

    result = jobs.extract_job("Example", raw, "ashby")

    assert result is not None
    assert result["title"] == "AI Engineer"
    assert result["url"] == "https://example.com/jobs/456"
    assert result["location"] == "India"
    assert result["department"] == "Engineering"
    assert result["team"] == "AI"
    assert result["employment_type"] == "FullTime"
    assert result["workplace_type"] == "Remote"
    assert result["is_remote"] is True


def test_unlisted_ashby_job_is_rejected():
    raw = {
        "title": "AI Engineer",
        "publishedAt": "2026-11-24T02:00:00Z",
        "jobUrl": "https://example.com/jobs/789",
        "isListed": False,
    }

    assert jobs.extract_job("Example", raw, "ashby") is None


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"title": "AI Engineer"},
        {
            "title": "AI Engineer",
            "absolute_url": "https://example.com/job",
        },
        {
            "title": "AI Engineer",
            "first_published": "not-a-date",
            "absolute_url": "https://example.com/job",
        },
        {
            "title": "AI Engineer",
            "first_published": "2026-11-24T02:00:00",
            "absolute_url": "https://example.com/job",
        },
    ],
)
def test_invalid_or_incomplete_greenhouse_job_is_rejected(raw):
    assert jobs.extract_job("Example", raw, "greenhouse") is None


def test_clean_description_removes_html():
    result = jobs.clean_description(
        "<p>Build <strong>AI</strong> systems.</p>"
    )

    assert result == "Build AI systems."


def test_ai_ml_role_accepts_relevant_engineering_role():
    assert jobs.is_ai_ml_role(
        "Machine Learning Engineer",
        "Develop and deploy machine learning models.",
    )


def test_ai_ml_role_accepts_research_department_support():
    assert jobs.is_ai_ml_role(
        "Research Engineer",
        "Develop experimental software.",
        "Research",
    )


def test_ai_ml_role_rejects_unrelated_role():
    assert not jobs.is_ai_ml_role(
        "Accountant",
        "Manage invoices and financial records.",
        "Finance",
    )


def test_ai_ml_role_does_not_accept_company_name_alone():
    assert not jobs.is_ai_ml_role(
        "Software Engineer",
        "Build internal business applications.",
        "Engineering",
    )


def test_last_24_hours_includes_exact_boundary():
    now = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
    boundary = now - timedelta(hours=24)

    assert jobs.is_within_last_24h(boundary, now)


def test_last_24_hours_rejects_older_timestamp():
    now = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
    older = now - timedelta(hours=24, seconds=1)

    assert not jobs.is_within_last_24h(older, now)


def test_last_24_hours_rejects_future_timestamp():
    now = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)
    future = now + timedelta(seconds=1)

    assert not jobs.is_within_last_24h(future, now)


def test_last_24_hours_rejects_missing_timestamp():
    assert not jobs.is_within_last_24h(None)


def test_last_24_hours_rejects_naive_timestamp():
    naive = datetime(2026, 11, 24, 12, 0)

    assert not jobs.is_within_last_24h(naive)


def test_normalize_location_handles_list():
    assert jobs.normalize_location(["India", "Remote"]) == "India, Remote"


def test_normalize_location_handles_missing_value():
    assert jobs.normalize_location(None) == "Not specified"


def test_fetch_source_success_with_mocked_response():
    class FakeFetcher:
        async def get_text(self, url, attempts=4):
            assert url == "https://example.com/jobs"
            assert attempts == 4
            return json.dumps({"jobs": [{"title": "AI Engineer"}]})

    company, source_type, result = run(
        jobs.fetch_source(
            FakeFetcher(),
            "Example",
            "https://example.com/jobs",
            "greenhouse",
        )
    )

    assert company == "Example"
    assert source_type == "greenhouse"
    assert len(result) == 1
    assert result[0]["title"] == "AI Engineer"


def test_fetch_source_handles_invalid_json():
    class FakeFetcher:
        async def get_text(self, url, attempts=4):
            return "not valid json"

    company, source_type, result = run(
        jobs.fetch_source(
            FakeFetcher(),
            "Example",
            "https://example.com/jobs",
            "ashby",
        )
    )

    assert company == "Example"
    assert source_type == "ashby"
    assert result == []


def test_fetch_source_handles_network_failure():
    class FakeFetcher:
        async def get_text(self, url, attempts=4):
            raise RuntimeError("Mock network failure")

    company, source_type, result = run(
        jobs.fetch_source(
            FakeFetcher(),
            "Example",
            "https://example.com/jobs",
            "greenhouse",
        )
    )

    assert company == "Example"
    assert source_type == "greenhouse"
    assert result == []
