# THE AI SIGNAL

## Text-Based Project Walkthrough & Evidence Guide

Prepared from the uploaded project_inspection.txt inventory · 26
November 2026

## 1. Project at a glance

This document is a screenless, written walkthrough intended to accompany
a repository or project submission when a Loom video/audio recording
cannot be provided.

The uploaded inspection file is a recursive file-path inventory. It
confirms that the listed files and folders were present in the captured
project directory, but it does not contain source-code contents, command
output, test results, or a live application recording.

## 2. What the inventory shows

Application package: src/ai_signal/

Core modules listed: arxiv.py, chunking.py, cli.py, config.py, dates.py,
entity_resolution.py, export.py, github.py, github_enrichment.py,
http.py, jobs.py, llm.py, models.py, news.py, news_review.py,
products.py, relevance.py, startups.py, storage.py.

Data and generated outputs listed: data/ai_signal.db;
exports/ai_signal_output.xlsx; exports/entity_mapping_log.csv;
exports/jobs.csv; exports/news.csv; exports/news_collection_report.json;
exports/products.csv; exports/research_papers.csv; exports/startups.csv.

Documentation listed: README.md, docs/architecture.md,
docs/architecture.pdf, docs/run_audit_template.md,
docs/source_register.md.

Test files listed: tests for CLI, configuration, core logic, entity
resolution, export, GitHub enrichment, HTTP, jobs, LLM, news, products,
relevance, and startups.

Automation/configuration listed: pyproject.toml and
.github/workflows/ci.yml.

## 3. Architecture walkthrough (based on filenames only)

Collection layer: ArXiv, GitHub, startups, products, jobs, and news
modules indicate separate source-specific collection/enrichment
components.

Processing layer: chunking, dates, entity resolution, and relevance
modules indicate data-normalization, matching, and filtering
responsibilities.

Service/integration layer: HTTP and LLM modules indicate
outbound-request and language-model integration boundaries.

Persistence and delivery layer: storage.py plus the SQLite database path
indicate local persistence; export.py and the exports directory indicate
spreadsheet/CSV/report output.

Command-line layer: cli.py and the listed console entry-point metadata
indicate a CLI-oriented way to operate the package.

## 4. How to present the project without Loom

Start with the project purpose and the repository README.

Show the architecture diagram/document in docs/architecture.md or
docs/architecture.pdf.

Explain the source collectors and the processing modules using the
package map above.

Show the generated deliverables in exports/ (Excel, CSV, and JSON
report).

Show the test suite names as evidence of test coverage areas. Do not
describe tests as passing unless a fresh test run is available.

Finish with the exact reproducible commands and attach their terminal
output as text evidence.

## 5. Evidence currently available

Available: a recursive path inventory showing the project tree, package
module names, test file names, documentation paths, database path, and
export artifact paths.

Not available in this upload: README contents, architecture document
contents, Python source code, pyproject.toml contents, actual Excel/CSV
contents, pytest output, Git status, commit details, runtime logs,
screenshots, or a working deployed URL.

Therefore this document is an evidence index and written walkthrough,
not an independent code audit or proof that every listed component
works.

## 6. Verification checklist before submission

-   [ ] Open README.md and confirm setup/run instructions match the
    current CLI.
-   [ ] Open docs/architecture.md and confirm the architecture
    description matches the current source.
-   [ ] Run the project test suite and retain the complete terminal
    output.
-   [ ] Run the CLI help command and retain the output.
-   [ ] Confirm the Excel and CSV exports open and contain expected
    headers/records.
-   [ ] Confirm Git status and the commit hash; include them as text
    evidence.
-   [ ] Review .gitignore and ensure .env, credentials, tokens, and
    local database files are not accidentally committed or shared.
-   [ ] Remove or explain unexpected root-level entries named int, type,
    and Write-Host if they are accidental artifacts.

## 7. Security and privacy note

The inventory shows that a .env file exists. Never include its contents
in a public report, screenshot, ZIP, or repository. Share .env.example
only after confirming it contains placeholders and no real credentials.

The inventory also contains .venv, .git internals, caches, and backup
directories. These are not useful as a reviewer-facing project
walkthrough and should not be included in a clean submission bundle
unless specifically required.

## 8. Reviewer-facing summary

The AI Signal repository is organized as a Python package with
source-specific collection modules, processing components for entity
resolution and relevance, persistence/export functionality,
documentation, and a broad set of test files. The uploaded inventory
also lists a local SQLite database and generated spreadsheet/CSV/JSON
artifacts. This written walkthrough is provided as a no-video
alternative for navigating the repository. Functional claims should be
confirmed against the source code and fresh execution evidence.
