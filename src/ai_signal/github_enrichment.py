
import asyncio
import json
import random
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import aiohttp
import feedparser

from .config import settings
from .storage import Store

ARXIV_API = "https://export.arxiv.org/api/query"
GITHUB_API = "https://api.github.com"
GITHUB_CACHE_TTL_SECONDS = settings.github_cache_ttl_seconds


def _github_request_headers():
    """Return authentication headers only for GitHub API requests."""
    if settings.github_token:
        return {"Authorization": f"Bearer {settings.github_token}"}
    return {}

ARXIV_ID_PATTERN = re.compile(r"/(?:abs|pdf)/([^/?#]+)", re.IGNORECASE)
GITHUB_PATTERN = re.compile(
    r"""(?<![A-Za-z0-9+.-])https?://github\.com/[^\s<>"']+""",
    re.IGNORECASE,
)


def parse_github_repository_url(repo_url):
    """Return canonical owner/repository for a strictly valid GitHub URL."""
    if not isinstance(repo_url, str) or not repo_url:
        return None

    try:
        parsed = urlparse(repo_url)
        port = parsed.port
    except (TypeError, ValueError):
        return None

    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname is None
        or parsed.hostname.lower() != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        return None

    parts = parsed.path.split("/")
    if len(parts) != 3 or parts[0] != "":
        return None

    owner, repo = parts[1], parts[2]
    segment_pattern = re.compile(r"^[A-Za-z0-9_.-]+$")

    if (
        not segment_pattern.fullmatch(owner)
        or not segment_pattern.fullmatch(repo)
        or owner in (".", "..")
        or repo in (".", "..")
    ):
        return None

    repo = repo.removesuffix(".git")
    if not repo or repo in (".", ".."):
        return None

    return owner, repo


def _is_valid_cached_verification(
    content,
    repo_url,
    now=None,
    ttl_seconds=GITHUB_CACHE_TTL_SECONDS,
):
    """Accept only structurally valid and fresh GitHub verification results."""
    repository = parse_github_repository_url(repo_url)
    if repository is None or not isinstance(content, dict):
        return False

    if (
        not isinstance(ttl_seconds, int)
        or isinstance(ttl_seconds, bool)
        or ttl_seconds <= 0
    ):
        return False

    checked_at = content.get("github_checked_at")
    if not isinstance(checked_at, str) or not checked_at.strip():
        return False

    try:
        checked_datetime = datetime.fromisoformat(
            checked_at.strip().replace("Z", "+00:00")
        )
    except (ValueError, TypeError, OverflowError):
        return False

    if checked_datetime.tzinfo is None:
        return False

    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        return False

    checked_datetime = checked_datetime.astimezone(timezone.utc)
    now = now.astimezone(timezone.utc)
    age = now - checked_datetime

    if age < timedelta(0) or age > timedelta(seconds=ttl_seconds):
        return False

    status = content.get("github_verification_status")
    stars = content.get("github_stars")
    full_name = content.get("github_repo_name")
    metric_status = content.get("github_metric_status")
    expected_name = f"{repository[0]}/{repository[1]}"

    if status == "verified":
        return (
            isinstance(stars, int)
            and not isinstance(stars, bool)
            and stars >= 0
            and isinstance(full_name, str)
            and full_name.casefold() == expected_name.casefold()
            and metric_status == "verified_stars"
        )

    if status == "not_found":
        return (
            stars is None
            and full_name is None
            and metric_status == "repository_not_found"
        )

    return False



def _apply_github_result(content, result):
    """Apply a repository verification result without retaining stale 404 data."""
    status = result["status"]
    content["github_verification_status"] = status

    if result.get("checked_at"):
        content["github_checked_at"] = result["checked_at"]

    if status == "verified":
        content["github_stars"] = result.get("stars")
        content["github_repo_name"] = result.get("full_name")
        content["github_metric_status"] = "verified_stars"

    elif status == "not_found":
        content["github_stars"] = None
        content["github_repo_name"] = None
        content["github_metric_status"] = "repository_not_found"

    elif status == "rate_limited":
        content["github_metric_status"] = "rate_limited"

    else:
        content["github_metric_status"] = status

    return status


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def paper_id(url):
    match = ARXIV_ID_PATTERN.search(url or "")
    if not match:
        return None
    return re.sub(r"v\d+$", "", match.group(1))


def extract_repositories(text):
    found = set()

    for match in GITHUB_PATTERN.findall(text or ""):
        clean = match.rstrip(".,;:!?)]}\\\"'")
        repository = parse_github_repository_url(clean)

        if repository is not None:
            owner, repo = repository
            found.add(f"https://github.com/{owner}/{repo}")

    return sorted(found)

