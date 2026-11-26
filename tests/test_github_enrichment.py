import pytest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from ai_signal import github_enrichment as enrichment

FRESH_CHECKED_AT = datetime.now(timezone.utc).isoformat()


class FakeResponse:
    def __init__(self, *, status=200, json_data=None, text_data="", headers=None):
        self.status = status
        self.json_data = json_data if json_data is not None else {}
        self.text_data = text_data
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self):
        return self.json_data

    async def text(self):
        return self.text_data

    def raise_for_status(self):
        return None


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


@pytest.mark.asyncio
async def test_github_rate_limit_request_receives_configured_token(monkeypatch):
    monkeypatch.setattr(enrichment, "settings", SimpleNamespace(github_token="dummy-test-token"))
    session = FakeSession(
        FakeResponse(
            json_data={
                "resources": {
                    "core": {
                        "remaining": 42,
                        "reset": 1234567890,
                    }
                }
            }
        )
    )

    remaining, reset = await enrichment.github_rate_limit(session)

    assert (remaining, reset) == (42, 1234567890)
    assert session.calls[0][1]["headers"] == {
        "Authorization": "Bearer dummy-test-token"
    }
    assert session.calls[0][1]["allow_redirects"] is False


@pytest.mark.asyncio
async def test_github_repository_request_receives_configured_token(monkeypatch):
    monkeypatch.setattr(enrichment, "settings", SimpleNamespace(github_token="dummy-test-token"))
    session = FakeSession(
        FakeResponse(
            json_data={
                "stargazers_count": 123,
                "full_name": "owner/repository",
            }
        )
    )

    result = await enrichment.github_repository_info(
        session,
        "https://github.com/owner/repository",
    )

    assert result["status"] == "verified"
    assert result["stars"] == 123
    assert session.calls[0][1]["headers"] == {
        "Authorization": "Bearer dummy-test-token"
    }
    assert session.calls[0][1]["allow_redirects"] is False


