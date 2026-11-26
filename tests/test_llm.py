
from types import SimpleNamespace

import pytest
from aiohttp import web

from ai_signal import llm
from ai_signal.chunking import semantic_chunks
from ai_signal.llm import (
    LLMOrchestrator,
    Provider,
    ProviderHTTPError,
    ProviderNetworkError,
)


def run(coro):
    import asyncio
    return asyncio.run(coro)


def test_provider_order():
    calls = []

    async def gemini(text):
        calls.append("gemini")
        return "invalid json"

    async def groq(text):
        calls.append("groq")
        return '{"source": "groq"}'

    async def deepseek(text):
        calls.append("deepseek")
        return '{"source": "deepseek"}'

    orchestrator = LLMOrchestrator([
        Provider("gemini", gemini),
        Provider("groq", groq),
        Provider("deepseek", deepseek),
    ])

    result = run(orchestrator.extract("Test input"))

    assert calls == ["gemini", "groq"]
    assert result[0]["provider"] == "groq"
    assert result[0]["data"]["source"] == "groq"


def test_invalid_json_fallback():
    async def bad(text):
        return "this is not json"

    async def good(text):
        return '{"valid": true}'

    orchestrator = LLMOrchestrator([
        Provider("bad", bad),
        Provider("good", good),
    ])

    result = run(orchestrator.extract("Example"))

    assert result[0]["provider"] == "good"
    assert result[0]["data"]["valid"] is True


def test_non_object_json_fallback():
    async def bad(text):
        return '["not", "an", "object"]'

    async def good(text):
        return '{"valid": true}'

    orchestrator = LLMOrchestrator([
        Provider("bad", bad),
        Provider("good", good),
    ])

    result = run(orchestrator.extract("Test"))

    assert result[0]["provider"] == "good"
    assert result[0]["data"]["valid"] is True


def test_markdown_json_fence():
    async def provider(text):
        return '```json\n{"valid": true}\n```'

    orchestrator = LLMOrchestrator([
        Provider("gemini", provider)
    ])

    result = run(orchestrator.extract("Test"))

    assert result[0]["data"]["valid"] is True


def test_429_retry(monkeypatch):
    calls = {"count": 0}
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)

    async def provider(text):
        calls["count"] += 1

        if calls["count"] == 1:
            raise ProviderHTTPError(
                429,
                "Rate limited",
                retry_after=0,
            )

        return '{"success": true}'

    orchestrator = LLMOrchestrator(
        [Provider("gemini", provider)],
        max_attempts=3,
    )

    result = run(orchestrator.extract("Test"))

    assert calls["count"] == 2
    assert sleeps == [0.0]
    assert result[0]["data"]["success"] is True