async def fetch_arxiv_entries(session, ids):
    entries = {}

    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]

        for attempt in range(3):
            try:
                async with session.get(
                    ARXIV_API,
                    params={
                        "id_list": ",".join(batch),
                        "max_results": str(len(batch)),
                    },
                ) as response:
                    response.raise_for_status()
                    xml = await response.text()

                feed = feedparser.parse(xml)

                for entry in feed.entries:
                    key = paper_id(entry.get("id", ""))
                    if key:
                        entries[key] = entry

                break

            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                if attempt == 2:
                    print("arXiv batch failed:", type(exc).__name__)
                else:
                    await asyncio.sleep(3 * (attempt + 1))

        if start + 50 < len(ids):
            await asyncio.sleep(3)

    return entries


async def github_rate_limit(session):
    """Check remaining GitHub core quota before repository requests."""
    try:
        async with session.get(
        f"{GITHUB_API}/rate_limit",
        headers=_github_request_headers(),
        allow_redirects=False,
    ) as response:
            if response.status != 200:
                return None, None

            data = await response.json()
            core = data.get("resources", {}).get("core", {})

            remaining = core.get("remaining")
            reset = core.get("reset")

            return remaining, reset

    except (aiohttp.ClientError, asyncio.TimeoutError):
        return None, None


async def github_repository_info(session, repo_url):
    repository = parse_github_repository_url(repo_url)

    if repository is None:
        return {"status": "invalid_url", "stars": None}

    owner, repo = repository
    api_url = f"{GITHUB_API}/repos/{owner}/{repo}"

    for attempt in range(3):
        try:
            async with session.get(
                api_url,
                headers=_github_request_headers(),
                allow_redirects=False,
            ) as response:
                checked_at = now_utc()

                if response.status == 200:
                    try:
                        data = await response.json()
                    except (ValueError, TypeError, aiohttp.ClientError):
                        data = None

                    if not isinstance(data, dict):
                        return {
                            "status": "invalid_response",
                            "stars": None,
                            "checked_at": checked_at,
                        }

                    full_name = data.get("full_name")
                    stars = data.get("stargazers_count")
                    expected_name = f"{owner}/{repo}"

                    if not (
                        isinstance(full_name, str)
                        and full_name.casefold() == expected_name.casefold()
                        and isinstance(stars, int)
                        and not isinstance(stars, bool)
                        and stars >= 0
                    ):
                        return {
                            "status": "invalid_response",
                            "stars": None,
                            "checked_at": checked_at,
                        }

                    return {
                        "status": "verified",
                        "stars": stars,
                        "full_name": full_name,
                        "checked_at": checked_at,
                    }

                if response.status == 404:
                    return {
                        "status": "not_found",
                        "stars": None,
                        "checked_at": checked_at,
                    }

                if response.status in (403, 429):
                    remaining = response.headers.get("X-RateLimit-Remaining")

                    if remaining == "0" or response.status == 429:
                        return {
                            "status": "rate_limited",
                            "stars": None,
                            "checked_at": checked_at,
                        }

                    return {
                        "status": "forbidden",
                        "stars": None,
                        "checked_at": checked_at,
                    }

                if response.status >= 500 and attempt < 2:
                    await asyncio.sleep(
                        (2 ** attempt) + random.uniform(0.2, 0.8)
                    )
                    continue

                return {
                    "status": f"http_{response.status}",
                    "stars": None,
                    "checked_at": checked_at,
                }

        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt < 2:
                await asyncio.sleep(
                    (2 ** attempt) + random.uniform(0.2, 0.8)
                )
            else:
                return {
                    "status": "api_error",
                    "stars": None,
                    "checked_at": now_utc(),
                }

    return {"status": "api_error", "stars": None}

