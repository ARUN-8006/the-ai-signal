# The AI Signal — Architecture and Implementation Status

**Document type:** Engineering architecture and implementation assessment  
**Status:** P6 documentation baseline  
**Last reviewed:** 2026-11-24

## 1. Project purpose

The AI Signal is an AI ecosystem intelligence platform designed to collect,
normalize, enrich, classify, resolve and export information about:

- AI startups
- AI products and tools
- AI research papers
- AI/ML job openings
- AI industry news
- Entity-resolution decisions

The long-term collection objective is 1,000 startups, 1,000 products and
1,000 research papers, alongside recent news and job signals. These are
targets, not a guarantee that every source currently supplies that volume.

A future scale objective is 500,000+ records. The current implementation
uses local SQLite and should not be described as a horizontally scaled
production deployment.

## 2. Current implemented architecture

### Collection layer

Implemented collectors and integrations include:

- arXiv Atom API research-paper collector.
- AI startup dataset collector.
- Two AI product/tool dataset collectors.
- RSS-based AI news collection with article extraction and fallback content.
- Greenhouse and Ashby public job-board API collection.
- GitHub repository enrichment for research-paper links.

The collectors use source-specific parsing and normalization. The HTTP
fetching layer is shared where integrated.

### HTTP and crawler compliance

`src/ai_signal/http.py` provides the asynchronous `AsyncFetcher`.

Implemented controls include:

- Configurable User-Agent and optional contact information.
- Robots.txt policy retrieval and per-origin caching.
- Fail-closed behavior when robots policy retrieval fails.
- Robots 404 handling as no published robots policy.
- Per-host request pacing and Crawl-delay handling.
- Retry-After support for numeric and HTTP-date values.
- Bounded retries for transient errors.
- Redirect destination robots checks.
- Global concurrency control.

These controls are implemented and covered by automated tests. This does
not establish that every external source has been live-tested or that every
source's terms have been independently approved.

### Storage layer

The current persistent database is SQLite:

`data/ai_signal.db`

The main tables are:

- `records`
- `entity_mapping_log`

The records table stores record type, source name, source URL, canonical URL,
content hash, JSON payload, publication timestamp and collection timestamp.

A uniqueness constraint on `(source_name, canonical_url)` prevents duplicate
inserts for the same source and canonical URL.

The entity mapping log stores raw name, canonical name, resolution method,
confidence and creation timestamp.

The storage implementation uses insert-if-absent behavior. Existing records
must be preserved during audits and documentation work.

### Record types and data models

The application models include:

- STARTUP
- PRODUCT
- RESEARCH_PAPER
- JOB
- NEWS

Pydantic models validate structured record data. Record models reject
unexpected extra fields where configured.

### News classification and review

News collection uses configured RSS feeds from:

- OpenAI
- Google DeepMind
- TechCrunch AI
- The Verge AI
- MIT Technology Review

The pipeline normalizes publication timestamps, applies a strict last-24-hour
window, extracts article text where possible and falls back to RSS content.

A deterministic relevance classifier runs first. Optional LLM review is
restricted to records requiring review. Only records classified as relevant
are stored by the current news collection flow.

LLM news review is disabled by default. Do not describe LLM review as active
unless configuration and live provider execution have been verified.

### Job collection

The job collector uses eight configured public job-board endpoints:

- Anthropic — Greenhouse
- Scale AI — Greenhouse
- Mistral AI — Ashby
- Perplexity — Ashby
- Cohere Health — Greenhouse
- OpenAI — Ashby
- xAI — Greenhouse
- Thinking Machines Lab — Ashby

The collector parses job metadata, normalizes publication dates, filters to
the last 24 hours and applies a conservative AI/ML role relevance check.
Relevant records are inserted through the shared storage layer.

The presence of an endpoint in configuration does not guarantee that it is
currently reachable or returning openings.

### LLM infrastructure

The optional provider order is:

1. Gemini — `gemini-2.5-flash`
2. Groq — `llama-3.3-70b-versatile`
3. DeepSeek — `deepseek-chat`

Implemented capabilities include asynchronous provider adapters, strict JSON
object parsing, bounded retries, Retry-After handling, timeout/network error
handling, HTTP 413 adaptive splitting, semantic chunking and privacy
quarantine.

