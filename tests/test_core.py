from datetime import datetime, timedelta, timezone

from ai_signal.chunking import semantic_chunks
from ai_signal.dates import is_within_last_24h, normalize_date
from ai_signal.entity_resolution import EntityResolver


def test_relative_date():
    now = datetime(2026, 11, 22, 12, tzinfo=timezone.utc)
    assert normalize_date("2 hours ago", now) == now - timedelta(hours=2)
    assert normalize_date(None, now) is None

def test_freshness_window():
    now = datetime.now(timezone.utc)
    assert is_within_last_24h(now - timedelta(hours=2), now)
    assert not is_within_last_24h(now - timedelta(hours=25), now)
    assert not is_within_last_24h(None, now)

def test_entity_resolution():
    resolver = EntityResolver()
    assert resolver.resolve("Open AI, Inc.").canonical_name == "OpenAI"
    assert resolver.resolve("Unknown Research Lab").method == "unmatched"

def test_chunking_limits():
    text = "\n\n".join(["paragraph " + ("x" * 1200) for _ in range(15)])
    chunks = semantic_chunks(text, max_chars=3000, overlap_chars=100)
    assert chunks
    assert all(len(c) <= 3000 for c in chunks)
