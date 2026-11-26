from ai_signal.relevance import classify_ai_relevance


def test_ai_agents_article_is_relevant():
    status, reason = classify_ai_relevance(
        "AI agents are transforming work",
        "Artificial intelligence agents can complete tasks and use connected applications.",
    )
    assert status == "relevant"
    assert reason


def test_incidental_ai_mention_is_not_relevant():
    status, reason = classify_ai_relevance(
        "Chess.com launches classic games",
        "Chess.com is expanding into mahjong and sudoku. AI changed the game at Chess.com.",
    )
    assert status == "irrelevant"
    assert reason


def test_autonomous_weapons_needs_review():
    status, reason = classify_ai_relevance(
        "The UN fails to agree on rules regulating killer robots",
        "Countries discuss rules for autonomous weapons.",
    )
    assert status == "review"
    assert reason


def test_ai_generated_content_is_relevant():
    status, reason = classify_ai_relevance(
        "AI version of your face",
        "The startup produces AI-generated content using digital avatars.",
    )
    assert status == "relevant"
    assert reason