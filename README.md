# The AI Signal

**An auditable AI ecosystem intelligence and data-ingestion platform**

The AI Signal is a Python-based research pipeline for collecting, normalizing, enriching, reviewing and exporting information about AI startups, products, research papers, news and jobs.

The project emphasizes source attribution, data validation, controlled HTTP access, traceability and preservation of collected records.

> **Project status:** Core ingestion, enrichment, review and local export components are implemented. This project should not yet be described as fully production-ready or live-validated. External source availability, provider credentials and deployment behavior require separate verification.

## 1. Current capabilities

| Area | Capability |
|---|---|
| Research | arXiv paper collection |
| Startups | Startup dataset ingestion and attribution |
| Products | AI product dataset ingestion |
| GitHub | Repository association and enrichment |
| News | RSS ingestion, relevance classification and optional review |
| Jobs | Greenhouse and Ashby integrations |
| Entity resolution | Canonical matching, confidence checks and approval safeguards |
| HTTP | Async fetcher, robots checks, host pacing and bounded retries |
| LLM | Optional Gemini, Groq and DeepSeek adapters |
| Storage | SQLite persistence |
| Export | Local CSV files and multi-sheet Excel workbook |

A configured integration does not prove that its endpoint was recently tested or is currently available.

## 2. Technology

- Python 3.10 or newer
- SQLite, aiohttp and aiosqlite
- pandas and openpyxl
- feedparser and python-dateutil
- python-dotenv and Pydantic
- pytest, pytest-asyncio and Ruff

The inspected development environment used Python 3.14.7.

## 3. Repository structure