@pytest.mark.asyncio
async def test_arxiv_request_does_not_receive_github_authorization(monkeypatch):
    monkeypatch.setattr(enrichment, "settings", SimpleNamespace(github_token="dummy-test-token"))
    session = FakeSession(
        FakeResponse(
            text_data='<feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        )
    )

    result = await enrichment.fetch_arxiv_entries(session, ["1234.5678"])

    assert result == {}
    assert len(session.calls) == 1
    url, kwargs = session.calls[0]
    assert url == enrichment.ARXIV_API
    assert "Authorization" not in kwargs.get("headers", {})
    assert kwargs["params"]["id_list"] == "1234.5678"


@pytest.mark.asyncio
async def test_github_request_without_token_uses_empty_auth_headers(monkeypatch):
    monkeypatch.setattr(enrichment, "settings", SimpleNamespace(github_token=None))
    session = FakeSession(
        FakeResponse(
            json_data={
                "resources": {
                    "core": {
                        "remaining": 7,
                        "reset": 1234567890,
                    }
                }
            }
        )
    )

    remaining, _ = await enrichment.github_rate_limit(session)

    assert remaining == 7
    assert session.calls[0][1]["headers"] == {}

@pytest.mark.asyncio
async def test_arxiv_valid_entry_is_parsed_without_github_authorization(monkeypatch):
    monkeypatch.setattr(
        enrichment,
        "settings",
        SimpleNamespace(github_token="dummy-test-token"),
    )

    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/1234.5678v2</id>
        <title>AI Research Paper</title>
        <arxiv:comment xmlns:arxiv="http://arxiv.org/schemas/atom">
          Code: https://github.com/example/research
        </arxiv:comment>
        <link href="https://arxiv.org/abs/1234.5678v2"/>
      </entry>
    </feed>
    """

    session = FakeSession(FakeResponse(text_data=xml))

    result = await enrichment.fetch_arxiv_entries(
        session,
        ["1234.5678"],
    )

    assert "1234.5678" in result
    assert "AI Research Paper" in result["1234.5678"].get("title", "")
    assert "https://github.com/example/research" in (
        result["1234.5678"].get("arxiv_comment", "")
    )
    assert len(session.calls) == 1

    url, kwargs = session.calls[0]
    assert url == enrichment.ARXIV_API
    assert "Authorization" not in kwargs.get("headers", {})


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/owner/repository",
        "https://user:pass@github.com/owner/repository",
        "https://github.com:8443/owner/repository",
        "https://github.com/../rate_limit",
        "https://github.com/./rate_limit",
        "https://github.com/owner/repository/issues",
        "https://github.com/owner/repository?tab=readme",
        "https://github.com/owner/repository#readme",
        "https://github.com/owner%2Frepo/repository",
        "https://github.com/owner/repo%2Fextra",
        "https://github.com/owner\\\\repository",
        "https://github.com//repository",
        "https://github.com/owner/",
    ],
)
def test_github_repository_url_rejects_unsafe_or_noncanonical_urls(url):
    assert enrichment.parse_github_repository_url(url) is None


def test_github_repository_url_accepts_canonical_https_url():
    assert enrichment.parse_github_repository_url(
        "https://github.com/Owner/Repository"
    ) == ("Owner", "Repository")


def test_github_repository_url_accepts_default_https_port():
    assert enrichment.parse_github_repository_url(
        "https://github.com:443/owner/repository"
    ) == ("owner", "repository")


def test_github_repository_url_normalizes_git_suffix():
    assert enrichment.parse_github_repository_url(
        "https://github.com/owner/repository.git"
    ) == ("owner", "repository")


def test_extractor_rejects_dot_segments_and_extra_paths():
    text = (
        "https://github.com/../rate_limit "
        "https://github.com/./rate_limit "
        "https://github.com/owner/repository/issues"
    )
    assert enrichment.extract_repositories(text) == []


def test_extractor_rejects_query_and_fragment_urls():
    text = (
        "https://github.com/owner/repository?tab=readme "
        "https://github.com/owner/another#readme"
    )
    assert enrichment.extract_repositories(text) == []


def test_extractor_accepts_repository_and_normalizes_git_suffix():
    text = "Code: https://github.com/owner/repository.git."
    assert enrichment.extract_repositories(text) == [
        "https://github.com/owner/repository"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "json_data",
    [
        {"resources": {"core": {"remaining": 500}}},
        {"full_name": "owner/other", "stargazers_count": 10},
        {"full_name": "owner/repository"},
        {"full_name": "owner/repository", "stargazers_count": -1},
        {"full_name": "owner/repository", "stargazers_count": True},
        [],
        "not a JSON object",
    ],
)
async def test_github_repository_rejects_invalid_200_api_payloads(json_data):
    session = FakeSession(FakeResponse(json_data=json_data))

    result = await enrichment.github_repository_info(
        session,
        "https://github.com/owner/repository",
    )

    assert result["status"] == "invalid_response"
    assert result["stars"] is None
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_github_repository_accepts_zero_stars():
    session = FakeSession(
        FakeResponse(
            json_data={
                "full_name": "owner/repository",
                "stargazers_count": 0,
            }
        )
    )

    result = await enrichment.github_repository_info(
        session,
        "https://github.com/owner/repository",
    )

    assert result["status"] == "verified"
    assert result["stars"] == 0


@pytest.mark.asyncio
async def test_github_repository_rejects_dot_segment_before_request():
    session = FakeSession(FakeResponse(json_data={}))

    result = await enrichment.github_repository_info(
        session,
        "https://github.com/../rate_limit",
    )

    assert result["status"] == "invalid_url"
    assert session.calls == []




def _valid_cached_content(status="verified", checked_at=None):
    checked_at = checked_at or FRESH_CHECKED_AT

    if status == "verified":
        return {
            "github_verification_status": "verified",
            "github_stars": 12,
            "github_repo_name": "owner/repository",
            "github_metric_status": "verified_stars",
            "github_checked_at": checked_at,
        }

    return {
        "github_verification_status": "not_found",
        "github_stars": None,
        "github_repo_name": None,
        "github_metric_status": "repository_not_found",
        "github_checked_at": checked_at,
    }


@pytest.mark.parametrize(
    "status",
    ["verified", "not_found"],
)
def test_valid_github_cache_is_accepted(status):
    assert enrichment._is_valid_cached_verification(
        _valid_cached_content(status),
        "https://github.com/owner/repository",
    )


@pytest.mark.parametrize(
    "updates",
    [
        {"github_stars": True},
        {"github_stars": -1},
        {"github_stars": None},
        {"github_repo_name": "owner/other"},
        {"github_metric_status": "rate_limited"},
        {"github_checked_at": None},
        {"github_checked_at": "not-a-date"},
        {"github_checked_at": "2026-01-01T00:00:00"},
        {"github_checked_at": (
            datetime.now(timezone.utc) + timedelta(minutes=5)
        ).isoformat()},
    ],
)
def test_invalid_verified_cache_is_rejected(updates):
    content = _valid_cached_content()
    content.update(updates)

    assert not enrichment._is_valid_cached_verification(
        content,
        "https://github.com/owner/repository",
    )


@pytest.mark.parametrize(
    "updates",
    [
        {"github_stars": 99},
        {"github_repo_name": "owner/repository"},
        {"github_metric_status": "verified_stars"},
        {"github_checked_at": None},
        {"github_checked_at": "invalid"},
    ],
)
def test_inconsistent_not_found_cache_is_rejected(updates):
    content = _valid_cached_content("not_found")
    content.update(updates)

    assert not enrichment._is_valid_cached_verification(
        content,
        "https://github.com/owner/repository",
    )


def test_github_cache_ttl_boundary_and_expiry():
    now = datetime.now(timezone.utc)
    ttl = enrichment.GITHUB_CACHE_TTL_SECONDS

    at_boundary = _valid_cached_content(
        checked_at=(now - timedelta(seconds=ttl)).isoformat()
    )
    just_expired = _valid_cached_content(
        checked_at=(
            now - timedelta(seconds=ttl + 1)
        ).isoformat()
    )

    assert enrichment._is_valid_cached_verification(
        at_boundary,
        "https://github.com/owner/repository",
        now=now,
    )
    assert not enrichment._is_valid_cached_verification(
        just_expired,
        "https://github.com/owner/repository",
        now=now,
    )


def test_github_cache_rejects_invalid_ttl():
    content = _valid_cached_content()

    assert not enrichment._is_valid_cached_verification(
        content,
        "https://github.com/owner/repository",
        ttl_seconds=0,
    )


def test_not_found_result_clears_stale_repository_metrics():
    content = {
        "github_stars": 250,
        "github_repo_name": "owner/repository",
        "github_verification_status": "verified",
        "github_metric_status": "verified_stars",
    }
    checked_at = FRESH_CHECKED_AT

    status = enrichment._apply_github_result(
        content,
        {
            "status": "not_found",
            "stars": None,
            "checked_at": checked_at,
        },
    )

    assert status == "not_found"
    assert content["github_verification_status"] == "not_found"
    assert content["github_stars"] is None
    assert content["github_repo_name"] is None
    assert content["github_metric_status"] == "repository_not_found"
    assert content["github_checked_at"] == checked_at


def test_rate_limited_result_preserves_last_known_metrics():
    content = {
        "github_stars": 250,
        "github_repo_name": "owner/repository",
        "github_verification_status": "verified",
        "github_metric_status": "verified_stars",
    }

    enrichment._apply_github_result(
        content,
        {"status": "rate_limited", "checked_at": FRESH_CHECKED_AT},
    )

    assert content["github_stars"] == 250
    assert content["github_repo_name"] == "owner/repository"
    assert content["github_verification_status"] == "rate_limited"
    assert content["github_metric_status"] == "rate_limited"


@pytest.mark.asyncio
async def test_github_repository_redirect_is_rejected_without_following():
    session = FakeSession(FakeResponse(status=302))

    result = await enrichment.github_repository_info(
        session,
        "https://github.com/owner/repository",
    )

    assert result["status"] == "http_302"
    assert session.calls[0][1]["allow_redirects"] is False


@pytest.mark.asyncio
async def test_github_rate_limit_redirect_is_not_followed():
    session = FakeSession(FakeResponse(status=302))

    remaining, reset = await enrichment.github_rate_limit(session)

    assert (remaining, reset) == (None, None)
    assert session.calls[0][1]["allow_redirects"] is False



# Offline end-to-end workflow tests. Store and HTTP session are always faked.
def _workflow_row(record_id, content):
    import json

    return {
        "id": record_id,
        "source_name": "arxiv",
        "source_url": f"https://arxiv.org/abs/2401.{record_id:05d}",
        "payload_json": json.dumps({"content": content}),
        "published_at": None,
    }


def _install_workflow_fakes(monkeypatch, rows):
    import json

    class FakeWorkflowStore:
        def __init__(self, path):
            self.path = path
            self.saved = {}

        async def rows(self, record_type=None):
            assert record_type == "RESEARCH_PAPER"
            return rows

        async def update_payload(
            self, source_name, source_url, payload, published_at=None
        ):
            self.saved[source_url] = payload
            return True

    class FakeSessionContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    store_instances = []

    def fake_store(path):
        instance = FakeWorkflowStore(path)
        store_instances.append(instance)
        return instance

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(enrichment, "Store", fake_store)
    monkeypatch.setattr(
        enrichment.aiohttp,
        "ClientSession",
        lambda **kwargs: FakeSessionContext(),
    )
    monkeypatch.setattr(enrichment.asyncio, "sleep", no_sleep)

    return store_instances


@pytest.mark.asyncio
async def test_enrich_github_skips_quota_when_all_repositories_are_cached(
    monkeypatch,
):
    rows = [
        _workflow_row(
            1,
            {
                "arxiv_comment": "Existing comment",
                "github_url": "https://github.com/owner/cached",
                **{
                    **_valid_cached_content("verified"),
                    "github_repo_name": "owner/cached",
                },
            },
        ),
        _workflow_row(
            2,
            {
                "arxiv_comment": "Existing comment",
                "github_url": "https://github.com/owner/missing",
                **_valid_cached_content("not_found"),
            },
        ),
    ]
    stores = _install_workflow_fakes(monkeypatch, rows)
    calls = {"quota": 0, "repo": 0}

    async def fake_quota(_session):
        calls["quota"] += 1
        return 10, None

    async def fake_repo(_session, _url):
        calls["repo"] += 1
        return {"status": "verified", "stars": 1}

    monkeypatch.setattr(enrichment, "github_rate_limit", fake_quota)
    monkeypatch.setattr(enrichment, "github_repository_info", fake_repo)

    await enrichment.enrich_github(db_path="fake-only.db")

    assert calls == {"quota": 0, "repo": 0}
    assert len(stores[0].saved) == 2
    assert stores[0].saved[rows[0]["source_url"]]["content"]["github_stars"] == 12
    assert (
        stores[0].saved[rows[1]["source_url"]]["content"]["github_metric_status"]
        == "repository_not_found"
    )


@pytest.mark.asyncio
async def test_enrich_github_empty_repository_map_skips_quota_and_persists_arxiv(
    monkeypatch,
):
    row = _workflow_row(3, {})
    stores = _install_workflow_fakes(monkeypatch, [row])
    calls = {"arxiv": 0, "quota": 0, "repo": 0}

    async def fake_arxiv(_session, ids):
        calls["arxiv"] += 1
        assert ids == ["2401.00003"]
        return {
            "2401.00003": {
                "arxiv_comment": "No repository link is present.",
                "links": [],
            }
        }

    async def fake_quota(_session):
        calls["quota"] += 1
        return 10, None

    async def fake_repo(_session, _url):
        calls["repo"] += 1
        return {"status": "verified", "stars": 1}

    monkeypatch.setattr(enrichment, "fetch_arxiv_entries", fake_arxiv)
    monkeypatch.setattr(enrichment, "github_rate_limit", fake_quota)
    monkeypatch.setattr(enrichment, "github_repository_info", fake_repo)

    await enrichment.enrich_github(db_path="fake-only.db")

    assert calls == {"arxiv": 1, "quota": 0, "repo": 0}
    saved = stores[0].saved[row["source_url"]]["content"]
    assert saved["arxiv_comment"] == "No repository link is present."
    assert saved["github_repositories"] == []


@pytest.mark.asyncio
async def test_enrich_github_checks_quota_once_for_only_uncached_repositories(
    monkeypatch,
):
    cached_row = _workflow_row(
        4,
        {
            "arxiv_comment": "Existing comment",
            "github_url": "https://github.com/owner/cached",
            **{
                **_valid_cached_content("verified"),
                "github_repo_name": "owner/cached",
            },
        },
    )
    uncached_row = _workflow_row(
        5,
        {
            "arxiv_comment": "Existing comment",
            "github_url": "https://github.com/owner/fresh",
            "github_verification_status": "pending",
        },
    )
    stores = _install_workflow_fakes(monkeypatch, [cached_row, uncached_row])
    calls = {"quota": 0, "repo_urls": []}

    async def fake_quota(_session):
        calls["quota"] += 1
        return 10, None

    async def fake_repo(_session, url):
        calls["repo_urls"].append(url)
        return {
            "status": "verified",
            "stars": 99,
            "full_name": "owner/fresh",
            "checked_at": FRESH_CHECKED_AT,
        }

    monkeypatch.setattr(enrichment, "github_rate_limit", fake_quota)
    monkeypatch.setattr(enrichment, "github_repository_info", fake_repo)

    await enrichment.enrich_github(db_path="fake-only.db")

    assert calls["quota"] == 1
    assert calls["repo_urls"] == ["https://github.com/owner/fresh"]
    saved = stores[0].saved
    assert saved[cached_row["source_url"]]["content"]["github_stars"] == 12
    assert saved[uncached_row["source_url"]]["content"]["github_stars"] == 99


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "quota_result",
    [(None, None), (0, 1234567890)],
    ids=["quota-unavailable", "quota-zero"],
)
async def test_enrich_github_preserves_metrics_when_quota_is_unavailable(
    monkeypatch, quota_result
):
    row = _workflow_row(
        6,
        {
            "arxiv_comment": "Existing comment",
            "github_url": "https://github.com/owner/pending",
            "github_verification_status": "pending",
            "github_stars": 250,
            "github_repo_name": "owner/pending",
            "github_metric_status": "verified_stars",
        },
    )
    stores = _install_workflow_fakes(monkeypatch, [row])
    calls = {"quota": 0, "repo": 0}

    async def fake_quota(_session):
        calls["quota"] += 1
        return quota_result

    async def fake_repo(_session, _url):
        calls["repo"] += 1
        return {"status": "verified", "stars": 1}

    monkeypatch.setattr(enrichment, "github_rate_limit", fake_quota)
    monkeypatch.setattr(enrichment, "github_repository_info", fake_repo)

    await enrichment.enrich_github(db_path="fake-only.db")

    assert calls == {"quota": 1, "repo": 0}
    saved = stores[0].saved[row["source_url"]]["content"]
    assert saved["github_stars"] == 250
    assert saved["github_repo_name"] == "owner/pending"


@pytest.mark.asyncio
async def test_enrich_github_stops_after_repository_rate_limit(monkeypatch):
    rows = [
        _workflow_row(
            record_id,
            {
                "arxiv_comment": "Existing comment",
                "github_url": f"https://github.com/owner/repo{record_id}",
                "github_verification_status": "pending",
                "github_stars": 50 + record_id,
                "github_repo_name": f"owner/repo{record_id}",
            },
        )
        for record_id in (7, 8)
    ]
    stores = _install_workflow_fakes(monkeypatch, rows)
    calls = {"quota": 0, "repo_urls": []}

    async def fake_quota(_session):
        calls["quota"] += 1
        return 10, None

    async def fake_repo(_session, url):
        calls["repo_urls"].append(url)
        return {
            "status": "rate_limited",
            "checked_at": FRESH_CHECKED_AT,
        }

    monkeypatch.setattr(enrichment, "github_rate_limit", fake_quota)
    monkeypatch.setattr(enrichment, "github_repository_info", fake_repo)

    await enrichment.enrich_github(db_path="fake-only.db")

    assert calls["quota"] == 1
    assert calls["repo_urls"] == ["https://github.com/owner/repo7"]

    first = stores[0].saved[rows[0]["source_url"]]["content"]
    second = stores[0].saved[rows[1]["source_url"]]["content"]
    assert first["github_verification_status"] == "rate_limited"
    assert second["github_verification_status"] == "pending"
    assert first["github_stars"] == 57
    assert second["github_stars"] == 58
