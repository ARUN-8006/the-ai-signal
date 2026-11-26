import asyncio

import pytest

from ai_signal import news_review
from ai_signal.llm import ProviderNetworkError


class FakeProvider:
    def __init__(self, name="gemini"):
        self.name = name


def run(coro):
    return asyncio.run(coro)


def configure(monkeypatch, responses=None, providers=None):
    # Each outer list item is the complete list[dict] returned by one extract().
    response_state = (
        responses if isinstance(responses, Exception)
        else list(responses or [])
    )

    class ConfiguredFakeOrchestrator:
        def __init__(self, *args, **kwargs):
            self.responses = response_state

        async def extract(self, prompt):
            if isinstance(self.responses, Exception):
                raise self.responses
            if not self.responses:
                return []
            return self.responses.pop(0)

    monkeypatch.setattr(
        news_review, "LLMOrchestrator", ConfiguredFakeOrchestrator
    )
    monkeypatch.setattr(
        news_review,
        "configured_provider_chain",
        lambda: providers if providers is not None else [FakeProvider()],
    )


def valid_result(decision="relevant", reason="AI evidence"):
    return {
        "data": {"decision": decision, "reason": reason},
        "provider": "gemini",
    }


def review():
    return run(news_review.review_news(
        "AI news",
        "An article discussing artificial intelligence.",
        enabled=True,
    ))


def test_disabled_review_does_not_call_llm(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("LLM must not be initialized")

    monkeypatch.setattr(news_review, "LLMOrchestrator", forbidden)
    result = run(news_review.review_news("AI news", "Article text", enabled=False))
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "disabled"
    assert result["audit"]["llm_attempted"] is False


def test_no_configured_provider_keeps_review(monkeypatch):
    configure(monkeypatch, providers=[])
    result = review()
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "no_credentials"
    assert result["audit"]["llm_attempted"] is False


@pytest.mark.parametrize(
    ("decision", "reason"),
    [
        ("relevant", "AI evidence"),
        ("irrelevant", "Not AI related"),
        ("review", "Insufficient evidence"),
    ],
)
def test_valid_decisions(monkeypatch, decision, reason):
    configure(monkeypatch, [[valid_result(decision, reason)]])
    result = review()
    assert result["decision"] == decision
    assert result["audit"]["status"] == "success"
    assert result["audit"]["llm_attempted"] is True
    assert result["audit"]["llm_decision"] == decision


@pytest.mark.parametrize(
    "batch",
    [
        [{"data": {"decision": "relevant"}, "provider": "gemini"}],
        [valid_result("maybe", "Uncertain")],
        [valid_result("relevant", "   ")],
        [{
            "data": {
                "decision": "relevant",
                "reason": "AI evidence",
                "extra": "unexpected",
            },
            "provider": "gemini",
        }],
        [None],
    ],
)
def test_malformed_or_unsupported_response_keeps_review(monkeypatch, batch):
    configure(monkeypatch, [batch])
    result = review()
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "invalid_response"


def test_quarantined_response_keeps_review(monkeypatch):
    configure(monkeypatch, [[{
        "quarantined": True,
        "provider": "gemini",
        "data": None,
    }]])
    result = review()
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "quarantined"


def test_conflicting_chunk_decisions_keep_review(monkeypatch):
    configure(
        monkeypatch,
        [[valid_result("relevant")], [valid_result("irrelevant")]],
    )
    monkeypatch.setattr(
        news_review,
        "semantic_chunks",
        lambda *args, **kwargs: ["First article section", "Second article section"],
    )
    result = review()
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "conflict"
    assert result["audit"]["llm_attempted"] is True


def test_provider_network_error_keeps_review_without_leaking(monkeypatch):
    secret = "PRIVATE_API_KEY_12345"
    configure(monkeypatch, ProviderNetworkError(secret))
    result = review()
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "error"
    assert result["audit"]["llm_attempted"] is True
    assert secret not in str(result["audit"])


def test_empty_input_keeps_review_without_llm(monkeypatch):
    configure(monkeypatch, [[valid_result()]])
    result = run(news_review.review_news(" ", "Article text", enabled=True))
    assert result["decision"] == "review"
    assert result["audit"]["status"] == "invalid_response"
    assert result["audit"]["llm_attempted"] is False


def test_audit_never_exposes_secrets_or_article_text(monkeypatch):
    secret = "PRIVATE_API_KEY_12345"
    article = f"Article contains {secret}"
    configure(monkeypatch, ProviderNetworkError(secret))
    result = run(news_review.review_news("AI news", article, enabled=True))
    audit = str(result["audit"])
    assert secret not in audit
    assert article not in audit
    assert "PRIVATE_API_KEY" not in audit


def test_llm_attempted_semantics(monkeypatch):
    configure(monkeypatch, providers=[])
    assert review()["audit"]["llm_attempted"] is False
    configure(monkeypatch, [[valid_result()]])
    assert review()["audit"]["llm_attempted"] is True


def test_cancellation_propagates(monkeypatch):
    class CancelledOrchestrator:
        def __init__(self, *args, **kwargs):
            pass

        async def extract(self, prompt):
            raise asyncio.CancelledError

    monkeypatch.setattr(news_review, "LLMOrchestrator", CancelledOrchestrator)
    monkeypatch.setattr(
        news_review, "configured_provider_chain", lambda: [FakeProvider()]
    )
    with pytest.raises(asyncio.CancelledError):
        review()
