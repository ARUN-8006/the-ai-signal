
import json
import re
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from .http import AsyncFetcher
from .models import ProductRecord

HARPd_URL = (
    "https://raw.githubusercontent.com/harpd-dev/"
    "harpd-ai-datasets/main/data/products/products.json"
)

TIORAI_URL = (
    "https://raw.githubusercontent.com/tioraicom/"
    "ai-tools-dataset/main/data/ai-tools.json"
)


def normalize_name(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def normalize_url(value: str) -> str | None:
    try:
        parts = urlsplit(value.strip())

        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.password
        ):
            return None

        host = parts.hostname.lower().removeprefix("www.")

        # Preserve a non-default port.
        port = parts.port
        if port is not None:
            default_port = (
                (parts.scheme == "http" and port == 80)
                or (parts.scheme == "https" and port == 443)
            )
            if not default_port:
                host = f"{host}:{port}"

        path = parts.path.rstrip("/")

        return urlunsplit(
            (
                parts.scheme.lower(),
                host,
                path,
                parts.query,
                "",
            )
        )
    except (ValueError, AttributeError):
        return None


async def fetch_json(
    session: aiohttp.ClientSession | AsyncFetcher,
    url: str,
):
    """Fetch JSON; AsyncFetcher is preferred for compliant crawling."""
    if isinstance(session, AsyncFetcher):
        return json.loads(await session.get_text(url))

    # Backward-compatible path for existing external callers.
    async with session.get(url) as response:
        response.raise_for_status()
        return await response.json(content_type=None)


async def collect_products(limit: int = 1000) -> list[dict]:
    if not isinstance(limit, int) or isinstance(limit, bool):
        raise TypeError("limit must be an integer")

    if limit < 1:
        raise ValueError("limit must be greater than zero")

    async with AsyncFetcher(timeout_seconds=90) as fetcher:
        harpd_data = await fetch_json(fetcher, HARPd_URL)
        tiorai_data = await fetch_json(fetcher, TIORAI_URL)

    if not isinstance(harpd_data, dict):
        raise TypeError("Harpd dataset root must be a JSON object")

    harpd_products = harpd_data.get("products", [])
    tiorai_products = tiorai_data

    if not isinstance(harpd_products, list):
        raise TypeError("Harpd product schema is invalid")

    if not isinstance(tiorai_products, list):
        raise TypeError("TiorAI product schema is invalid")

    candidates = []

    # Harpd source: product catalog
    for item in harpd_products:
        if not isinstance(item, dict):
            continue

        candidates.append(
            {
                "name": item.get("name"),
                "website": item.get("website"),
                "profile_url": item.get("url"),
                "category": item.get("categoryName") or item.get("category"),
                "description": item.get("description"),
                "product_type": item.get("productType"),
                "verified": item.get("verified"),
                "source_name": "Harpd AI Product Dataset",
                "source_dataset": HARPd_URL,
                "license": "CC BY 4.0",
                "attribution": "Data from Harpd (https://harpd.com/)",
                "last_verified": item.get("updatedAt"),
            }
        )

    # TiorAI source: verified AI tools catalog
    for item in tiorai_products:
        if not isinstance(item, dict):
            continue

        candidates.append(
            {
                "name": item.get("name"),
                "website": item.get("official_url"),
                "profile_url": item.get("official_url"),
                "category": item.get("primary_category"),
                "secondary_category": item.get("secondary_category"),
                "description": item.get("short_description"),
                "pricing_model": item.get("pricing_model"),
                "platform": item.get("platform"),
                "open_source": item.get("open_source"),
                "api_available": item.get("api_available"),
                "source_name": "TiorAI Verified AI Tools Dataset",
                "source_dataset": TIORAI_URL,
                "license": "CC BY 4.0",
                "attribution": "Data from TiorAI (https://tiorai.com/)",
                "last_verified": item.get("last_verified"),
            }
        )

    records = []
    seen_names = set()
    seen_urls = set()

    skipped_missing = 0
    skipped_duplicate_names = 0
    skipped_duplicate_urls = 0

    for item in candidates:
        name = item.get("name")
        website = item.get("website")
        profile_url = item.get("profile_url")

        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(website, str)
            or not isinstance(profile_url, str)
        ):
            skipped_missing += 1
            continue

        normalized_name = normalize_name(name)
        normalized_url = normalize_url(website)
        normalized_profile = normalize_url(profile_url)

        if not normalized_url or not normalized_profile:
            skipped_missing += 1
            continue

        if normalized_name in seen_names:
            skipped_duplicate_names += 1
            continue

        if normalized_url in seen_urls:
            skipped_duplicate_urls += 1
            continue

        content = {
            key: value
            for key, value in item.items()
            if key != "source_name"
        }

        content["official_url"] = website
        content["product_name"] = name.strip()
        content["profile_url"] = profile_url

        record = ProductRecord(
            source={
                "name": item["source_name"],
                "url": profile_url,
            },
            content=content,
        )

        records.append(record.model_dump(mode="json"))

        seen_names.add(normalized_name)
        seen_urls.add(normalized_url)

        if len(records) >= limit:
            break

    print("Harpd source records:", len(harpd_products))
    print("TiorAI source records:", len(tiorai_products))
    print("Combined candidates:", len(candidates))
    print("Valid unique products:", len(records))
    print("Missing/invalid records:", skipped_missing)
    print("Duplicate names skipped:", skipped_duplicate_names)
    print("Duplicate URLs skipped:", skipped_duplicate_urls)

    if len(records) < limit:
        raise RuntimeError(
            f"Only {len(records)} unique products available; "
            f"{limit} required. No partial collection should be claimed."
        )

    return records
