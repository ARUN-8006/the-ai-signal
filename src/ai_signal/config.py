
import math
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _env_bool(value: str | None, default: bool = False) -> bool:
    """Parse a boolean environment variable safely."""
    if value is None or not value.strip():
        return default

    normalized = value.strip().lower()

    if normalized in {"1", "true", "yes", "on"}:
        return True

    if normalized in {"0", "false", "no", "off"}:
        return False

    raise ValueError(
        f"Invalid boolean environment value: {value!r}"
    )


@dataclass(frozen=True)
class Settings:
    database_path: str = os.getenv(
        "DATABASE_PATH", "data/ai_signal.db"
    )

    max_concurrency: int = int(
        os.getenv("MAX_CONCURRENCY", "12")
    )

    timeout_seconds: int = int(
        os.getenv("REQUEST_TIMEOUT_SECONDS", "25")
    )

    github_cache_ttl_seconds: int = int(
        os.getenv("GITHUB_CACHE_TTL_SECONDS", "86400")
    )

    crawler_user_agent: str = os.getenv(
        "CRAWLER_USER_AGENT", "TheAISignalResearchBot/0.1"
    ).strip()

    crawler_contact: str | None = (
        os.getenv("CRAWLER_CONTACT") or None
    )

    crawler_min_interval: float = float(
        os.getenv("CRAWLER_MIN_INTERVAL_SECONDS", "1.0")
    )

    crawler_robots_enabled: bool = _env_bool(
        os.getenv("CRAWLER_ROBOTS_ENABLED"),
        default=True,
    )

    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY") or None
    groq_api_key: str | None = os.getenv("GROQ_API_KEY") or None
    deepseek_api_key: str | None = os.getenv("DEEPSEEK_API_KEY") or None
    github_token: str | None = os.getenv("GITHUB_TOKEN") or None

    gemini_model: str = os.getenv(
        "GEMINI_MODEL", "gemini-2.5-flash"
    )

    groq_model: str = os.getenv(
        "GROQ_MODEL", "llama-3.3-70b-versatile"
    )

    deepseek_model: str = os.getenv(
        "DEEPSEEK_MODEL", "deepseek-chat"
    )

    llm_max_attempts: int = int(
        os.getenv("LLM_MAX_ATTEMPTS", "3")
    )

    llm_max_chars: int = int(
        os.getenv("LLM_MAX_CHARS", "12000")
    )

    llm_overlap_chars: int = int(
        os.getenv("LLM_OVERLAP_CHARS", "400")
    )

    llm_max_split_depth: int = int(
        os.getenv("LLM_MAX_SPLIT_DEPTH", "6")
    )

    news_llm_review_enabled: bool = _env_bool(
        os.getenv("NEWS_LLM_REVIEW_ENABLED"),
        default=False,
    )

    def __post_init__(self):
        for name in ("max_concurrency", "timeout_seconds"):
            value = getattr(self, name)
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 1
            ):
                raise ValueError(f"{name} must be a positive integer")

        interval = self.crawler_min_interval
        if (
            not isinstance(interval, (int, float))
            or isinstance(interval, bool)
            or not math.isfinite(interval)
            or interval < 0
        ):
            raise ValueError(
                "crawler_min_interval must be finite and non-negative"
            )


settings = Settings()
