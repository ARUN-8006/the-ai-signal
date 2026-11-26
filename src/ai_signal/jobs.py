
import asyncio
import json
import re
import html
from datetime import datetime, timezone
from html.parser import HTMLParser

from ai_signal.http import (
    AsyncFetcher,
    RobotsDeniedError,
    RobotsUnavailableError,
    UnsafeDestinationError,
)
from ai_signal.dates import normalize_date, is_within_last_24h
from ai_signal.storage import Store
from ai_signal.config import settings


SOURCES = {
    "Anthropic": (
        "https://boards-api.greenhouse.io/v1/boards/anthropic/jobs?content=true",
        "greenhouse",
    ),
    "Scale AI": (
        "https://boards-api.greenhouse.io/v1/boards/scaleai/jobs",
        "greenhouse",
    ),
    "Mistral AI": (
        "https://api.ashbyhq.com/posting-api/job-board/mistral.ai",
        "ashby",
    ),
    "Perplexity": (
        "https://api.ashbyhq.com/posting-api/job-board/perplexity",
        "ashby",
    ),
    "Cohere Health": (
        "https://boards-api.greenhouse.io/v1/boards/coherehealth/jobs",
        "greenhouse",
    ),
    "OpenAI": (
        "https://api.ashbyhq.com/posting-api/job-board/openai",
        "ashby",
    ),
    "xAI": (
        "https://boards-api.greenhouse.io/v1/boards/xai/jobs?content=true",
        "greenhouse",
    ),
    "Thinking Machines Lab": (
        "https://api.ashbyhq.com/posting-api/job-board/thinkingmachines",
        "ashby",
    ),
}


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        text = " ".join(data.split())
        if text:
            self.parts.append(text)


def clean_description(value):
    if not value:
        return ""

    decoded = html.unescape(str(value))
    parser = TextExtractor()

    try:
        parser.feed(decoded)
        return " ".join(parser.parts)
    except Exception:
        return re.sub(r"<[^>]+>", " ", decoded).strip()


def normalize_location(value):
    if isinstance(value, dict):
        return value.get("name") or json.dumps(value, ensure_ascii=False)

    if isinstance(value, list):
        return ", ".join(str(x) for x in value)

    return str(value or "Not specified")


def is_ai_ml_role(title, description, department=""):
    """
    Conservative role-based filter.
    Employer name alone is never enough to qualify a job.
    """

    title_text = (title or "").casefold()
    body = (description or "").casefold()
    department_text = (department or "").casefold()

    title_signals = (
        "research engineer",
        "research scientist",
        "machine learning",
        "ml engineer",
        "ai engineer",
        "applied scientist",
        "deep learning",
        "llm engineer",
        "reinforcement learning",
        "model training",
    )

    technical_signals = (
        "machine learning",
        "reinforcement learning",
        "deep learning",
        "post-training",
        "pre-training",
        "model training",
        "neural network",
        "large language model",
        "reward model",
        "fine-tuning",
        "fine tuning",
        "model evaluation",
        "training data",
        "ml infrastructure",
        "machine learning infrastructure",
        "data science",
        "inference",
    )

    has_role_signal = any(x in title_text for x in title_signals)
    has_technical_evidence = any(x in body for x in technical_signals)

    # Department is supporting evidence, not a standalone reason.
    technical_department = any(
        x in department_text
        for x in ("research", "machine learning", "artificial intelligence")
    )

    return (
        has_role_signal
        and (has_technical_evidence or technical_department)
    )


async def fetch_source_result(fetcher, company, url, source_type):
    """Fetch one job board and preserve its actual outcome."""

    try:
        raw = await fetcher.get_text(url, attempts=4)
    except (UnsafeDestinationError, RobotsDeniedError, RobotsUnavailableError):
        raise
    except Exception as exc:
        return {
            "company": company,
            "source_type": source_type,
            "status": "fetch_failed",
            "jobs": [],
            "error_type": type(exc).__name__,
            "error": str(exc),
        }

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        return {
            "company": company,
            "source_type": source_type,
            "status": "invalid_json",
            "jobs": [],
            "error_type": type(exc).__name__,
            "error": str(exc),
        }

    if not isinstance(data, dict):
        return {
            "company": company,
            "source_type": source_type,
            "status": "invalid_response",
            "jobs": [],
            "error_type": "UnexpectedResponseType",
            "error": "API response must be a JSON object.",
        }

    jobs = data.get("jobs")

    if not isinstance(jobs, list):
        return {
            "company": company,
            "source_type": source_type,
            "status": "invalid_response",
            "jobs": [],
            "error_type": "InvalidJobsField",
            "error": "API response must contain a jobs list.",
        }

    return {
        "company": company,
        "source_type": source_type,
        "status": "success_with_jobs" if jobs else "success_zero_jobs",
        "jobs": jobs,
        "error_type": None,
        "error": None,
    }


async def fetch_source(fetcher, company, url, source_type):
    """Backward-compatible three-value fetch interface."""

    result = await fetch_source_result(
        fetcher, company, url, source_type
    )

    print(f"\n========== {company} ==========")
    print("FETCH:", result["status"].upper())
    print("TOTAL OPENINGS:", len(result["jobs"]))

    if result["error"]:
        print("ERROR TYPE:", result["error_type"])
        print("ERROR:", result["error"])

    return company, source_type, result["jobs"]



