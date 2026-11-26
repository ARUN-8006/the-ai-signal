from datetime import datetime, timedelta, timezone

from dateutil import parser


def normalize_date(value: str | None, now: datetime | None = None) -> datetime | None:
    """Normalize explicit dates and common relative strings. Missing/ambiguous stays None."""
    if not value:
        return None
    now = now or datetime.now(timezone.utc)
    s = value.strip().lower()
    try:
        if s in {"just now", "now"}:
            return now
        import re
        m = re.fullmatch(r"(\d+)\s+(minute|minutes|min|hour|hours|day|days)\s+ago", s)
        if m:
            n, unit = int(m.group(1)), m.group(2)
            seconds = n * (60 if unit.startswith("min") else 3600 if unit.startswith("hour") else 86400)
            return now - timedelta(seconds=seconds)
        dt = parser.parse(value)
        if dt.tzinfo is None:
            return None  # do not guess the timezone
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError, TypeError):
        return None

def is_within_last_24h(published_at: datetime | None, now: datetime | None = None) -> bool:
    if published_at is None or published_at.tzinfo is None:
        return False
    now = now or datetime.now(timezone.utc)
    dt = published_at.astimezone(timezone.utc)
    return now - timedelta(hours=24) <= dt <= now
