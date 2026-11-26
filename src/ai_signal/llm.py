
"""Real asynchronous LLM orchestration with provider fallback.

Provider priority:
1. Gemini
2. Groq
3. DeepSeek

Includes bounded retries, HTTP 413 adaptive splitting,
strict JSON validation, and privacy-conscious quarantine results.
"""

import asyncio
import hashlib
import json
import math
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import ClassVar

import aiohttp

from .chunking import semantic_chunks, split_chunk
from .config import settings


@dataclass
class Provider:
    name: str
    call: Callable[[str], Awaitable[str]]


class ProviderHTTPError(Exception):
    """HTTP failure returned by an LLM provider."""

    def __init__(
        self,
        status: int,
        message: str,
        retry_after: float | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class ProviderNetworkError(RuntimeError):
    """Retryable network or timeout failure."""


def _retry_after_seconds(value: str | None) -> float | None:
    """Parse Retry-After as seconds or an HTTP date."""

    if not value:
        return None

    try:
        seconds = float(value)

        if math.isfinite(seconds):
            return max(0.0, seconds)

        return None

    except (TypeError, ValueError):
        pass

    try:
        date = parsedate_to_datetime(value)

        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)

        seconds = (
            date - datetime.now(timezone.utc)
        ).total_seconds()

        return max(0.0, seconds)

    except (TypeError, ValueError, OverflowError):
        return None


def _extract_json_object(raw: str) -> dict:
    """Parse and strictly validate a provider's JSON object."""

    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Empty provider response")

    content = raw.strip()

    # Accept a complete Markdown JSON fence, but no surrounding prose.
    fenced = re.fullmatch(
        r"```(?:json)?\s*(.*?)\s*```",
        content,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if fenced:
        content = fenced.group(1).strip()

    parsed = json.loads(content)

    if not isinstance(parsed, dict):
        raise TypeError(
            "Provider response must be a JSON object"
        )

    return parsed


def _response_text(data: dict, provider_name: str) -> str:
    """Extract generated text from provider-specific response JSON."""

    if not isinstance(data, dict):
        raise TypeError("Provider response must be an object")

    if provider_name == "gemini":
        candidates = data.get("candidates") or []

        if not candidates:
            raise ValueError("Gemini returned no candidates")

        candidate = candidates[0]

        if not isinstance(candidate, dict):
            raise TypeError("Invalid Gemini candidate")

        content = candidate.get("content") or {}

        if not isinstance(content, dict):
            raise TypeError("Invalid Gemini content")

        parts = content.get("parts") or []

        if not isinstance(parts, list):
            raise TypeError("Invalid Gemini parts")

        text = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
            and isinstance(part.get("text"), str)
        )

        if not text.strip():
            raise ValueError("Gemini returned empty content")

        return text

    choices = data.get("choices") or []

    if not choices:
        raise ValueError(
            f"{provider_name} returned no choices"
        )

    if not isinstance(choices, list):
        raise TypeError("Invalid provider choices")

    choice = choices[0]

    if not isinstance(choice, dict):
        raise TypeError("Invalid provider choice")

    message = choice.get("message") or {}

    if not isinstance(message, dict):
        raise TypeError("Invalid provider message")

    content = message.get("content")

    if isinstance(content, str) and content.strip():
        return content

    raise ValueError(
        f"{provider_name} returned empty content"
    )


async def _post_json(
    url: str,
    headers: dict,
    payload: dict,
    timeout_seconds: int,
) -> dict:
    """Perform an HTTP POST and validate its JSON response."""

    timeout = aiohttp.ClientTimeout(
        total=timeout_seconds
    )

    try:
        async with aiohttp.ClientSession(
            timeout=timeout
        ) as session, session.post(
            url,
            headers=headers,
            json=payload,
            allow_redirects=False,
        ) as response:

            if response.status != 200:
                retry_after = _retry_after_seconds(
                    response.headers.get("Retry-After")
                )

                # Do not include response bodies or request headers
                # in error messages; this avoids accidental leakage.
                raise ProviderHTTPError(
                    response.status,
                    f"Provider returned HTTP {response.status}",
                    retry_after,
                )

            try:
                data = await response.json()

            except (
                ValueError,
                aiohttp.ContentTypeError,
            ) as exc:
                raise ValueError(
                    "Provider returned invalid HTTP JSON"
                ) from exc

            if not isinstance(data, dict):
                raise TypeError(
                    "Provider HTTP response must be an object"
                )

            return data

    except asyncio.CancelledError:
        raise

    except (
        aiohttp.ClientError,
        asyncio.TimeoutError,
    ) as exc:
        raise ProviderNetworkError(
            f"Network/timeout failure: {type(exc).__name__}"
        ) from exc


def _make_gemini_provider(
    api_key: str,
    model: str,
) -> Provider:
    """Create the Gemini provider adapter."""

    async def call(text: str) -> str:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/"
            f"models/{model}:generateContent"
        )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": text}],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
            },
        }

        data = await _post_json(
            url,
            {"x-goog-api-key": api_key},
            payload,
            settings.timeout_seconds,
        )

        return _response_text(data, "gemini")

    return Provider("gemini", call)


