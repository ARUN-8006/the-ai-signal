import asyncio
import calendar
import json
import re
import sqlite3
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import aiohttp
import feedparser
from bs4 import BeautifulSoup

from ai_signal.config import settings
from ai_signal.dates import is_within_last_24h, normalize_date
from ai_signal.http import AsyncFetcher
from ai_signal.news_review import review_news
from ai_signal.relevance import classify_ai_relevance
from ai_signal.storage import Store

NEWS_SOURCES = {
    "OpenAI": "https://openai.com/news/rss.xml",
    "Google DeepMind": "https://deepmind.google/blog/rss.xml",
    "TechCrunch AI": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "The Verge AI": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "MIT Technology Review AI": "https://www.technologyreview.com/topic/artificial-intelligence/feed/",
}


def entry_date(entry):
    """Return an aware UTC publication datetime, or None."""
    for field in ("published_parsed", "updated_parsed"):
        value = entry.get(field)
        if value:
            try:
                return datetime.fromtimestamp(
                    calendar.timegm(value), tz=timezone.utc
                )
            except (TypeError, ValueError, OverflowError):
                continue

    for field in ("published", "updated", "created"):
        value = entry.get(field)
        if not isinstance(value, str) or not value:
            continue
        result = normalize_date(value)
        if result is not None:
            return result
        try:
            result = parsedate_to_datetime(value)
            if result.tzinfo is not None:
                return result.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            continue
    return None


def clean_html(html):
    soup = BeautifulSoup(html or "", "html.parser")
    for node in soup([
        "script", "style", "noscript", "nav", "footer",
        "header", "aside", "form",
    ]):
        node.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def extract_full_text(html):
    """Extract article body text, not just RSS description."""
    soup = BeautifulSoup(html or "", "html.parser")
    for node in soup([
        "script", "style", "noscript", "nav", "footer",
        "header", "aside", "form",
    ]):
        node.decompose()

    selectors = [
        "article", '[itemprop="articleBody"]', ".article-content",
        ".article-body", ".entry-content", ".post-content",
        ".story-body", "main",
    ]
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            paragraphs = [p.get_text(" ", strip=True) for p in node.select("p")]
            text = re.sub(r"\s+", " ", " ".join(p for p in paragraphs if p)).strip()
            if len(text) >= 200:
                return text
            fallback = clean_html(str(node))
            if len(fallback) >= 200:
                return fallback

    paragraphs = [p.get_text(" ", strip=True) for p in soup.select("p")]
    text = re.sub(r"\s+", " ", " ".join(p for p in paragraphs if p)).strip()
    return text if len(text) >= 200 else None


def get_entry_url(entry):
    link = entry.get("link")
    return link.strip() if isinstance(link, str) else None


def get_feed_full_content(entry):
    """Use RSS full-content fields only as a fallback."""
    for item in entry.get("content") or []:
        value = item.get("value", "")
        text = clean_html(value)
        if len(text) >= 500:
            return text
    encoded = entry.get("content:encoded")
    if encoded:
        text = clean_html(encoded)
        if len(text) >= 500:
            return text
    return None


async def classify_news_item(title, full_text):
    """Apply deterministic classification first and LLM only to review labels."""
    deterministic_label, deterministic_reason = classify_ai_relevance(
        title, full_text
    )
    audit = None
    final_label = deterministic_label

    if deterministic_label == "review":
        llm_result = await review_news(title, full_text)
        candidate = llm_result.get("decision")
        if candidate in {"relevant", "irrelevant", "review"}:
            final_label = candidate
        else:
            final_label = "review"
        audit = llm_result.get("audit")

    return {
        "decision": final_label,
        "deterministic_decision": deterministic_label,
        "deterministic_reason": deterministic_reason,
        "llm_review": audit,
    }


