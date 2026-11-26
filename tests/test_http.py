
import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
from aiohttp import web

import ai_signal.http as http_module
from ai_signal.http import (
    AsyncFetcher,
    RobotsDeniedError,
    RobotsUnavailableError,
    UnsafeDestinationError,
    PublicOnlyResolver,
    _safe_socket_factory,
    _validate_public_address,
    retry_after_seconds,
)


@pytest.fixture
def allow_localhost(monkeypatch):
    """Allow loopback only inside local HTTP integration tests."""
    original = http_module._is_public_address

    def test_policy(address):
        if str(address) in {"127.0.0.1", "::1"}:
            return True
        return original(address)

    monkeypatch.setattr(http_module, "_is_public_address", test_policy)


async def start_server(handler):
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handler)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()

    port = site._server.sockets[0].getsockname()[1]
    return runner, f"http://127.0.0.1:{port}"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1",
        "169.254.169.254", "0.0.0.0", "224.0.0.1", "240.0.0.1",
        "::1", "fc00::1", "fe80::1", "::", "ff02::1",
        "::ffff:127.0.0.1", "::ffff:8.8.8.8", "fe80::1%3",
    ],
)
def test_non_public_ip_addresses_are_rejected(address):
    with pytest.raises(UnsafeDestinationError):
        _validate_public_address(address)


def test_public_ip_addresses_are_accepted():
    assert str(_validate_public_address("8.8.8.8")) == "8.8.8.8"
    assert str(
        _validate_public_address("2001:4860:4860::8888")
    ) == "2001:4860:4860::8888"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "http://user:password@example.com/",
        "http://example.com:99999/",
        "http://example.com:/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://[fe80::1%253]/",
    ],
)
def test_origin_rejects_unsafe_or_malformed_urls(url):
    with pytest.raises((ValueError, UnsafeDestinationError)):
        AsyncFetcher._origin(url)


def test_origin_accepts_public_hostname_and_port():
    assert AsyncFetcher._origin(
        "https://Example.COM:8443/path?q=1"
    ) == "https://example.com:8443"


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/",
        "http://example.com./",
        "http://" + chr(0x00E9) + "xample.com/",
        "http://xn--bcher-kva.example/",
        "http://fa" + chr(0x00DF) + ".de/",
        "http://" + chr(0x0645) + chr(0x062B) + chr(0x0627) + chr(0x0644) + ".example/",
        "http://" + chr(0x4F8B) + chr(0x3048) + ".example/",
    ],
)
def test_origin_accepts_valid_idna_hostnames(url):
    assert AsyncFetcher._origin(url).startswith("http://")


def test_origin_accepts_maximum_length_hostname():
    hostname = ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 61])
    assert len(hostname) == 253
    assert AsyncFetcher._origin("http://" + hostname + "/").startswith(
        "http://"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://exa mple.com/",
        "http://-invalid.example/",
        "http://invalid_.example/",
        "http://example..com/",
        "http://.example.com/",
        "http://xn--invalid-idna.example/",
        "http://xn--abc.example/",
        "http:///path",
        "http://" + "a" * 64 + ".example/",
        "http://" + ("a" * 63 + ".") * 4 + "a" + "/",
        "http://example.com../",
        "http://exa!mple.com/",
        "http://2130706433/",
        "http://0x7f000001/",
        "http://127.1/",
        "http://0177.0.0.1/",
    ],
)
def test_origin_rejects_invalid_hostname_syntax(url):
    with pytest.raises((ValueError, UnsafeDestinationError)):
        AsyncFetcher._origin(url)


def test_origin_keeps_public_ip_literals_separate():
    assert AsyncFetcher._origin("http://8.8.8.8/") == "http://8.8.8.8"
    assert AsyncFetcher._origin(
        "http://[2001:4860:4860::8888]/"
    ) == "http://[2001:4860:4860::8888]"


@pytest.mark.asyncio
async def test_public_resolver_rejects_mixed_public_and_private_answers():
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return [{"host": "8.8.8.8"}, {"host": "10.0.0.1"}]

        async def close(self):
            pass

    resolver = PublicOnlyResolver(FakeResolver())
    with pytest.raises(UnsafeDestinationError):
        await resolver.resolve("example.test", 443)