```text
the_ai_signal/
├── src/
│   └── ai_signal/
│       ├── arxiv.py
│       ├── chunking.py
│       ├── cli.py
│       ├── config.py
│       ├── dates.py
│       ├── entity_resolution.py
│       ├── export.py
│       ├── github.py
│       ├── github_enrichment.py
│       ├── http.py
│       ├── llm.py
│       ├── models.py
│       ├── news.py
│       ├── news_review.py
│       ├── products.py
│       ├── relevance.py
│       ├── startups.py
│       └── storage.py
├── tests/
├── docs/
├── data/
├── exports/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

## 4. Windows setup

Open PowerShell in the project directory:

```powershell
Set-Location "$env:USERPROFILE\Documents\the_ai_signal"
```

Create and activate a virtual environment if needed:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the project and development tools:

```powershell
python -m pip install --upgrade pip
python -m pip install -e .
python -m pip install pytest pytest-asyncio ruff
```

### Environment configuration

Use `.env.example` as the reference for creating a local `.env` file.

Configuration includes database settings, HTTP timeouts, crawler identity and pacing, robots policy, GitHub credentials, optional LLM credentials, model settings and news review controls.

Never commit `.env`, API keys or access tokens. LLM news review is disabled by default. Live provider authentication has not been independently validated.

## 5. Main CLI

The inspected package CLI exposes these commands:

```powershell
ai-signal init-db
ai-signal collect-arxiv --limit 1000
ai-signal collect-startups --limit 1000
ai-signal collect-products --limit 1000
ai-signal enrich-github --limit 1000
ai-signal collect-jobs --database PATH
ai-signal collect-news --database PATH
ai-signal export
```

News and jobs collection are available as `collect-news` and `collect-jobs` commands in the main CLI.

Collection commands can make external requests and modify stored records. Export writes local CSV and Excel files. Review source policies and preserve existing data before running operational commands.

## 6. Configured sources

See `docs/source_register.md` for endpoints and verification notes.

**Research:** arXiv.

**Startups:** AI Market Watch AI Startup Dataset.

**Products:** HARPd and TIORAI datasets.

**News:** OpenAI, Google DeepMind, TechCrunch AI, The Verge AI and MIT Technology Review AI.

**Jobs:** Anthropic, Scale AI, Mistral AI, Perplexity, Cohere Health, xAI and Thinking Machines Lab.

**Repository enrichment:** GitHub API.

**Optional LLM providers:**
- Gemini — `gemini-2.5-flash`
- Groq — `llama-3.3-70b-versatile`
- DeepSeek — `deepseek-chat`

The Cohere Health integration refers to Cohere Health, not Cohere AI.

A source marked implemented means an adapter exists. It does not establish live availability or successful current collection.

## 7. Database and exports

Primary database:

`data/ai_signal.db`

Export directory:

`exports/`

Expected export files:

- `startups.csv`
- `products.csv`
- `research_papers.csv`
- `jobs.csv`
- `news.csv`
- `entity_mapping_log.csv`
- `ai_signal_output.xlsx`

The verified workbook contains six sheets: Startups, Products, Research Papers, Jobs, News and Entity Mapping Log.

Jobs and news exports apply publication-window filtering. News export also includes relevant records only. Export counts therefore need not equal total database counts.

Preserve historical database records and exports before regeneration or migration.

## 8. Historical audit snapshot

The November 2026 database audit recorded:

| Dataset | Records |
|---|---:|
| Startups | 1,000 |
| Products | 1,000 |
| Research papers | 1,000 |
| Jobs | 6 |
| News | 11 |
| **Total** | **3,017** |

GitHub enrichment audit:
- 65 papers had GitHub URLs in their source data.
- 63 repository associations were verified.
- 2 repository lookups returned not found.
- 935 papers had no GitHub URL in the source data.

The audited news export contained 4 records compared with 11 news records in the database because of export filtering.

The audited SQLite integrity check passed. These are historical snapshot figures, not current live collection totals.

## 9. Data quality and responsible collection

Implemented safeguards include:

- Source URL validation and structured record storage.
- Source attribution and license metadata where supplied.
- Canonical entity matching and confidence thresholds.
- Explicit approval for fuzzy entity matches.
- Publication-date handling and news relevance classification.
- Review and quarantine paths for uncertain LLM-assisted decisions.
- Robots policy checks, host pacing and bounded HTTP retries.

Automated tests do not prove that every third-party source permits access or is currently operational. Review source terms, attribution and access restrictions before live collection.

## 10. Testing

Run the test suite:

```powershell
python -m pytest -q
```

Run Ruff:

```powershell
python -m ruff check src/ai_signal tests
```

Run compilation checks:

```powershell
python -m compileall -q src/ai_signal tests
```

Historical P5 verification recorded 99/99 passing automated tests, successful Ruff checks and successful compilation. Current checks must be rerun against the current working tree.

## 11. Documentation

- `docs/architecture.md` — architecture, implementation and limitations.
- `docs/source_register.md` — configured sources and verification notes.
- `docs/run_audit_template.md` — collection and audit reporting template.

## 12. Known limitations

The following are not established as completed production capabilities:

- Live validation of all external sources.
- Verified live authentication for optional LLM providers.
- Google Sheets publishing; no integration was identified in inspected code.

- PostgreSQL, Kafka/SQS, distributed workers or scheduler infrastructure.
- S3, pgvector, Neo4j or Redis integrations.
- Horizontally scaled deployment and production observability.
- Production-grade distributed rate budgets and circuit breakers.

The existing architecture PDF also requires separate content and page-count verification.

## 13. Data preservation and security

Before changing project data, schemas, exports or configuration:

1. Inspect the current implementation.
2. Create and verify a backup.
3. Preserve the SQLite database and historical exports.
4. Never expose credentials or private configuration.
5. Run relevant tests and integrity checks after changes.
6. Record what changed and what was actually verified.

Do not delete diagnostic scripts or historical backups solely because of their filenames.

## 14. Future roadmap

Potential future work, subject to separate design and verification:

- More source adapters and controlled live validation.
- Improved news and job collection orchestration.
- Stronger export regression tests.
- Improved provenance and entity review workflows.
- Scheduler and transactional collection checkpoints.
- PostgreSQL migration with a data-preservation plan.
- Distributed queues, workers and scalable search infrastructure.
- Centralized monitoring and operational reporting.

These are future directions, not current implementation claims.

---

**The AI Signal — source-first, auditable and preservation-conscious AI ecosystem intelligence.**