def _write_report(report_json):
    """Write the collection report using a synchronous worker."""
    report_path = Path("exports/news_collection_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_json, encoding="utf-8")


async def collect_news(now=None, database_path=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)

    store = Store(database_path or settings.database_path)
    await store.init()

    counter_keys = (
        "fetched", "parsed", "rejected", "relevance_review",
        "relevance_irrelevant", "llm_reviewed", "llm_relevant",
        "llm_irrelevant", "llm_fallback_review", "stored",
        "duplicates", "errors",
    )
    report = {
        "started_at": now.isoformat(),
        "sources": {},
        "totals": {key: 0 for key in counter_keys},
    }

    async with AsyncFetcher(concurrency=5) as fetcher:
        for source_name, feed_url in NEWS_SOURCES.items():
            stats = {
                "feed_status": "not_started",
                **{key: 0 for key in counter_keys},
            }
            try:
                feed_text = await fetcher.get_text(feed_url)
                stats["feed_status"] = "fetched"
                feed = feedparser.parse(feed_text)
                stats["fetched"] = len(feed.entries)
                if not feed.entries:
                    stats["errors"] += 1

                for entry in feed.entries:
                    stats["parsed"] += 1
                    article_url = get_entry_url(entry)
                    title = str(entry.get("title", "")).strip()
                    published = entry_date(entry)

                    if not article_url or not title:
                        stats["rejected"] += 1
                        continue
                    if not is_within_last_24h(published, now):
                        stats["rejected"] += 1
                        continue

                    try:
                        article_html = await fetcher.get_text(article_url)
                        full_text = extract_full_text(article_html)
                        if not full_text:
                            full_text = get_feed_full_content(entry)
                        if not full_text:
                            stats["rejected"] += 1
                            continue

                        classification = await classify_news_item(title, full_text)
                        deterministic = classification["deterministic_decision"]
                        final_decision = classification["decision"]

                        if deterministic == "review":
                            stats["relevance_review"] += 1
                            stats["llm_reviewed"] += int(
                                bool(classification["llm_review"]
                                     and classification["llm_review"].get("llm_attempted"))
                            )
                            if final_decision == "relevant":
                                stats["llm_relevant"] += 1
                            elif final_decision == "irrelevant":
                                stats["llm_irrelevant"] += 1
                            else:
                                stats["llm_fallback_review"] += 1
                        elif deterministic == "irrelevant":
                            stats["relevance_irrelevant"] += 1

                        if final_decision != "relevant":
                            stats["rejected"] += 1
                            print(
                                f"[NEWS FILTER] {final_decision.upper()} "
                                f"| {title}"
                            )
                            continue

                        payload = {
                            "schemaVersion": "1.0",
                            "recordType": "NEWS",
                            "source": {"name": source_name, "url": feed_url},
                            "content": {
                                "title": title,
                                "url": article_url,
                                "text": full_text,
                                "summary": str(entry.get("summary", ""))[:3000],
                                "published_at": published.isoformat(),
                                "full_text_extracted": True,
                                # ai_relevance is the final retention decision.
                                "ai_relevance": final_decision,
                                # Preserve the original deterministic assessment.
                                "deterministic_ai_relevance": deterministic,
                                "relevance_reason": classification[
                                    "deterministic_reason"
                                ],
                                "llm_review": classification["llm_review"],
                            },
                            "collectedAt": now.isoformat(),
                        }

                        inserted = await store.add_record(
                            "NEWS", source_name, article_url, payload,
                            published.isoformat(),
                        )
                        if inserted:
                            stats["stored"] += 1
                            print(f"[NEWS STORED] {title}")
                        else:
                            stats["duplicates"] += 1

                    except asyncio.CancelledError:
                        raise
                    except (
                        aiohttp.ClientError,
                        asyncio.TimeoutError,
                        sqlite3.Error,
                        ValueError,
                        TypeError,
                        RuntimeError,
                    ):
                        # Keep logs free of article contents and provider secrets.
                        stats["errors"] += 1

            except asyncio.CancelledError:
                raise
            except (
                aiohttp.ClientError,
                asyncio.TimeoutError,
                sqlite3.Error,
                ValueError,
                TypeError,
                RuntimeError,
            ):
                stats["feed_status"] = "failed"
                stats["errors"] += 1

            report["sources"][source_name] = stats
            for key in counter_keys:
                report["totals"][key] += stats[key]
            print(f"\n[{source_name}]")
            print(json.dumps(stats, indent=2))

    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report_json = json.dumps(report, indent=2, ensure_ascii=False)
    await asyncio.to_thread(_write_report, report_json)

    print("\n========== NEWS COLLECTION TOTAL ==========")
    print(json.dumps(report["totals"], indent=2))
    return report


if __name__ == "__main__":
    asyncio.run(collect_news())