@pytest.mark.parametrize(
    "results",
    [
        None,
        [],
        {},
        "not-a-list",
        [{}],
        [None],
        [{"host": None}],
        [{"host": "8.8.8.8"}, None],
    ],
)
@pytest.mark.asyncio
async def test_public_resolver_rejects_malformed_results(results):
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return results

        async def close(self):
            pass

    resolver = PublicOnlyResolver(FakeResolver())

    with pytest.raises(UnsafeDestinationError):
        await resolver.resolve("example.test", 443)


@pytest.mark.asyncio
async def test_public_resolver_accepts_tuple_of_public_answers():
    class FakeResolver:
        async def resolve(self, host, port=0, family=0):
            return ({"host": "8.8.8.8"},)

        async def close(self):
            pass

    resolver = PublicOnlyResolver(FakeResolver())
    result = await resolver.resolve("example.test", 443)

    assert result == ({"host": "8.8.8.8"},)


@pytest.mark.asyncio
async def test_public_resolver_accepts_public_answers_and_closes_delegate():
    class FakeResolver:
        closed = False

        async def resolve(self, host, port=0, family=0):
            return [{"host": "8.8.8.8"}]

        async def close(self):
            self.closed = True

    delegate = FakeResolver()
    resolver = PublicOnlyResolver(delegate)
    result = await resolver.resolve("example.test", 443)

    assert result == [{"host": "8.8.8.8"}]
    await resolver.close()
    assert delegate.closed is True


def test_socket_factory_rejects_loopback_before_socket_creation():
    addr_info = (2, 1, 6, "", ("127.0.0.1", 80))
    with pytest.raises(UnsafeDestinationError):
        _safe_socket_factory(addr_info)


@pytest.mark.asyncio
async def test_redirect_to_metadata_ip_is_rejected(allow_localhost):
    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(status=404)
        if request.path == "/start":
            raise web.HTTPFound(
                location="http://169.254.169.254/latest/meta-data/"
            )
        return web.Response(text="unexpected")

    runner, base = await start_server(handler)
    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0
            with pytest.raises(UnsafeDestinationError):
                await fetcher.get_text(f"{base}/start")
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_robots_redirect_to_metadata_ip_is_rejected(allow_localhost):
    async def handler(request):
        if request.path == "/robots.txt":
            raise web.HTTPFound(
                location="http://169.254.169.254/latest/meta-data/"
            )
        return web.Response(text="must not be fetched")

    runner, base = await start_server(handler)
    try:
        async with AsyncFetcher() as fetcher:
            with pytest.raises(UnsafeDestinationError):
                await fetcher.get_text(f"{base}/public")
    finally:
        await runner.cleanup()


def test_retry_after_seconds():
    assert retry_after_seconds("5") == 5.0
    assert retry_after_seconds("-1") is None
    assert retry_after_seconds("invalid") is None
    assert retry_after_seconds(None) is None


def test_retry_after_http_date():
    target = datetime.now(timezone.utc) + timedelta(seconds=30)
    value = format_datetime(target, usegmt=True)

    delay = retry_after_seconds(value)

    assert delay is not None
    assert 0 <= delay <= 30


@pytest.mark.asyncio
async def test_robots_disallow_blocks_target(allow_localhost):
    target_requests = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(
                text="User-agent: *\nDisallow: /private\n"
            )

        target_requests.append(request.path)
        return web.Response(text="should not be fetched")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0

            with pytest.raises(RobotsDeniedError):
                await fetcher.get_text(f"{base}/private/data")

        assert target_requests == []
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_robots_404_allows_fetch(allow_localhost):
    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(status=404)
        return web.Response(text="public data")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0
            result = await fetcher.get_text(f"{base}/public")

        assert result == "public data"
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_robots_server_error_fails_closed(allow_localhost):
    target_requests = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(status=503)

        target_requests.append(request.path)
        return web.Response(text="must not be fetched")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            with pytest.raises(RobotsUnavailableError):
                await fetcher.get_text(f"{base}/public")

        assert target_requests == []
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_redirect_destination_is_checked_against_robots(allow_localhost):
    target_requests = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(
                text="User-agent: *\nDisallow: /blocked\n"
            )

        if request.path == "/start":
            raise web.HTTPFound(location="/blocked")

        target_requests.append(request.path)
        return web.Response(text="unexpected")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0

            with pytest.raises(RobotsDeniedError):
                await fetcher.get_text(f"{base}/start")

        assert target_requests == []
    finally:
        await runner.cleanup()



