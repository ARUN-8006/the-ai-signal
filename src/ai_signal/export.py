
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from dateutil import parser

from .dates import is_within_last_24h
from .storage import Store

TABS = {
    "STARTUP": "Startups",
    "PRODUCT": "Products",
    "RESEARCH_PAPER": "Research Papers",
    "JOB": "Jobs",
    "NEWS": "News",
}

BASE_COLUMNS = [
    "schemaVersion",
    "recordType",
    "source_name",
    "source_url",
    "collectedAt",
    "published_at",
]


_NUMERIC_TEXT = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$"
)


def excel_safe(value):
    """Serialize nested values and neutralize spreadsheet formula strings."""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)

    if isinstance(value, str):
        # Spreadsheet applications may ignore leading whitespace or a BOM.
        probe = value.lstrip().lstrip("\ufeff").lstrip()

        formula_like = (
            probe.startswith(("=", "+", "@"))
            or (
                probe.startswith("-")
                and not _NUMERIC_TEXT.fullmatch(probe)
            )
        )

        if formula_like:
            return "'" + value

    return value


def flatten_record(row):
    """Convert the stored record envelope into flat export columns."""
    payload = json.loads(row["payload_json"])

    source = payload.get("source") or {}
    content = payload.get("content") or {}

    record = {
        "schemaVersion": payload.get("schemaVersion", "1.0"),
        "recordType": payload.get("recordType", row["record_type"]),
        "source_name": source.get("name") or row["source_name"],
        "source_url": row["source_url"],
        "collectedAt": payload.get("collectedAt") or row["collected_at"],
        "published_at": row["published_at"],
    }

    for key, value in content.items():
        if key not in record:
            record[key] = excel_safe(value)

    # Protect fixed envelope columns as well as dynamic content fields.
    return {key: excel_safe(value) for key, value in record.items()}


async def export_all(db_path="data/ai_signal.db"):
    store = Store(db_path)

    rows = await store.rows()
    mappings = await store.mappings()

    out = Path("exports")
    out.mkdir(parents=True, exist_ok=True)

    buckets = {name: [] for name in TABS.values()}
    now = datetime.now(timezone.utc)

    for row in rows:
        source_url = row["source_url"]

        if not source_url or not source_url.startswith(("http://", "https://")):
            continue

        # JOB and NEWS: strict last-24-hours filter
        if row["record_type"] in {"JOB", "NEWS"}:
            try:
                published = (
                    parser.isoparse(row["published_at"])
                    if row["published_at"]
                    else None
                )
            except (ValueError, TypeError):
                published = None

            if not is_within_last_24h(published, now):
                continue

        # NEWS: export only explicitly relevant AI articles
        if row["record_type"] == "NEWS":
            try:
                payload = json.loads(row["payload_json"])
                content = payload.get("content") or {}
                relevance = content.get("ai_relevance")
            except (ValueError, TypeError, AttributeError):
                continue

            if relevance != "relevant":
                continue

        tab = TABS.get(row["record_type"])

        if tab:
            buckets[tab].append(flatten_record(row))

    # Export individual CSV files
    for tab, records in buckets.items():
        columns = list(BASE_COLUMNS)

        for record in records:
            for key in record:
                if key not in columns:
                    columns.append(key)

        df = pd.DataFrame(records, columns=columns)

        filename = f"{tab.lower().replace(' ', '_')}.csv"
        df.to_csv(out / filename, index=False, encoding="utf-8-sig")

    # Export Entity Mapping Log
    mapping_columns = [
        "id",
        "raw_name",
        "canonical_name",
        "method",
        "confidence",
        "created_at",
    ]

    mapping_df = pd.DataFrame(mappings, columns=mapping_columns)
    mapping_df = mapping_df.apply(
        lambda column: column.map(excel_safe)
    )
    mapping_df.to_csv(
        out / "entity_mapping_log.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # Export six-tab Excel workbook
    workbook = out / "ai_signal_output.xlsx"

    with pd.ExcelWriter(workbook, engine="openpyxl") as writer:
        for tab, records in buckets.items():
            columns = list(BASE_COLUMNS)

            for record in records:
                for key in record:
                    if key not in columns:
                        columns.append(key)

            pd.DataFrame(records, columns=columns).to_excel(
                writer,
                sheet_name=tab,
                index=False,
            )

        mapping_df.to_excel(
            writer,
            sheet_name="Entity Mapping Log",
            index=False,
        )

    print("\n========== EXPORT REPORT ==========")

    for tab, records in buckets.items():
        print(f"{tab}: {len(records)} records")

    print(f"Entity Mapping Log: {len(mapping_df)} records")
    print(f"Excel workbook: {workbook}")
    print("==================================\n")

    return workbook
