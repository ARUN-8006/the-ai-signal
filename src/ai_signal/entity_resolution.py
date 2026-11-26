
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

SEED_CANONICAL = [
    "OpenAI", "Anthropic", "Google DeepMind", "Google", "Microsoft", "Meta",
    "NVIDIA", "Hugging Face", "Cohere", "Mistral AI", "Stability AI",
    "Perplexity AI", "Runway", "Character.AI", "Scale AI", "Databricks",
    "Snowflake", "Amazon", "Apple", "Adobe", "Salesforce", "IBM",
    "xAI", "DeepSeek", "Midjourney", "ElevenLabs", "Replit", "Cursor",
    "Adept", "Inflection AI", "AI21 Labs", "Together AI", "Groq",
    "SambaNova", "Weights & Biases", "LangChain", "LlamaIndex",
    "Pinecone", "Weaviate", "Chroma", "Replicate", "Modal",
    "Vercel", "Notion", "Grammarly", "Glean", "Scale", "Abridge",
    "H2O.ai", "Qdrant",
]

FUZZY_THRESHOLD = 0.94
AMBIGUITY_MARGIN = 0.03


def normalize_name(name: str) -> str:
    if not isinstance(name, str):
        raise TypeError("Entity name must be a string")

    value = unicodedata.normalize("NFKD", name)
    value = value.encode("ascii", "ignore").decode().lower()

    value = re.sub(
        r"\b(incorporated|inc|llc|ltd|limited|corp|corporation|technologies|technology)\b",
        " ",
        value,
    )

    return re.sub(r"[^a-z0-9]", "", value)


@dataclass(frozen=True)
class Resolution:
    raw_name: str
    canonical_name: str
    method: str
    confidence: float
    candidates: tuple[str, ...] = field(default_factory=tuple)


class EntityResolver:
    def __init__(self, canonical_names: list[str] | None = None):
        names = SEED_CANONICAL if canonical_names is None else canonical_names

        if not isinstance(names, list) or not names:
            raise ValueError("canonical_names must be a non-empty list")

        lookup = {}

        for name in names:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Canonical names must be non-empty strings")

            key = normalize_name(name)

            if not key:
                raise ValueError(f"Invalid canonical name: {name!r}")

            if key in lookup:
                raise ValueError(
                    "Duplicate normalized canonical names: "
                    f"{lookup[key]!r} and {name!r}"
                )

            lookup[key] = name.strip()

        self.names = list(lookup.values())
        self.lookup = lookup

    def resolve(self, raw: str) -> Resolution:
        if not isinstance(raw, str):
            raise TypeError("Entity name must be a string")

        cleaned = raw.strip()

        if not cleaned:
            raise ValueError("Entity name cannot be empty")

        key = normalize_name(cleaned)

        if not key:
            raise ValueError("Entity name has no usable characters")

        exact = self.lookup.get(key)

        if exact is not None:
            return Resolution(
                raw_name=cleaned,
                canonical_name=exact,
                method="exact_normalized",
                confidence=1.0,
            )

        ranked = sorted(
            (
                (SequenceMatcher(None, key, canonical_key).ratio(), name)
                for canonical_key, name in self.lookup.items()
            ),
            key=lambda item: (-item[0], item[1].casefold()),
        )

        if not ranked or ranked[0][0] < FUZZY_THRESHOLD:
            return Resolution(
                raw_name=cleaned,
                canonical_name=cleaned,
                method="unmatched",
                confidence=0.0,
            )

        best_score, best_name = ranked[0]

        close_candidates = tuple(
            name
            for score, name in ranked
            if best_score - score <= AMBIGUITY_MARGIN
        )

        if len(close_candidates) > 1:
            return Resolution(
                raw_name=cleaned,
                canonical_name=cleaned,
                method="ambiguous_review",
                confidence=best_score,
                candidates=close_candidates,
            )

        return Resolution(
            raw_name=cleaned,
            canonical_name=best_name,
            method="fuzzy_review_required",
            confidence=best_score,
            candidates=(best_name,),
        )