def extract_job(company, job, source_type):
    if source_type == "greenhouse":
        title = job.get("title") or ""
        published_raw = job.get("first_published")
        url = job.get("absolute_url") or ""
        location = normalize_location(job.get("location"))
        description = clean_description(job.get("content"))
        department = ", ".join(
            x.get("name", "")
            for x in job.get("departments", [])
            if isinstance(x, dict)
        )
        team = ""
        employment_type = ""
        workplace_type = ""
        is_remote = None

    else:
        title = job.get("title") or ""
        published_raw = job.get("publishedAt")
        url = job.get("jobUrl") or job.get("applyUrl") or ""
        location = normalize_location(job.get("location"))
        description = clean_description(
            job.get("descriptionPlain") or job.get("descriptionHtml")
        )
        department = job.get("department") or ""
        team = job.get("team") or ""
        employment_type = job.get("employmentType") or ""
        workplace_type = job.get("workplaceType") or ""
        is_remote = job.get("isRemote")

        if job.get("isListed") is False:
            return None

    published = normalize_date(published_raw)

    if not title or not url or published is None:
        return None

    return {
        "title": title.strip(),
        "url": url.strip(),
        "published": published,
        "location": location,
        "description": description,
        "department": department,
        "team": team,
        "employment_type": employment_type,
        "workplace_type": workplace_type,
        "is_remote": is_remote,
    }


async def collect_jobs(
    database_path=None,
    now=None,
    store=None,
    fetcher_factory=AsyncFetcher,
):
    """Collect recent AI/ML jobs with bounded concurrent source fetching."""

    now = now or datetime.now(timezone.utc)

    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")

    now = now.astimezone(timezone.utc)

    if store is None:
        store = Store(database_path or settings.database_path)

    await store.init()

    fetched_total = 0
    recent_total = 0
    relevant_total = 0
    inserted_total = 0
    duplicate_total = 0
    excluded_total = 0
    outside_window_total = 0

    source_reports = {}

    async with fetcher_factory(
        concurrency=settings.max_concurrency
    ) as fetcher:
        tasks = [
            fetch_source_result(
                fetcher,
                company,
                url,
                source_type,
            )
            for company, (url, source_type) in SOURCES.items()
        ]

        results = await asyncio.gather(*tasks)

    for result in results:
        company = result["company"]
        source_type = result["source_type"]
        jobs = result["jobs"]

        company_recent = 0
        company_relevant = 0
        company_inserted = 0
        company_duplicates = 0
        company_excluded = 0
        company_outside_window = 0

        print(f"\n========== {company} ==========")
        print("SOURCE STATUS:", result["status"].upper())
        print("TOTAL OPENINGS:", len(jobs))

        if result["error"]:
            print("ERROR TYPE:", result["error_type"])
            print("ERROR:", result["error"])

        for raw_job in jobs:
            fetched_total += 1

            if not isinstance(raw_job, dict):
                excluded_total += 1
                company_excluded += 1
                continue

            job = extract_job(company, raw_job, source_type)

            if job is None:
                excluded_total += 1
                company_excluded += 1
                continue

            if not is_within_last_24h(job["published"], now):
                outside_window_total += 1
                company_outside_window += 1
                continue

            recent_total += 1
            company_recent += 1

            if not is_ai_ml_role(
                job["title"],
                job["description"],
                job["department"],
            ):
                excluded_total += 1
                company_excluded += 1
                continue

            relevant_total += 1
            company_relevant += 1

            payload = {
                "schemaVersion": "1.0",
                "recordType": "JOB",
                "source": {
                    "name": company,
                    "url": job["url"],
                    "api_source": SOURCES[company][0],
                },
                "content": {
                    "company_name": company,
                    "job_title": job["title"],
                    "job_url": job["url"],
                    "location": job["location"],
                    "department": job["department"],
                    "team": job["team"],
                    "employment_type": job["employment_type"],
                    "workplace_type": job["workplace_type"],
                    "is_remote": job["is_remote"],
                    "description": job["description"],
                    "ai_relevance": "relevant",
                    "publication_date": job["published"].isoformat(),
                },
                "collectedAt": now.isoformat(),
            }

            was_inserted = await store.add_record(
                "JOB",
                company,
                job["url"],
                payload,
                job["published"].isoformat(),
            )

            if was_inserted:
                inserted_total += 1
                company_inserted += 1
            else:
                duplicate_total += 1
                company_duplicates += 1

        source_reports[company] = {
            "status": result["status"],
            "openings": len(jobs),
            "recent_24h": company_recent,
            "ai_ml_relevant": company_relevant,
            "inserted": company_inserted,
            "duplicates": company_duplicates,
            "excluded_or_invalid": company_excluded,
            "outside_24h_window": company_outside_window,
            "error_type": result["error_type"],
            "error": result["error"],
        }

        print(f"\n{company} REPORT")
        print("Published last 24h:", company_recent)
        print("AI/ML relevant:", company_relevant)
        print("New records inserted:", company_inserted)
        print("Duplicates:", company_duplicates)

    rows = await store.rows("JOB")

    totals = {
        "openings_fetched": fetched_total,
        "published_last_24h": recent_total,
        "ai_ml_relevant": relevant_total,
        "inserted": inserted_total,
        "duplicates": duplicate_total,
        "excluded_or_invalid": excluded_total,
        "outside_24h_window": outside_window_total,
        "database_job_records": len(rows),
    }

    print("\n========== JOB COLLECTION SUMMARY ==========")
    for key, value in totals.items():
        print(f"{key.replace('_', ' ').title()}: {value}")
    print("=============================================")

    return {
        "started_at": now.isoformat(),
        "sources": source_reports,
        "totals": totals,
    }


async def main():
    return await collect_jobs()


if __name__ == "__main__":
    asyncio.run(main())
