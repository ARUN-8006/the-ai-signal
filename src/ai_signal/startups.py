
import csv
import io
import re

from .http import AsyncFetcher
from .models import StartupRecord

DATASET_URL = (
    "https://raw.githubusercontent.com/"
    "runsmlee/ai-startup-dataset/main/ai-startups.csv"
)

SOURCE_NAME = "AI Market Watch - AI Startup Dataset"

ATTRIBUTION = (
    "AI Market Watch, AI Startup Dataset, "
    "https://www.ai-market-watch.com"
)


def normalize_name(value: str) -> str:
    """Normalize a company name for duplicate detection."""
    return re.sub(r"\s+", " ", value.strip()).casefold()


def valid_http_url(value: str) -> bool:
    return value.startswith(("https://", "http://"))


async def collect_startups(limit: int = 1000) -> list[dict]:
    """
    Fetch curated AI startup records from the CC BY 4.0 dataset.

    Only source-provided facts are stored.
    Missing company websites are not guessed.
    """

    if limit < 1:
        raise ValueError("limit must be greater than zero")

    async with AsyncFetcher(timeout_seconds=60) as fetcher:
        csv_text = await fetcher.get_text(DATASET_URL)

    reader = csv.DictReader(io.StringIO(csv_text))

    required_columns = {
        "company_name",
        "category",
        "country_code",
        "year_founded",
        "funding_range",
        "profile_url",
    }

    available_columns = set(reader.fieldnames or [])

    if not required_columns.issubset(available_columns):
        missing = required_columns - available_columns
        raise ValueError(
            f"Dataset schema mismatch. Missing columns: {sorted(missing)}"
        )

    records = []
    seen_names = set()
    seen_urls = set()

    for row in reader:
        name = (row.get("company_name") or "").strip()
        profile_url = (row.get("profile_url") or "").strip()

        if not name or not valid_http_url(profile_url):
            continue

        normalized_name = normalize_name(name)
        normalized_url = profile_url.rstrip("/").casefold()

        if normalized_name in seen_names:
            continue

        if normalized_url in seen_urls:
            continue

        seen_names.add(normalized_name)
        seen_urls.add(normalized_url)

        content = {
            "company_name": name,
            "category": (row.get("category") or "").strip() or None,
            "country_code": (
                (row.get("country_code") or "").strip() or None
            ),
            "year_founded": (
                (row.get("year_founded") or "").strip() or None
            ),
            "funding_range": (
                (row.get("funding_range") or "").strip() or None
            ),
            "profile_url": profile_url,

            # The source dataset does not provide company websites.
            "website": None,
            "website_status": "not_provided_by_source",

            "data_source": DATASET_URL,
            "license": "CC BY 4.0",
            "attribution": ATTRIBUTION,
        }

        record = StartupRecord(
            source={
                "name": SOURCE_NAME,
                "url": profile_url,
            },
            content=content,
        )

        records.append(record.model_dump(mode="json"))

        if len(records) >= limit:
            break

    return records
