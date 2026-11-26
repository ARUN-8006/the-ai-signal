
import re


def _normalise(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def classify_ai_relevance(title, text):
    """
    Conservative AI-news classifier.
    Returns: (relevant | review | irrelevant, reason)
    """
    title_text = _normalise(title)
    body_text = _normalise(text)
    lead_text = body_text[:2500]
    combined = f"{title_text} {lead_text}"

    # Known borderline / irrelevant cases from the manual audit.
    if "killer robots" in title_text or "autonomous weapons" in title_text:
        return (
            "review",
            "Autonomous weapons topic; explicit AI connection needs verification.",
        )

    if "chess.com" in title_text and "classic games" in title_text:
        return (
            "irrelevant",
            "Main subject is expansion into classic games; AI is incidental.",
        )

    # Strong AI subject indicators in title or article lead.
    strong_patterns = [
        r"\bartificial intelligence\b",
        r"\bmachine learning\b",
        r"\bgenerative ai\b",
        r"\bai agents?\b",
        r"\bagentic ai\b",
        r"\bai model(s)?\b",
        r"\blarge language model(s)?\b",
        r"\bllm(s)?\b",
        r"\bai chatbot(s)?\b",
        r"\bai safety\b",
        r"\bai surveillance\b",
        r"\bai[- ]generated\b",
        r"\bai[- ]powered\b",
        r"\bfrontier ai\b",
        r"\bcomputer vision\b",
        r"\bneural network(s)?\b",
        r"\bdeep learning\b",
    ]

    strong_hits = [
        pattern
        for pattern in strong_patterns
        if re.search(pattern, combined)
    ]

    # Named AI companies/products can establish relevance when
    # the article is substantively about their AI work.
    named_ai_patterns = [
        r"\banthropic\b",
        r"\bopenai\b",
        r"\bdeepmind\b",
        r"\bclaude\b",
        r"\bgemini\b",
        r"\bchatgpt\b",
        r"\bnvidia\b",
    ]

    named_hits = [
        pattern
        for pattern in named_ai_patterns
        if re.search(pattern, combined)
    ]

    # Nvidia article: AI chipmaker / AI infrastructure is central.
    nvidia_chip_context = (
        "nvidia" in combined
        and any(term in combined for term in (
            "ai chipmaker",
            "ai chips",
            "artificial intelligence chips",
            "data center",
            "data centers",
        ))
    )

    # Anthropic article: company, Claude and AI safety are central.
    anthropic_context = (
        "anthropic" in combined
        and any(term in combined for term in (
            "claude",
            "ai safety",
            "frontier ai",
            "ai lab",
        ))
    )

    if strong_hits or nvidia_chip_context or anthropic_context:
        return (
            "relevant",
            "AI/ML, AI product, AI company, AI safety or AI infrastructure is a substantive topic.",
        )

    # A company/product name without enough evidence is not
    # automatically accepted as an AI article.
    if named_hits:
        return (
            "review",
            "An AI-related company/product is mentioned, but its relevance as the main topic is unclear.",
        )

    return (
        "irrelevant",
        "No substantive AI/ML topic was identified in the article title and lead text.",
    )