def _make_openai_compatible_provider(
    name: str,
    api_key: str,
    model: str,
    base_url: str,
) -> Provider:
    """Create a Groq or DeepSeek provider adapter."""

    async def call(text: str) -> str:
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Return only one valid JSON object. "
                        "Do not use Markdown fences or "
                        "explanatory text."
                    ),
                },
                {
                    "role": "user",
                    "content": text,
                },
            ],
            "response_format": {
                "type": "json_object"
            },
            "temperature": 0,
        }

        data = await _post_json(
            f"{base_url.rstrip('/')}/chat/completions",
            {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            payload,
            settings.timeout_seconds,
        )

        return _response_text(data, name)

    return Provider(name, call)


def configured_provider_chain() -> list[Provider]:
    """Activate only providers with configured credentials."""

    providers = []

    if settings.gemini_api_key:
        providers.append(
            _make_gemini_provider(
                settings.gemini_api_key,
                settings.gemini_model,
            )
        )

    if settings.groq_api_key:
        providers.append(
            _make_openai_compatible_provider(
                "groq",
                settings.groq_api_key,
                settings.groq_model,
                "https://api.groq.com/openai/v1",
            )
        )

    if settings.deepseek_api_key:
        providers.append(
            _make_openai_compatible_provider(
                "deepseek",
                settings.deepseek_api_key,
                settings.deepseek_model,
                "https://api.deepseek.com",
            )
        )

    return providers


class LLMOrchestrator:
    """Execute chunks with bounded retries and provider fallback."""

    RETRYABLE_HTTP_STATUSES: ClassVar[frozenset[int]] = frozenset(
        {408, 425, 429}
    )

    def __init__(
        self,
        providers: list[Provider],
        max_attempts: int = 3,
        max_chars: int | None = None,
        overlap_chars: int | None = None,
        max_split_depth: int | None = None,
    ):
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")

        self.providers = list(providers)
        self.max_attempts = max_attempts

        self.max_chars = (
            max_chars
            if max_chars is not None
            else settings.llm_max_chars
        )

        self.overlap_chars = (
            overlap_chars
            if overlap_chars is not None
            else settings.llm_overlap_chars
        )

        self.max_split_depth = (
            max_split_depth
            if max_split_depth is not None
            else settings.llm_max_split_depth
        )

        if self.max_split_depth < 0:
            raise ValueError(
                "max_split_depth cannot be negative"
            )

        # Validate chunk settings immediately.
        semantic_chunks(
            "",
            max_chars=self.max_chars,
            overlap_chars=self.overlap_chars,
        )

    async def _backoff(
        self,
        attempt: int,
        retry_after: float | None = None,
    ) -> None:
        """Bounded exponential backoff with optional Retry-After."""

        if retry_after is not None:
            delay = min(60.0, max(0.0, retry_after))
        else:
            delay = min(20.0, 2 ** attempt)
            delay += random.uniform(0, 1)

        await asyncio.sleep(delay)

    @staticmethod
    def _quarantine(
        chunk: str,
        failures: list[str],
    ) -> dict:
        """Create a privacy-conscious failure record."""

        return {
            "error": "All configured providers failed",
            "reason": failures or ["No providers configured"],
            "quarantined": True,
            "content_hash": hashlib.sha256(
                chunk.encode("utf-8")
            ).hexdigest(),
            "content_chars": len(chunk),
        }

    async def _process_chunk(
        self,
        chunk: str,
        depth: int = 0,
    ) -> list[dict]:

        failures = []

        for provider in self.providers:
            for attempt in range(self.max_attempts):
                try:
                    raw = await provider.call(chunk)
                    parsed = _extract_json_object(raw)

                    return [
                        {
                            "provider": provider.name,
                            "data": parsed,
                        }
                    ]

                except asyncio.CancelledError:
                    raise

                except ProviderHTTPError as exc:
                    # Payload too large: split and retry adaptively.
                    if exc.status == 413:
                        if depth >= self.max_split_depth:
                            failures.append(
                                f"{provider.name}: HTTP 413; "
                                "maximum split depth reached"
                            )
                            break

                        smaller_limit = len(chunk) // 2

                        if smaller_limit < 1:
                            failures.append(
                                f"{provider.name}: HTTP 413; "
                                "chunk cannot be split"
                            )
                            break

                        pieces = split_chunk(
                            chunk,
                            smaller_limit,
                        )

                        if len(pieces) < 2:
                            failures.append(
                                f"{provider.name}: HTTP 413; "
                                "adaptive split unsuccessful"
                            )
                            break

                        results = []

                        # Each smaller piece gets its own complete
                        # provider fallback sequence.
                        for piece in pieces:
                            results.extend(
                                await self._process_chunk(
                                    piece,
                                    depth + 1,
                                )
                            )

                        return results

                    retryable = (
                        exc.status in self.RETRYABLE_HTTP_STATUSES
                        or exc.status >= 500
                    )

                    if retryable and attempt + 1 < self.max_attempts:
                        await self._backoff(
                            attempt,
                            exc.retry_after,
                        )
                        continue

                    failures.append(
                        f"{provider.name}: HTTP {exc.status}"
                    )
                    break

                except ProviderNetworkError as exc:
                    if attempt + 1 < self.max_attempts:
                        await self._backoff(attempt)
                        continue

                    failures.append(
                        f"{provider.name}: {type(exc).__name__}"
                    )
                    break

                except (
                    ValueError,
                    TypeError,
                    KeyError,
                    IndexError,
                    AttributeError,
                    RuntimeError,
                ) as exc:
                    # Invalid JSON, malformed responses and known
                    # permanent provider failures go to next provider.
                    # Avoid storing exception messages because they
                    # may contain request or response content.
                    failures.append(
                        f"{provider.name}: {type(exc).__name__}"
                    )
                    break

        return [
            self._quarantine(chunk, failures)
        ]

    async def extract(self, text: str) -> list[dict]:
        """Extract JSON objects from bounded semantic chunks."""

        if not isinstance(text, str):
            raise TypeError("text must be a string")

        if not text.strip():
            return []

        chunks = semantic_chunks(
            text,
            max_chars=self.max_chars,
            overlap_chars=self.overlap_chars,
        )

        results = []

        for chunk in chunks:
            results.extend(
                await self._process_chunk(chunk)
            )

        return results