def test_network_error_retry(monkeypatch):
    calls = {"count": 0}
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(llm.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(llm.random, "uniform", lambda a, b: 0)

    async def provider(text):
        calls["count"] += 1

        if calls["count"] == 1:
            raise ProviderNetworkError("Temporary timeout")

        return '{"success": true}'

    orchestrator = LLMOrchestrator(
        [Provider("gemini", provider)],
        max_attempts=3,
    )

    result = run(orchestrator.extract("Test"))

    assert calls["count"] == 2
    assert sleeps == [1]
    assert result[0]["data"]["success"] is True


def test_permanent_failure_does_not_retry():
    calls = {"count": 0}

    async def provider(text):
        calls["count"] += 1
        raise RuntimeError("Permanent provider failure")

    orchestrator = LLMOrchestrator(
        [Provider("gemini", provider)],
        max_attempts=3,
    )

    result = run(orchestrator.extract("Test"))

    assert calls["count"] == 1
    assert result[0]["quarantined"] is True


def test_413_adaptive_split():
    calls = []

    async def provider(text):
        calls.append(len(text))

        if len(text) > 600:
            raise ProviderHTTPError(
                413,
                "Payload too large",
            )

        return '{"processed": true}'

    text = "word " * 240

    orchestrator = LLMOrchestrator(
        [Provider("gemini", provider)],
        max_attempts=2,
        max_chars=1200,
        overlap_chars=100,
    )

    result = run(orchestrator.extract(text))

    assert len(calls) >= 3
    assert calls[0] > 600
    assert all(size <= 600 for size in calls[1:])
    assert result
    assert all(
        item.get("data", {}).get("processed") is True
        for item in result
    )
    assert not any(
        item.get("quarantined")
        for item in result
    )


def test_413_subchunk_failure_falls_back():
    calls = []

    async def gemini(text):
        calls.append(("gemini", len(text)))

        if len(text) > 600:
            raise ProviderHTTPError(413, "Too large")

        raise RuntimeError("Permanent failure")

    async def groq(text):
        calls.append(("groq", len(text)))
        return '{"provider": "groq"}'

    orchestrator = LLMOrchestrator(
        [
            Provider("gemini", gemini),
            Provider("groq", groq),
        ],
        max_attempts=2,
        max_chars=1200,
        overlap_chars=100,
    )

    result = run(
        orchestrator.extract("word " * 240)
    )

    assert result
    assert all(item["provider"] == "groq" for item in result)
    assert any(name == "groq" for name, _ in calls)


def test_all_providers_fail_and_quarantine():
    calls = []

    async def failing(text):
        calls.append(text)
        raise RuntimeError("Provider unavailable")

    orchestrator = LLMOrchestrator([
        Provider("gemini", failing),
        Provider("groq", failing),
        Provider("deepseek", failing),
    ])

    result = run(
        orchestrator.extract("Important test content")
    )

    assert len(result) == 1
    assert result[0]["quarantined"] is True
    assert result[0]["error"] == "All configured providers failed"
    assert result[0]["content_hash"]
    assert result[0]["content_chars"] > 0
    assert len(result[0]["reason"]) == 3
    assert len(calls) == 3


def test_no_configured_providers():
    orchestrator = LLMOrchestrator([])

    result = run(
        orchestrator.extract("Test without credentials")
    )

    assert result[0]["quarantined"] is True
    assert result[0]["reason"] == ["No providers configured"]


def test_configured_provider_chain_without_credentials(monkeypatch):
    monkeypatch.setattr(
        llm,
        "settings",
        SimpleNamespace(
            gemini_api_key=None,
            groq_api_key=None,
            deepseek_api_key=None,
            gemini_model="test-gemini",
            groq_model="test-groq",
            deepseek_model="test-deepseek",
            timeout_seconds=10,
        ),
    )

    assert llm.configured_provider_chain() == []


def test_configured_provider_order(monkeypatch):
    monkeypatch.setattr(
        llm,
        "settings",
        SimpleNamespace(
            gemini_api_key="dummy-gemini",
            groq_api_key="dummy-groq",
            deepseek_api_key="dummy-deepseek",
            gemini_model="model-g",
            groq_model="model-r",
            deepseek_model="model-d",
            timeout_seconds=10,
        ),
    )

    providers = llm.configured_provider_chain()

    assert [p.name for p in providers] == [
        "gemini",
        "groq",
        "deepseek",
    ]


def test_chunk_bounds():
    text = "\n\n".join(
        ["paragraph " + ("x" * 1500) for _ in range(15)]
    )

    chunks = semantic_chunks(
        text,
        max_chars=1000,
        overlap_chars=100,
    )

    assert chunks
    assert all(len(chunk) <= 1000 for chunk in chunks)


@pytest.mark.parametrize(
    "max_chars,overlap",
    [
        (999, 0),
        (1000, -1),
        (1000, 1000),
        (1200, 1300),
    ],
)
def test_invalid_chunk_configuration(max_chars, overlap):
    with pytest.raises(ValueError):
        semantic_chunks(
            "Test input",
            max_chars=max_chars,
            overlap_chars=overlap,
        )


def test_empty_input():
    orchestrator = LLMOrchestrator([])

    assert run(orchestrator.extract("")) == []
    assert run(orchestrator.extract("   ")) == []


def test_non_string_input():
    orchestrator = LLMOrchestrator([])

    with pytest.raises(TypeError):
        run(orchestrator.extract(None))


async def _start_llm_test_server(handler):
    from aiohttp import web

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", handler)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()

    port = site._server.sockets[0].getsockname()[1]
    return runner, f"http://127.0.0.1:{port}"


def test_post_json_does_not_follow_cross_origin_redirect():
    from aiohttp import web

    async def scenario():
        provider_requests = []
        destination_requests = []

        async def destination_handler(request):
            destination_requests.append(dict(request.headers))
            return web.json_response({"unexpected": True})

        destination_runner, destination_base = (
            await _start_llm_test_server(destination_handler)
        )

        async def provider_handler(request):
            provider_requests.append(dict(request.headers))
            raise web.HTTPFound(
                location=f"{destination_base}/capture"
            )

        provider_runner, provider_base = (
            await _start_llm_test_server(provider_handler)
        )

        try:
            with pytest.raises(ProviderHTTPError):
                await llm._post_json(
                    f"{provider_base}/provider",
                    {"x-goog-api-key": "dummy-gemini-key"},
                    {"test": True},
                    10,
                )

            assert len(provider_requests) == 1
            assert provider_requests[0].get(
                "x-goog-api-key"
            ) == "dummy-gemini-key"

            assert destination_requests == []

        finally:
            await provider_runner.cleanup()
            await destination_runner.cleanup()

    run(scenario())


def test_post_json_success_without_redirect():
    from aiohttp import web

    async def scenario():
        received = []

        async def handler(request):
            received.append({
                "headers": dict(request.headers),
                "payload": await request.json(),
            })
            return web.json_response({"success": True})

        runner, base = await _start_llm_test_server(handler)

        try:
            result = await llm._post_json(
                f"{base}/provider",
                {"x-goog-api-key": "dummy-gemini-key"},
                {"test": True},
                10,
            )

            assert result == {"success": True}
            assert len(received) == 1
            assert received[0]["headers"].get(
                "x-goog-api-key"
            ) == "dummy-gemini-key"
            assert received[0]["payload"] == {"test": True}

        finally:
            await runner.cleanup()

    run(scenario())
