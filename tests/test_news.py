import asyncio

import pytest

from ai_signal import news


def run(coro):
    return asyncio.run(coro)


def test_relevant_bypasses_llm(monkeypatch):
    monkeypatch.setattr(
        news, "classify_ai_relevance",
        lambda title, text: ("relevant", "Deterministic AI match"),
    )

    async def forbidden(*args, **kwargs):
        raise AssertionError("LLM must not be called for relevant articles")

    monkeypatch.setattr(news, "review_news", forbidden)
    result = run(news.classify_news_item("AI model", "AI article text"))
    assert result["decision"] == "relevant"
    assert result["deterministic_decision"] == "relevant"
    assert result["deterministic_reason"] == "Deterministic AI match"
    assert result["llm_review"] is None


def test_irrelevant_bypasses_llm(monkeypatch):
    monkeypatch.setattr(
        news, "classify_ai_relevance",
        lambda title, text: ("irrelevant", "No AI relevance"),
    )

    async def forbidden(*args, **kwargs):
        raise AssertionError("LLM must not be called for irrelevant articles")

    monkeypatch.setattr(news, "review_news", forbidden)
    result = run(news.classify_news_item("Sports", "Sports article text"))
    assert result["decision"] == "irrelevant"
    assert result["deterministic_reason"] == "No AI relevance"
    assert result["llm_review"] is None


@pytest.mark.parametrize(
    ("llm_decision", "expected"),
    [
        ("relevant", "relevant"),
        ("irrelevant", "irrelevant"),
        ("review", "review"),
    ],
)
def test_review_label_uses_llm_decision(monkeypatch, llm_decision, expected):
    monkeypatch.setattr(
        news, "classify_ai_relevance",
        lambda title, text: ("review", "Deterministic uncertainty"),
    )
    audit = {"status": "success", "llm_attempted": True}

    async def fake_review(title, text):
        return {
            "decision": llm_decision,
            "reason": "Validated",
            "audit": audit,
        }

    monkeypatch.setattr(news, "review_news", fake_review)
    result = run(news.classify_news_item("AI update", "Ambiguous AI article"))
    assert result["decision"] == expected
    assert result["deterministic_decision"] == "review"
    assert result["deterministic_reason"] == "Deterministic uncertainty"
    assert result["llm_review"] == audit


def test_invalid_llm_decision_falls_back_to_review(monkeypatch):
    monkeypatch.setattr(
        news, "classify_ai_relevance",
        lambda title, text: ("review", "Unclear"),
    )

    async def fake_review(title, text):
        return {"decision": "maybe", "audit": {"status": "invalid_response"}}

    monkeypatch.setattr(news, "review_news", fake_review)
    result = run(news.classify_news_item("AI update", "Article"))
    assert result["decision"] == "review"


def test_missing_llm_decision_falls_back_to_review(monkeypatch):
    monkeypatch.setattr(
        news, "classify_ai_relevance",
        lambda title, text: ("review", "Unclear"),
    )

    async def fake_review(title, text):
        return {"audit": {"status": "error"}}

    monkeypatch.setattr(news, "review_news", fake_review)
    result = run(news.classify_news_item("AI update", "Article"))
    assert result["decision"] == "review"