Privacy quarantine records safe metadata such as hashes and character counts
rather than retaining raw article text in the audit metadata.

Provider credentials have not been configured for verified live provider
validation. Automated tests do not prove live provider availability.

### Entity resolution

`src/ai_signal/entity_resolution.py` contains 50 canonical seed entities.

Implemented behavior includes:

- Unicode NFKD normalization.
- Legal suffix and selected technology-word normalization.
- Exact matching with confidence 1.0.
- Fuzzy matching threshold of 0.94.
- Ambiguity margin of 0.03.
- Fuzzy and ambiguous candidate review.
- Unmatched entities remain unresolved.

Fuzzy mappings require explicit boolean approval before persistence.
Ambiguous and unmatched mappings cannot be stored as confirmed mappings.
Confidence values are validated.

### Export layer

`src/ai_signal/export.py` generates individual CSV files and an Excel
workbook at:

`exports/ai_signal_output.xlsx`

The workbook writer creates six worksheets:

1. Startups
2. Products
3. Research Papers
4. Jobs
5. News
6. Entity Mapping Log

The export implementation applies HTTP/HTTPS source URL validation. JOB and
NEWS records are restricted to the last 24 hours. NEWS exports only records
explicitly classified as relevant.

The implementation creates local CSV and Excel files. A Google Sheets API
integration has not been identified in the inspected project code.

### CLI coverage

The main package CLI currently exposes:

- `init-db`
- `collect-arxiv`
- `collect-startups`
- `collect-products`
- `enrich-github`
- `export`

News and jobs collection are handled through separate modules/scripts rather
than commands in the main CLI.

## 3. Current technology and verification baseline

Observed project environment:

- Python 3.14.7
- SQLite 3.50.4
- aiohttp 3.14.5
- pytest 9.2.0
- pytest-asyncio 1.5.0
- Ruff 0.17.6

P5 verification recorded:

- 99/99 automated tests passed.
- Ruff checks passed.
- Python compile check passed.
- Database preservation check passed.
- HTTP compliance tests: 7/7 passed.

The later P6 test collection independently discovered 99 pytest cases.
Collection is not execution; it must not be presented as a new test run.

P5 tests were automated tests, primarily using controlled/mock behavior.
They do not establish live compliance or availability for every external
source.

Git is not initialized in the inspected project directory. A Git commit hash
is therefore not currently available.

## 4. Planned architecture — not currently implemented

The following are future design options, not current capabilities:

- PostgreSQL migration for larger persistent workloads.
- Kafka or SQS ingestion queues.
- Distributed workers and container orchestration.
- Scheduler-based source cursors and transactional checkpoints.
- Object storage such as S3.
- Vector search using pgvector.
- Knowledge graph storage such as Neo4j.
- Redis caching.
- Distributed rate budgets and provider token buckets.
- Production circuit breakers and centralized observability.
- Horizontally scaled deployment for 500,000+ records.

These systems must not be described as deployed, operational or tested.

A future migration should preserve existing SQLite data and include a
reviewed migration plan, backups, reconciliation and rollback strategy.

## 5. Known limitations and open verification items

- LLM provider credentials and live provider calls are not verified.
- External source availability and terms require source-by-source review.
- Live crawler behavior has not been established by unit tests alone.
- Google Sheets integration has not been identified in inspected code.
- The current main CLI does not expose news and jobs collection commands.
- Export file contents, workbook tab names and actual row counts require a
  separate export verification.
- Database record counts and unique-entity counts must be audited separately.
- Existing architecture PDF content and page count remain unverified.
- Git repository initialization and history are absent in the inspected
  project directory.

## 6. Roadmap

- P6: Architecture and source documentation.
- P7: Read-only database and data-quality audit.
- P8: CSV/Excel export verification and Google Sheets status assessment.
- P9: Professional Windows-compatible README and setup instructions.
- P10: Security and repository hygiene audit.
- P11: GitHub readiness review; no push without explicit approval.
- P12: Submission-form preparation and final QA; never submit without
  explicit user approval.

## 7. Data preservation policy

Audits and documentation must not delete, reset or silently rewrite stored
records. Database schema changes require a separate reviewed migration plan.
Secrets, tokens, API keys and credentials must never be printed in logs,
reports or documentation.
