import asyncio
import csv
import json

import pytest
from openpyxl import load_workbook

from ai_signal import export


@pytest.mark.parametrize(
    "value",
    [
        "=1+1",
        "+1+1",
        "@SUM(A1:A2)",
        "-1+1",
        " =1+1",
        "  =1+1",
        "\t=1+1",
        "\r=1+1",
        "\n=1+1",
        "\ufeff=1+1",
    ],
)
def test_excel_safe_neutralizes_formula_like_strings(value):
    assert export.excel_safe(value) == "'" + value


@pytest.mark.parametrize(
    "value",
    [
        "-42",
        "-3.14",
        "-1e-3",
        "normal text",
        "normal text =1+1",
        "'=1+1",
    ],
)
def test_excel_safe_preserves_non_formula_strings(value):
    assert export.excel_safe(value) == value


@pytest.mark.parametrize("value", [-42, -3.14, 0, 42, None, True])
def test_excel_safe_preserves_non_string_values(value):
    assert export.excel_safe(value) is value


def test_excel_safe_serializes_nested_values():
    value = {"authors": ["A", "B"], "metadata": {"verified": True}}
    assert export.excel_safe(value) == json.dumps(value, ensure_ascii=False)


def test_flatten_record_protects_dynamic_and_fixed_text_fields():
    row = {
        "record_type": "STARTUP",
        "source_name": "fallback source",
        "source_url": "https://example.com/item",
        "collected_at": "2026-11-25T00:00:00+00:00",
        "published_at": None,
        "payload_json": json.dumps(
            {
                "schemaVersion": "1.0",
                "recordType": "STARTUP",
                "source": {"name": "=malicious_source"},
                "content": {
                    "title": "=1+1",
                    "negative_metric": -42,
                    "metadata": {"verified": True},
                },
            }
        ),
    }

    result = export.flatten_record(row)

    assert result["source_name"] == "'=malicious_source"
    assert result["title"] == "'=1+1"
    assert result["negative_metric"] == -42
    assert result["metadata"] == '{"verified": true}'


def test_export_all_protects_csv_and_xlsx_and_preserves_numeric_values(
    tmp_path, monkeypatch
):
    row = {
        "record_type": "STARTUP",
        "source_name": "fallback source",
        "source_url": "https://example.com/item",
        "collected_at": "2026-11-25T00:00:00+00:00",
        "published_at": None,
        "payload_json": json.dumps(
            {
                "schemaVersion": "1.0",
                "recordType": "STARTUP",
                "source": {"name": "=source_formula"},
                "content": {
                    "title": "=1+1",
                    "negative_metric": -42,
                    "description": "ordinary text",
                    "github_url": "https://github.com/example/research",
                    "github_stars": 123,
                    "github_repo_name": "example/research",
                    "github_verification_status": "verified",
                    "github_metric_status": "verified_stars",
                    "github_checked_at": "2026-11-25T00:00:00+00:00",
                },
            }
        ),
    }

    mappings = [
        {
            "id": 1,
            "raw_name": "=mapping_formula",
            "canonical_name": "Safe name",
            "method": "exact_normalized",
            "confidence": 1.0,
            "created_at": "2026-11-25T00:00:00+00:00",
        }
    ]

    class FakeStore:
        def __init__(self, db_path):
            self.db_path = db_path

        async def rows(self):
            return [row]

        async def mappings(self):
            return mappings

    monkeypatch.setattr(export, "Store", FakeStore)
    monkeypatch.chdir(tmp_path)

    workbook_path = asyncio.run(export.export_all("isolated-test.db"))

    csv_path = tmp_path / "exports" / "startups.csv"
    with csv_path.open(encoding="utf-8-sig", newline="") as file:
        csv_rows = list(csv.DictReader(file))

    assert len(csv_rows) == 1
    assert csv_rows[0]["title"] == "'=1+1"
    assert csv_rows[0]["source_name"] == "'=source_formula"
    assert csv_rows[0]["negative_metric"] == "-42"
    assert csv_rows[0]["github_url"] == "https://github.com/example/research"
    assert csv_rows[0]["github_stars"] == "123"
    assert csv_rows[0]["github_repo_name"] == "example/research"
    assert csv_rows[0]["github_verification_status"] == "verified"
    assert csv_rows[0]["github_metric_status"] == "verified_stars"
    assert csv_rows[0]["github_checked_at"] == "2026-11-25T00:00:00+00:00"

    mapping_csv = tmp_path / "exports" / "entity_mapping_log.csv"
    with mapping_csv.open(encoding="utf-8-sig", newline="") as file:
        mapping_rows = list(csv.DictReader(file))

    assert mapping_rows[0]["raw_name"] == "'=mapping_formula"

    workbook = load_workbook(workbook_path, data_only=False)
    startup_sheet = workbook["Startups"]

    headers = {
        startup_sheet.cell(row=1, column=column).value: column
        for column in range(1, startup_sheet.max_column + 1)
    }

    title_cell = startup_sheet.cell(row=2, column=headers["title"])
    source_cell = startup_sheet.cell(row=2, column=headers["source_name"])
    negative_cell = startup_sheet.cell(
        row=2, column=headers["negative_metric"]
    )

    assert title_cell.value == "'=1+1"
    assert title_cell.data_type == "s"
    assert source_cell.value == "'=source_formula"
    assert source_cell.data_type == "s"
    assert negative_cell.value == -42
    assert negative_cell.data_type == "n"

    assert startup_sheet.cell(row=2, column=headers["github_url"]).value == (
        "https://github.com/example/research"
    )
    assert startup_sheet.cell(row=2, column=headers["github_stars"]).value == 123
    assert startup_sheet.cell(row=2, column=headers["github_stars"]).data_type == "n"
    assert startup_sheet.cell(row=2, column=headers["github_repo_name"]).value == (
        "example/research"
    )
    assert startup_sheet.cell(
        row=2, column=headers["github_verification_status"]
    ).value == "verified"
    assert startup_sheet.cell(
        row=2, column=headers["github_metric_status"]
    ).value == "verified_stars"
    assert startup_sheet.cell(
        row=2, column=headers["github_checked_at"]
    ).value == "2026-11-25T00:00:00+00:00"

    mapping_sheet = workbook["Entity Mapping Log"]
    assert mapping_sheet["B2"].value == "'=mapping_formula"
    assert mapping_sheet["B2"].data_type == "s"

    workbook.close()
