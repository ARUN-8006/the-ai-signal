
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_type TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    published_at TEXT,
    collected_at TEXT NOT NULL,
    UNIQUE(source_name, canonical_url)
);

CREATE TABLE IF NOT EXISTS entity_mapping_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_name TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    method TEXT NOT NULL,
    confidence REAL NOT NULL,
    created_at TEXT NOT NULL
);
"""


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path="data/ai_signal.db"):
        self.path = path

    async def init(self):
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

        async with aiosqlite.connect(self.path) as db:
            await db.executescript(SCHEMA)
            await db.commit()

    async def add_record(
        self,
        record_type,
        source_name,
        source_url,
        payload,
        published_at=None,
    ):
        canonical_url = source_url.strip().rstrip("/")

        serialized = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
        )

        digest = content_hash(serialized)
        now = datetime.now(timezone.utc).isoformat()

        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                """
                INSERT OR IGNORE INTO records
                (
                    record_type,
                    source_name,
                    source_url,
                    canonical_url,
                    content_hash,
                    payload_json,
                    published_at,
                    collected_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_type,
                    source_name,
                    source_url,
                    canonical_url,
                    digest,
                    json.dumps(payload, ensure_ascii=False),
                    published_at,
                    now,
                ),
            )

            await db.commit()
            return cur.rowcount == 1

    async def update_payload(
        self,
        source_name,
        source_url,
        payload,
        published_at=None,
    ):
        """Update an existing record without inserting a duplicate."""

        canonical_url = source_url.strip().rstrip("/")

        serialized = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
        )

        digest = content_hash(serialized)

        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(
                """
                UPDATE records
                SET payload_json = ?,
                    content_hash = ?,
                    published_at = ?
                WHERE source_name = ?
                  AND canonical_url = ?
                """,
                (
                    json.dumps(payload, ensure_ascii=False),
                    digest,
                    published_at,
                    source_name,
                    canonical_url,
                ),
            )

            await db.commit()
            return cur.rowcount == 1

    async def add_mapping(self, resolution, *, approved=False):
        """
        Save an exact mapping automatically.

        Fuzzy mappings require explicit approval.
        Ambiguous and unmatched resolutions are never persisted.
        """

        raw_name = getattr(resolution, "raw_name", None)
        canonical_name = getattr(resolution, "canonical_name", None)
        method = getattr(resolution, "method", None)
        confidence = getattr(resolution, "confidence", None)

        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError("Mapping raw_name must be non-empty")

        if not isinstance(canonical_name, str) or not canonical_name.strip():
            raise ValueError("Mapping canonical_name must be non-empty")

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
            or not 0.0 <= confidence <= 1.0
        ):
            raise ValueError("Mapping confidence must be between 0 and 1")

        if method == "exact_normalized":
            if confidence != 1.0:
                raise ValueError("Exact mappings must have confidence 1.0")

            saved_method = "exact_normalized"

        elif method == "fuzzy_review_required":
            if approved is not True:
                raise PermissionError(
                    "Fuzzy mapping requires explicit boolean approval"
                )

            if confidence < 0.94:
                raise ValueError("Fuzzy mapping confidence is below threshold")

            saved_method = "fuzzy_approved"

        else:
            raise ValueError(
                f"Mapping method cannot be persisted: {method!r}"
            )

        now = datetime.now(timezone.utc).isoformat()

        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                """
                INSERT INTO entity_mapping_log
                (raw_name, canonical_name, method, confidence, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    raw_name.strip(),
                    canonical_name.strip(),
                    saved_method,
                    float(confidence),
                    now,
                ),
            )

            await db.commit()

    async def rows(self, record_type=None):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row

            if record_type:
                cur = await db.execute(
                    """
                    SELECT * FROM records
                    WHERE record_type = ?
                    ORDER BY id
                    """,
                    (record_type,),
                )
            else:
                cur = await db.execute(
                    "SELECT * FROM records ORDER BY id"
                )

            return [dict(row) for row in await cur.fetchall()]

    async def mappings(self):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row

            cur = await db.execute(
                "SELECT * FROM entity_mapping_log ORDER BY id"
            )

            return [dict(row) for row in await cur.fetchall()]