async def enrich_github(db_path="data/ai_signal.db", limit=1000):
    store = Store(db_path)
    rows = (await store.rows("RESEARCH_PAPER"))[:limit]

    paper_updates = {}
    missing_arxiv_ids = []
    id_to_rows = {}

    # Load existing records. Do not discard previously collected data.
    for row in rows:
        payload = json.loads(row["payload_json"])
        content = payload.setdefault("content", {})
        key = paper_id(row["source_url"])

        paper_updates[row["id"]] = (row, payload)

        if not key:
            continue

        id_to_rows.setdefault(key, []).append(row)

        # Fetch arXiv metadata only if it has never been stored.
        if "arxiv_comment" not in content:
            missing_arxiv_ids.append(key)

    timeout = aiohttp.ClientTimeout(total=45)
    headers = {"User-Agent": "The-AI-Signal-Research-Crawler"}

    async with aiohttp.ClientSession(
        timeout=timeout,
        headers=headers,
    ) as session:

        entries = {}

        if missing_arxiv_ids:
            unique_missing = list(dict.fromkeys(missing_arxiv_ids))
            print("Fetching missing arXiv metadata:", len(unique_missing))
            entries = await fetch_arxiv_entries(session, unique_missing)
        else:
            print("All existing arXiv comments are already stored.")

        # Add newly fetched comments and repository links.
        for key, matching_rows in id_to_rows.items():
            entry = entries.get(key)

            for row in matching_rows:
                _, payload = paper_updates[row["id"]]
                content = payload.setdefault("content", {})

                if entry:
                    comment = entry.get("arxiv_comment") or ""
                    source_links = " ".join(
                        link.get("href", "")
                        for link in entry.get("links", [])
                    )
                    content["arxiv_comment"] = comment
                    repositories = extract_repositories(
                        comment + " " + source_links
                    )
                else:
                    repositories = content.get("github_repositories", [])

                # Preserve previously discovered repositories.
                old_repositories = content.get("github_repositories", [])
                repositories = sorted(set(old_repositories) | set(repositories))

                content["github_repositories"] = repositories

                if repositories and not content.get("github_url"):
                    content["github_url"] = repositories[0]

                if content.get("github_url") and not content.get(
                    "github_verification_status"
                ):
                    content["github_verification_status"] = "pending"

        # Build repository -> record mapping from stored data.
        repository_to_records = {}

        for record_id, (row, payload) in paper_updates.items():
            content = payload["content"]
            repo_url = content.get("github_url")

            if repo_url:
                repository_to_records.setdefault(repo_url, []).append(record_id)

        # Reuse already verified results instead of repeating API calls.
        cached_results = {}

        for repo_url, record_ids in repository_to_records.items():
            for record_id in record_ids:
                content = paper_updates[record_id][1]["content"]
                status = content.get("github_verification_status")

                if (
                    status in ("verified", "not_found")
                    and _is_valid_cached_verification(content, repo_url)
                ):
                    cached_results[repo_url] = {
                        "status": status,
                        "stars": content.get("github_stars"),
                        "full_name": content.get("github_repo_name"),
                        "checked_at": content.get("github_checked_at"),
                    }
                    break

        # Only spend a quota request when at least one repository is uncached.
        repositories_to_verify = [
            repo_url
            for repo_url in repository_to_records
            if repo_url not in cached_results
        ]
        repo_results = dict(cached_results)

        if repositories_to_verify:
            remaining, reset_timestamp = await github_rate_limit(session)

            if remaining is None:
                print("Could not confirm GitHub API quota. Skipping API calls.")
                quota_available = False
            else:
                print("GitHub API requests remaining:", remaining)
                quota_available = remaining > 0

            if reset_timestamp:
                reset_time = datetime.fromtimestamp(
                    reset_timestamp, timezone.utc
                ).astimezone().isoformat()
                print("GitHub quota reset:", reset_time)

            if quota_available:
                for repo_url in repositories_to_verify:
                    result = await github_repository_info(session, repo_url)
                    repo_results[repo_url] = result

                    if result["status"] == "rate_limited":
                        print("GitHub rate limit reached. Pausing repository checks.")
                        break

                    await asyncio.sleep(0.25)

            else:
                print("No GitHub quota available. Existing results preserved.")

        else:
            print(
                "No GitHub repositories require fresh verification. "
                "Skipping GitHub quota request."
            )

    # Save results without resetting or recreating the database.
    updated_count = 0
    verified_count = 0
    not_found_count = 0
    rate_limited_count = 0
    pending_count = 0

    for repo_url, record_ids in repository_to_records.items():
        result = repo_results.get(repo_url)

        for record_id in record_ids:
            row, payload = paper_updates[record_id]
            content = payload["content"]

            # Preserve only structurally valid verified cache entries.
            # Invalid legacy entries may be repaired by a fresh API result.
            if _is_valid_cached_verification(content, repo_url):
                continue

            if result:
                status = _apply_github_result(content, result)

                if status == "verified":
                    verified_count += 1
                elif status == "not_found":
                    not_found_count += 1
                elif status == "rate_limited":
                    rate_limited_count += 1
                else:
                    pending_count += 1

            else:
                # Do not overwrite existing information when quota is exhausted.
                if content.get("github_verification_status") in (
                    None, "pending"
                ):
                    content["github_verification_status"] = "pending"
                    content["github_metric_status"] = "pending_verification"
                    pending_count += 1

    for row, payload in paper_updates.values():
        if await store.update_payload(
            row["source_name"],
            row["source_url"],
            payload,
            row["published_at"],
        ):
            updated_count += 1

    print("\n===== INCREMENTAL GITHUB ENRICHMENT REPORT =====")
    print("Research papers checked:", len(rows))
    print("New arXiv entries fetched:", len(entries))
    print("Records updated:", updated_count)
    print("Unique GitHub repositories:", len(repository_to_records))
    print("Verified repositories:", verified_count)
    print("Repositories not found:", not_found_count)
    print("Rate-limited repositories:", rate_limited_count)
    print("Pending / other statuses:", pending_count)
    print("Previously verified metrics were preserved.")
