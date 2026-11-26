import asyncio
import re
from urllib.parse import quote

import feedparser

from .config import settings
from .http import AsyncFetcher

ARXIV_QUERY = 'cat:cs.AI OR cat:cs.LG OR cat:cs.CL OR cat:cs.CV'

async def collect_arxiv(limit: int = 1000) -> list[dict]:
    """Fetch public ArXiv Atom API pages. Respect API guidance and use modest pacing."""
    results, start, page_size = [], 0, 100
    async with AsyncFetcher(concurrency=min(3, settings.max_concurrency)) as fetcher:
        while len(results) < limit:
            url = (f"https://export.arxiv.org/api/query?search_query={quote(ARXIV_QUERY)}"
                   f"&start={start}&max_results={min(page_size, limit-len(results))}"
                   "&sortBy=submittedDate&sortOrder=descending")
            xml = await fetcher.get_text(url)
            feed = feedparser.parse(xml)
            if not feed.entries:
                break
            for e in feed.entries:
                links = [l.href for l in e.get("links", []) if l.get("type") == "text/html"]
                paper_url = links[0] if links else e.get("id")
                repo = None
                # ArXiv metadata does not reliably expose GitHub links; don't guess.
                results.append({
                    "schemaVersion": "1.0", "recordType": "RESEARCH_PAPER",
                    "source": {"name": "arXiv", "url": paper_url},
                    "content": {
                        "title": re.sub(r"\s+", " ", e.get("title", "")).strip(),
                        "authors": [a.name for a in e.get("authors", [])],
                        "paper_url": paper_url, "github_url": repo, "github_stars": None,
                        "published_date": e.get("published"),
                        "github_metric_status": "not_linked_in_source"
                    }
                })
            start += len(feed.entries)
            if len(feed.entries) < page_size:
                break
            await asyncio.sleep(3)
    return results[:limit]
