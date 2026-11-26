
import argparse
import asyncio
import json
from urllib.parse import urlsplit, urlunsplit

from pydantic import HttpUrl, TypeAdapter, ValidationError

from .arxiv import collect_arxiv
from .config import settings
from .export import export_all
from .github_enrichment import enrich_github
from .jobs import collect_jobs
from .news import collect_news
from .products import collect_products
from .startups import collect_startups
from .storage import Store


def normalize_text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().split()).casefold()


def normalize_url(value):
    if not isinstance(value, str):
        return ""

    normalized = value.strip()

    try:
        parts = urlsplit(normalized)
    except ValueError:
        return normalized.rstrip("/")

    userinfo, separator, hostport = parts.netloc.rpartition("@")
    netloc = (
        userinfo + separator if separator else ""
    ) + hostport.casefold()

    return urlunsplit(
        (
            parts.scheme.casefold(),
            netloc,
            parts.path.rstrip("/"),
            parts.query,
            parts.fragment,
        )
    )


_HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)


def is_valid_http_url(value):
    if not isinstance(value, str) or not value.strip():
        return False

    normalized = value.strip()

    try:
        parts = urlsplit(normalized)

        if (
            parts.scheme.casefold() not in ("http", "https")
            or not parts.netloc
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            return False

        parts.port
        _HTTP_URL_ADAPTER.validate_python(normalized)

    except (ValueError, ValidationError):
        return False

    return True


async def _init():
    store = Store(settings.database_path)
    await store.init()
    print(f"Initialized database: {settings.database_path}")


async def _arxiv(limit):
    store = Store(settings.database_path)
    await store.init()

    papers = await collect_arxiv(limit)
    inserted = 0

    for paper in papers:
        inserted += await store.add_record(
            "RESEARCH_PAPER",
            "arXiv",
            paper["source"]["url"],
            paper,
            paper["content"].get("published_date"),
        )

    print(
        f"Fetched {len(papers)} papers; "
        f"inserted {inserted} new records."
    )


async def _startups(limit):
    if limit < 1:
        raise ValueError("Startup limit must be greater than zero.")

    store = Store(settings.database_path)
    await store.init()

    print("\nFetching AI startup dataset...")
    startups = await collect_startups(limit)

    existing_rows = await store.rows("STARTUP")

    existing_names = set()
    existing_urls = set()

    for row in existing_rows:
        try:
            payload = json.loads(row["payload_json"])
            content = payload.get("content", {})

            name = content.get("company_name")
            url = content.get("profile_url")

            if name:
                existing_names.add(normalize_text(name))

            if url:
                existing_urls.add(normalize_url(url))

        except (json.JSONDecodeError, AttributeError, TypeError):
            continue

    inserted = 0
    skipped = 0

    for startup in startups:
        if not isinstance(startup, dict):
            skipped += 1
            continue

        source = startup.get("source", {})
        content = startup.get("content", {})

        if not isinstance(source, dict) or not isinstance(content, dict):
            skipped += 1
            continue

        name = content.get("company_name")
        url = content.get("profile_url")
        source_url = source.get("url")

        if (
            not isinstance(name, str)
            or not normalize_text(name)
            or not is_valid_http_url(url)
            or not is_valid_http_url(source_url)
        ):
            skipped += 1
            continue

        normalized_name = normalize_text(name)
        normalized_url = normalize_url(url)

        if (
            normalized_name in existing_names
            or normalized_url in existing_urls
        ):
            skipped += 1
            continue

        was_inserted = await store.add_record(
            "STARTUP",
            source.get("name", "AI Startup Dataset"),
            str(source_url),
            startup,
        )

        if was_inserted:
            inserted += 1
            existing_names.add(normalized_name)
            existing_urls.add(normalized_url)
        else:
            skipped += 1

    rows = await store.rows("STARTUP")

    verified_names = set()
    verified_urls = set()
    missing_names = 0
    missing_urls = 0

    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
            content = payload.get("content", {})

            name = content.get("company_name")
            url = content.get("profile_url")

            if name:
                verified_names.add(normalize_text(name))
            else:
                missing_names += 1

            if url:
                verified_urls.add(normalize_url(url))
            else:
                missing_urls += 1

        except (json.JSONDecodeError, AttributeError, TypeError):
            missing_names += 1
            missing_urls += 1

    duplicate_names = len(rows) - missing_names - len(verified_names)
    duplicate_urls = len(rows) - missing_urls - len(verified_urls)

    print("\n========== STARTUP COLLECTION REPORT ==========")
    print("Records fetched this run:", len(startups))
    print("New records inserted:", inserted)
    print("Existing/duplicate records skipped:", skipped)
    print("Total startup records:", len(rows))
    print("Unique company names:", len(verified_names))
    print("Unique profile URLs:", len(verified_urls))
    print("Missing company names:", missing_names)
    print("Missing profile URLs:", missing_urls)
    print("Duplicate company names:", duplicate_names)
    print("Duplicate profile URLs:", duplicate_urls)

    if (
        len(verified_names) >= 1000
        and len(verified_urls) >= 1000
        and missing_names == 0
        and missing_urls == 0
        and duplicate_names == 0
        and duplicate_urls == 0
    ):
        print("STATUS: SUCCESS - 1000+ unique startups verified.")
    else:
        print("STATUS: INCOMPLETE - startup target not yet verified.")

    print("================================================")


async def _products(limit):
    if limit < 1:
        raise ValueError("Product limit must be greater than zero.")

    store = Store(settings.database_path)
    await store.init()

    print("\nFetching AI product datasets...")

    products = await collect_products(limit)

    existing_rows = await store.rows("PRODUCT")

    existing_names = set()
    existing_urls = set()

    for row in existing_rows:
        try:
            payload = json.loads(row["payload_json"])
            content = payload.get("content", {})

            name = content.get("product_name")
            url = content.get("official_url")

            if name:
                existing_names.add(normalize_text(name))

            if url:
                existing_urls.add(normalize_url(url))

        except (json.JSONDecodeError, AttributeError, TypeError):
            continue

    inserted = 0
    skipped = 0
    invalid = 0

    for product in products:
        if not isinstance(product, dict):
            invalid += 1
            continue

        source = product.get("source", {})
        content = product.get("content", {})

        if not isinstance(source, dict) or not isinstance(content, dict):
            invalid += 1
            continue

        name = content.get("product_name")
        url = content.get("official_url")
        source_url = source.get("url")

        if (
            not isinstance(name, str)
            or not normalize_text(name)
            or not is_valid_http_url(url)
            or not is_valid_http_url(source_url)
        ):
            invalid += 1
            continue

        normalized_name = normalize_text(name)
        normalized_url = normalize_url(url)

        if not normalized_name or not normalized_url:
            invalid += 1
            continue

        if (
            normalized_name in existing_names
            or normalized_url in existing_urls
        ):
            skipped += 1
            continue

        was_inserted = await store.add_record(
            "PRODUCT",
            source.get("name", "AI Product Dataset"),
            str(source_url),
            product,
        )

        if was_inserted:
            inserted += 1
            existing_names.add(normalized_name)
            existing_urls.add(normalized_url)
        else:
            skipped += 1

    rows = await store.rows("PRODUCT")

    verified_names = set()
    verified_urls = set()
    missing_names = 0
    missing_urls = 0

    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
            content = payload.get("content", {})

            name = content.get("product_name")
            url = content.get("official_url")

            if name:
                verified_names.add(normalize_text(name))
            else:
                missing_names += 1

            if url:
                verified_urls.add(normalize_url(url))
            else:
                missing_urls += 1

        except (json.JSONDecodeError, AttributeError, TypeError):
            missing_names += 1
            missing_urls += 1

    duplicate_names = len(rows) - missing_names - len(verified_names)
    duplicate_urls = len(rows) - missing_urls - len(verified_urls)

    print("\n========== PRODUCT COLLECTION REPORT ==========")
    print("Records fetched this run:", len(products))
    print("New records inserted:", inserted)
    print("Existing/duplicate records skipped:", skipped)
    print("Invalid records skipped:", invalid)
    print("Total product records:", len(rows))
    print("Unique product names:", len(verified_names))
    print("Unique official URLs:", len(verified_urls))
    print("Records missing names:", missing_names)
    print("Records missing URLs:", missing_urls)
    print("Duplicate product names:", duplicate_names)
    print("Duplicate official URLs:", duplicate_urls)

    if (
        len(verified_names) >= 1000
        and len(verified_urls) >= 1000
        and missing_names == 0
        and missing_urls == 0
        and duplicate_names == 0
        and duplicate_urls == 0
    ):
        print("\nSTATUS: SUCCESS - 1000+ unique products verified.")
    else:
        print("\nSTATUS: INCOMPLETE - product target not yet verified.")
        print("Existing database records have been preserved.")

    print("================================================")


async def _enrich_github(limit):
    await enrich_github(settings.database_path, limit)


async def _export():
    path = await export_all(settings.database_path)
    print(f"Exported workbook: {path}")


def main():
    parser = argparse.ArgumentParser(prog="ai-signal")

    sub = parser.add_subparsers(
        dest="command",
        required=True,
    )

    sub.add_parser("init-db")

    ar = sub.add_parser("collect-arxiv")
    ar.add_argument("--limit", type=int, default=1000)

    st = sub.add_parser("collect-startups")
    st.add_argument("--limit", type=int, default=1000)

    pr = sub.add_parser("collect-products")
    pr.add_argument("--limit", type=int, default=1000)

    gh = sub.add_parser("enrich-github")
    gh.add_argument("--limit", type=int, default=1000)

    sub.add_parser("export")

    jobs = sub.add_parser("collect-jobs")
    jobs.add_argument("--database", default=None)

    news = sub.add_parser("collect-news")
    news.add_argument("--database", default=None)

    args = parser.parse_args()

    if args.command == "init-db":
        asyncio.run(_init())

    elif args.command == "collect-arxiv":
        asyncio.run(_arxiv(args.limit))

    elif args.command == "collect-startups":
        asyncio.run(_startups(args.limit))

    elif args.command == "collect-products":
        asyncio.run(_products(args.limit))

    elif args.command == "enrich-github":
        asyncio.run(_enrich_github(args.limit))

    elif args.command == "collect-jobs":
        asyncio.run(collect_jobs(database_path=args.database))

    elif args.command == "collect-news":
        asyncio.run(collect_news(database_path=args.database))

    elif args.command == "export":
        asyncio.run(_export())


if __name__ == "__main__":
    main()