@pytest.mark.parametrize(
    ("path", "denied", "expected_raw_path"),
    [
        ("/blocked", True, None),
        ("/%2e%2e/blocked", True, None),
        ("/%2E%2E/blocked", True, None),
        ("/a/../blocked", True, None),
        ("/public", False, "/public"),
        ("/%2e%2e%2fblocked", False, "/..%2Fblocked"),
        ("/%252e%252e/blocked", False, "/%252e%252e/blocked"),
    ],
)
@pytest.mark.asyncio
async def test_robots_uses_canonical_request_path(
    allow_localhost, path, denied, expected_raw_path
):
    target_raw_paths = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(
                text="User-agent: *\nDisallow: /blocked\n"
            )

        target_raw_paths.append(request.raw_path)
        return web.Response(text="target reached")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0

            if denied:
                with pytest.raises(RobotsDeniedError):
                    await fetcher.get_text(f"{base}{path}")
            else:
                result = await fetcher.get_text(f"{base}{path}")
                assert result == "target reached"

        if denied:
            assert target_raw_paths == []
        else:
            assert target_raw_paths == [expected_raw_path]
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_redirect_to_canonical_blocked_path_is_denied(allow_localhost):
    target_raw_paths = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(
                text="User-agent: *\nDisallow: /blocked\n"
            )

        target_raw_paths.append(request.raw_path)

        if request.path == "/start":
            raise web.HTTPFound(location="/%2e%2e/blocked")

        return web.Response(text="must not be fetched")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0

            with pytest.raises(RobotsDeniedError):
                await fetcher.get_text(f"{base}/start")

        assert target_raw_paths == ["/start"]
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_ordinary_redirect_to_public_path_still_works(allow_localhost):
    target_raw_paths = []

    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(
                text="User-agent: *\nDisallow: /blocked\n"
            )

        target_raw_paths.append(request.raw_path)

        if request.path == "/start":
            raise web.HTTPFound(location="/public")

        return web.Response(text="public redirect success")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0
            result = await fetcher.get_text(f"{base}/start")

        assert result == "public redirect success"
        assert target_raw_paths == ["/start", "/public"]
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_per_host_pacing(allow_localhost):
    async def handler(request):
        if request.path == "/robots.txt":
            return web.Response(status=404)
        return web.Response(text="ok")

    runner, base = await start_server(handler)

    try:
        async with AsyncFetcher() as fetcher:
            fetcher.minimum_interval = 0.05

            await fetcher.get_text(f"{base}/one")
            started = asyncio.get_running_loop().time()
            await fetcher.get_text(f"{base}/two")
            elapsed = asyncio.get_running_loop().time() - started

        assert elapsed >= 0.04
    finally:
        await runner.cleanup()


@pytest.mark.parametrize("value", [0, -1, True])
def test_fetcher_rejects_invalid_concurrency(value):
    with pytest.raises(ValueError, match="concurrency"):
        AsyncFetcher(concurrency=value)


@pytest.mark.parametrize("value", [0, -1, True])
def test_fetcher_rejects_invalid_timeout(value):
    with pytest.raises(ValueError, match="timeout_seconds"):
        AsyncFetcher(timeout_seconds=value)


@pytest.mark.asyncio
async def test_fetcher_disables_happy_eyeballs(monkeypatch):
    captured = {}

    def fake_connector(**kwargs):
        captured["connector_kwargs"] = kwargs
        return object()

    class FakeSession:
        def __init__(self, **kwargs):
            captured["session_kwargs"] = kwargs

        async def close(self):
            pass

    monkeypatch.setattr(
        http_module.aiohttp, "TCPConnector", fake_connector
    )
    monkeypatch.setattr(
        http_module.aiohttp, "ClientSession", FakeSession
    )

    fetcher = AsyncFetcher()
    await fetcher.__aenter__()

    try:
        assert captured["connector_kwargs"]["happy_eyeballs_delay"] is None
    finally:
        await fetcher.__aexit__(None, None, None)


def test_fetcher_accepts_explicit_positive_overrides():
    fetcher = AsyncFetcher(concurrency=2, timeout_seconds=7)

    assert fetcher.semaphore._value == 2
    assert fetcher.timeout.total == 7
