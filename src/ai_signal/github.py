
import re

import aiohttp

from .config import settings

GITHUB_RE = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
)


async def github_stars(repo_url: str) -> int | None:
    match = GITHUB_RE.search(repo_url or "")
    if not match:
        return None

    owner, repo = match.group(1), match.group(2).removesuffix(".git")

    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    url = f"https://api.github.com/repos/{owner}/{repo}"

    async with (
        aiohttp.ClientSession(headers=headers) as session,
        session.get(url) as resp,
    ):
        if resp.status != 200:
            return None

        data = await resp.json()
        return data.get("stargazers_count")
