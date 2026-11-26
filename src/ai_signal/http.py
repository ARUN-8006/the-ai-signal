
import asyncio
import ipaddress
import math
import random
import socket
import unicodedata
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import aiohttp
from aiohttp.resolver import DefaultResolver
from yarl import URL

from .config import settings

RETRYABLE = {408, 425, 429, 500, 502, 503, 504}
REDIRECTS = {301, 302, 303, 307, 308}


class RobotsDeniedError(PermissionError):
    """Raised when robots.txt disallows a crawler request."""


class RobotsUnavailableError(RuntimeError):
    """Raised when robots policy cannot be safely established."""


class UnsafeDestinationError(Exception):
    """Raised when a URL or resolved network destination is not public-safe."""


def _is_public_address(address) -> bool:
    """Allow globally routable unicast addresses only."""
    return (
        address.is_global
        and not address.is_private
        and not address.is_loopback
        and not address.is_link_local
        and not address.is_unspecified
        and not address.is_multicast
        and not address.is_reserved
        and getattr(address, "scope_id", None) is None
        and getattr(address, "ipv4_mapped", None) is None
    )


def _validate_public_address(value):
    """Parse and validate an IP address, failing closed on unsafe values."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise UnsafeDestinationError(
            f"Invalid destination IP address: {value!r}"
        ) from exc

    if not _is_public_address(address):
        raise UnsafeDestinationError(
            f"Non-public destination IP address rejected: {address}"
        )

    return address


def _validate_hostname(hostname: str) -> None:
    """Conservatively validate DNS labels and their IDNA A-labels."""
    if not isinstance(hostname, str) or not hostname:
        raise ValueError("Hostname must not be empty")

    if hostname.endswith("."):
        hostname = hostname[:-1]

    if not hostname or hostname.endswith("."):
        raise ValueError("Hostname contains an empty DNS label")

    ascii_labels = []

    for label in hostname.split("."):
        if not label:
            raise ValueError("Hostname contains an empty DNS label")

        is_alabel = label.lower().startswith("xn--")

        if is_alabel:
            try:
                unicode_label = (
                    label[4:].lower().encode("ascii").decode("punycode")
                )
                if not unicode_label or unicode_label.isascii():
                    raise ValueError("Invalid IDNA A-label payload")

                if (
                    unicode_label.encode("punycode").decode("ascii").lower()
                    != label[4:].lower()
                ):
                    raise ValueError("IDNA A-label round-trip failed")

                ascii_label = label.lower()

            except (UnicodeError, ValueError) as exc:
                raise ValueError("Invalid IDNA A-label") from exc

            validation_label = unicode_label

        elif label.isascii():
            validation_label = label
            ascii_label = label.lower()

        else:
            validation_label = label

            try:
                if unicodedata.normalize("NFC", label) != label:
                    raise ValueError("Unicode label must use NFC normalization")

                punycode = label.encode("punycode").decode("ascii").lower()
                decoded = punycode.encode("ascii").decode("punycode")

                if decoded != label:
                    raise ValueError("Unicode Punycode round-trip failed")

                ascii_label = "xn--" + punycode

            except (UnicodeError, ValueError) as exc:
                raise ValueError("Invalid Unicode hostname label") from exc

        if unicodedata.normalize("NFC", validation_label) != validation_label:
            raise ValueError("IDNA label must use NFC normalization")

        if (
            validation_label.startswith("-")
            or validation_label.endswith("-")
        ):
            raise ValueError("DNS labels cannot start or end with a hyphen")

        if (
            len(validation_label) >= 4
            and validation_label[2:4] == "--"
            and not is_alabel
        ):
            raise ValueError("Reserved DNS label hyphen positions")

        if unicodedata.category(validation_label[0]).startswith("M"):
            raise ValueError("DNS label cannot start with a combining mark")

        for char in validation_label:
            if char == "-":
                continue

            category = unicodedata.category(char)
            if not (
                category.startswith("L")
                or category.startswith("M")
                or category == "Nd"
            ):
                raise ValueError("Invalid character in DNS label")

        bidi_classes = [
            unicodedata.bidirectional(char)
            for char in validation_label
        ]

        if any(
            bidi_class in {"R", "AL", "AN"}
            for bidi_class in bidi_classes
        ):
            allowed_bidi = {
                "R", "AL", "AN", "EN", "ES", "CS",
                "ET", "ON", "BN", "NSM",
            }

            if bidi_classes[0] not in {"R", "AL"}:
                raise ValueError("Invalid bidirectional label start")

            if any(
                bidi_class not in allowed_bidi
                for bidi_class in bidi_classes
            ):
                raise ValueError("Invalid bidirectional character sequence")

            last_non_nsm = next(
                (
                    bidi_class
                    for bidi_class in reversed(bidi_classes)
                    if bidi_class != "NSM"
                ),
                None,
            )

            if last_non_nsm not in {"R", "AL", "EN", "AN"}:
                raise ValueError("Invalid bidirectional label ending")

            if "EN" in bidi_classes and "AN" in bidi_classes:
                raise ValueError("Mixed European and Arabic numerals")

        if not ascii_label or not ascii_label.isascii():
            raise ValueError("Invalid ASCII DNS label")

        if len(ascii_label) > 63:
            raise ValueError("DNS label exceeds 63 octets")

        if (
            not ascii_label[0].isalnum()
            or not ascii_label[-1].isalnum()
            or any(
                not (char.isalnum() or char == "-")
                for char in ascii_label
            )
        ):
            raise ValueError("Invalid DNS label syntax")

        ascii_labels.append(ascii_label)

    total_octets = sum(map(len, ascii_labels)) + len(ascii_labels) - 1
    if total_octets > 253:
        raise ValueError("Hostname exceeds 253 octets")


class PublicOnlyResolver:
    """Resolve hostnames and reject the entire result if any IP is unsafe."""

    def __init__(self, resolver=None):
        self._resolver = resolver if resolver is not None else DefaultResolver()

    async def resolve(self, host, port=0, family=socket.AF_INET):
        results = await self._resolver.resolve(host, port, family=family)

        if not isinstance(results, (list, tuple)) or not results:
            raise UnsafeDestinationError(
                f"DNS returned malformed or no destination addresses for {host!r}"
            )

        for result in results:
            if not isinstance(result, dict) or not isinstance(
                result.get("host"), str
            ):
                raise UnsafeDestinationError(
                    f"DNS returned a malformed destination record for {host!r}"
                )

            _validate_public_address(result["host"])

        return results

    async def close(self):
        await self._resolver.close()


def _safe_socket_factory(addr_info):
    """Validate the actual destination immediately before socket creation."""
    family, socket_type, proto, _, sockaddr = addr_info
    _validate_public_address(sockaddr[0])

    if family == socket.AF_INET6 and len(sockaddr) > 3 and sockaddr[3]:
        raise UnsafeDestinationError(
            "Scoped IPv6 socket destinations are not permitted"
        )

    return socket.socket(
        family=family,
        type=socket_type,
        proto=proto,
    )


def retry_after_seconds(value: str | None) -> float | None:
    """Parse Retry-After as seconds or an HTTP date."""
    if not value:
        return None

    value = value.strip()

    try:
        seconds = float(value)
        if seconds >= 0:
            return min(seconds, 120.0)
    except ValueError:
        pass

    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)

        delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
        return min(max(0.0, delay), 120.0)
    except (TypeError, ValueError, OverflowError):
        return None


class AsyncFetcher:
    def __init__(
        self,
        concurrency: int | None = None,
        timeout_seconds: int | None = None,
    ):
        effective_concurrency = (
            settings.max_concurrency if concurrency is None else concurrency
        )
        if (
            not isinstance(effective_concurrency, int)
            or isinstance(effective_concurrency, bool)
            or effective_concurrency < 1
        ):
            raise ValueError("concurrency must be a positive integer")

        effective_timeout = (
            settings.timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        if (
            not isinstance(effective_timeout, int)
            or isinstance(effective_timeout, bool)
            or effective_timeout < 1
        ):
            raise ValueError("timeout_seconds must be a positive integer")

        self.semaphore = asyncio.Semaphore(effective_concurrency)
        self.timeout = aiohttp.ClientTimeout(total=effective_timeout)

        self.user_agent = settings.crawler_user_agent
        if not self.user_agent:
            raise ValueError("CRAWLER_USER_AGENT cannot be empty")

        self.headers = {"User-Agent": self.user_agent}
        if settings.crawler_contact:
            self.headers["From"] = settings.crawler_contact

        self.robots_enabled = settings.crawler_robots_enabled
        self.minimum_interval = settings.crawler_min_interval

        if (
            not isinstance(self.minimum_interval, (int, float))
            or isinstance(self.minimum_interval, bool)
            or not math.isfinite(self.minimum_interval)
            or self.minimum_interval < 0
        ):
            raise ValueError(
                "CRAWLER_MIN_INTERVAL_SECONDS must be finite and non-negative"
            )

        self.session: aiohttp.ClientSession | None = None

        self._robots: dict[str, RobotFileParser | Exception] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._last_request: dict[str, float] = {}

    async def __aenter__(self):
        connector = aiohttp.TCPConnector(
            resolver=PublicOnlyResolver(),
            use_dns_cache=False,
            socket_factory=_safe_socket_factory,
            happy_eyeballs_delay=None,
        )
        self.session = aiohttp.ClientSession(
            timeout=self.timeout,
            headers=self.headers,
            connector=connector,
            trust_env=False,
        )
        return self

    async def __aexit__(self, *_):
        if self.session:
            await self.session.close()
            self.session = None

    @staticmethod
    def _canonical_url(url: str) -> str:
        # Validate before normalization, then validate the exact URL
        # representation that aiohttp will use for the request.
        AsyncFetcher._origin(url)
        canonical_url = str(URL(url))
        AsyncFetcher._origin(canonical_url)
        return canonical_url

    @staticmethod
    def _origin(url: str) -> str:
        try:
            parsed = urlsplit(url)
            hostname = parsed.hostname
            port = parsed.port
        except (TypeError, ValueError) as exc:
            raise ValueError("Malformed HTTP(S) URL") from exc

        if parsed.scheme not in {"http", "https"} or not hostname:
            raise ValueError("Only valid HTTP(S) URLs are supported")

        if parsed.username is not None or parsed.password is not None:
            raise ValueError("URL credentials are not permitted")

        if "%" in hostname:
            raise UnsafeDestinationError(
                "Scoped or percent-encoded hostnames are not permitted"
            )

        if parsed.netloc.endswith(":") or (
            parsed.netloc.startswith("[") and parsed.netloc.endswith(":")
        ):
            raise ValueError("An explicit URL port cannot be empty")

        if port is not None and not 1 <= port <= 65535:
            raise ValueError("URL port must be between 1 and 65535")

        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            try:
                socket.inet_aton(hostname)
            except OSError:
                pass
            else:
                raise UnsafeDestinationError(
                    "Legacy numeric IPv4 hostname representations are forbidden"
                )

            _validate_hostname(hostname)
        else:
            _validate_public_address(hostname)

        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"

    async def _load_robots(self, origin: str):
        if not self.robots_enabled:
            return None

        cached = self._robots.get(origin)
        if cached is not None:
            if isinstance(cached, Exception):
                raise RobotsUnavailableError(
                    f"Robots policy unavailable for {origin}"
                ) from cached
            return cached

        lock = self._robots_locks.setdefault(origin, asyncio.Lock())

        async with lock:
            cached = self._robots.get(origin)
            if cached is not None:
                if isinstance(cached, Exception):
                    raise RobotsUnavailableError(
                        f"Robots policy unavailable for {origin}"
                    ) from cached
                return cached

            if not self.session:
                raise RuntimeError("Use AsyncFetcher as an async context manager")

            robots_url = self._canonical_url(f"{origin}/robots.txt")

            try:
                current_robots_url = robots_url

                for _ in range(11):
                    current_robots_url = self._canonical_url(current_robots_url)

                    async with self.semaphore, self.session.get(
                        current_robots_url,
                        allow_redirects=False,
                    ) as response:
                        status = response.status

                        if status in REDIRECTS:
                            location = response.headers.get("Location")
                            if not location:
                                raise RobotsUnavailableError(
                                    "Robots redirect has no Location header"
                                )

                            current_robots_url = self._canonical_url(
                                urljoin(current_robots_url, location)
                            )
                            continue

                        if status == 404:
                            lines = []
                        elif status in (401, 403):
                            raise RobotsUnavailableError(
                                f"Robots policy access denied: HTTP {status}"
                            )
                        elif 200 <= status < 300:
                            body = await response.text()
                            lines = body.splitlines()
                        else:
                            raise RobotsUnavailableError(
                                f"Cannot establish robots policy: HTTP {status}"
                            )
                        break
                else:
                    raise RobotsUnavailableError(
                        "Too many redirects while fetching robots.txt"
                    )

                parser = RobotFileParser()
                parser.set_url(robots_url)
                parser.parse(lines)

                self._robots[origin] = parser
                self._last_request[origin] = (
                    asyncio.get_running_loop().time()
                )
                return parser

            except RobotsUnavailableError as exc:
                self._robots[origin] = exc
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                self._robots[origin] = exc
                raise RobotsUnavailableError(
                    f"Robots policy request failed for {origin}"
                ) from exc

    async def _check_robots(self, url: str) -> float:
        url = self._canonical_url(url)
        origin = self._origin(url)
        parser = await self._load_robots(origin)

        if parser is None:
            return 0.0

        if not parser.can_fetch(self.user_agent, url):
            raise RobotsDeniedError(
                f"robots.txt disallows this URL: {url}"
            )

        delay = parser.crawl_delay(self.user_agent)
        if delay is None:
            delay = parser.crawl_delay("*")

        try:
            return max(0.0, float(delay)) if delay is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    async def _pace(self, url: str, crawl_delay: float):
        origin = self._origin(url)
        lock = self._host_locks.setdefault(origin, asyncio.Lock())
        interval = max(self.minimum_interval, crawl_delay)

        async with lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            previous = self._last_request.get(origin)

            if previous is not None:
                wait = interval - (now - previous)
                if wait > 0:
                    await asyncio.sleep(wait)

            self._last_request[origin] = loop.time()

    async def get_text(self, url: str, attempts: int = 4) -> str:
        if not self.session:
            raise RuntimeError(
                "Use AsyncFetcher as an async context manager"
            )

        if not isinstance(attempts, int) or isinstance(attempts, bool):
            raise TypeError("attempts must be an integer")
        if attempts < 1:
            raise ValueError("attempts must be at least 1")

        url = self._canonical_url(url)

        for attempt in range(attempts):
            current_url = url
            retry_delay = None

            try:
                for redirect_count in range(11):
                    crawl_delay = await self._check_robots(current_url)
                    await self._pace(current_url, crawl_delay)

                    async with self.semaphore, self.session.get(
                        current_url,
                        allow_redirects=False,
                    ) as response:
                        if response.status in REDIRECTS:
                            location = response.headers.get("Location")
                            if not location:
                                response.raise_for_status()
                                raise RuntimeError(
                                    "Redirect response has no Location header"
                                )

                            current_url = self._canonical_url(
                                urljoin(current_url, location)
                            )
                            self._origin(current_url)
                            continue

                        if response.status in RETRYABLE:
                            if attempt == attempts - 1:
                                response.raise_for_status()

                            retry_delay = retry_after_seconds(
                                response.headers.get("Retry-After")
                            )
                            break

                        response.raise_for_status()
                        return await response.text()

                else:
                    raise RuntimeError("Too many HTTP redirects")

                if retry_delay is None:
                    retry_delay = (
                        min(30, 2 ** attempt) + random.uniform(0, 1)
                    )

                await asyncio.sleep(retry_delay)

            except (
                UnsafeDestinationError,
                RobotsDeniedError,
                RobotsUnavailableError,
            ):
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if attempt == attempts - 1:
                    raise

                await asyncio.sleep(
                    min(30, 2 ** attempt) + random.uniform(0, 1)
                )

        raise RuntimeError(f"Failed to fetch {url}")
