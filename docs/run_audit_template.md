# The AI Signal — Run Audit Checklist

Use one copy per collection/export run. Record evidence rather than assuming
that a configured feature or endpoint worked.

## Run metadata

- Run ID:
- UTC start time:
- UTC end time:
- Operator:
- Project version / commit: Not available until Git is initialized.
- Python version:
- Database path:
- Database size before:
- Database size after:
- Was the database modified intentionally? Yes / No
- Backup reference, if applicable:

## Source-level collection results

For every source, record:

| Source | Endpoint | Fetch status | Fetched | Parsed | Valid | Recent | Relevant | Inserted | Duplicates | Excluded | Errors |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fill per source | | | | | | | | | | | |

- [ ] Record exact source endpoint and access method.
- [ ] Review source terms, attribution and robots requirements.
- [ ] Distinguish configured endpoints from successful live fetches.
- [ ] Record failed sources and reasons.
- [ ] Do not expose API keys, tokens, passwords or credentials.

## Research-paper checks

- [ ] Confirm paper identifiers and canonical URLs.
- [ ] Check duplicate paper records.
- [ ] Verify GitHub association where a repository URL exists.
- [ ] Record GitHub API metric status and observation time.
- [ ] Treat unavailable metrics as unavailable, not zero.

## Startup and product checks

- [ ] Count records by source and record type.
- [ ] Check normalized unique names and URLs separately.
- [ ] Identify missing required fields.
- [ ] Check malformed or non-HTTP(S) URLs.
- [ ] Do not pad datasets with synthetic records.

## News and jobs checks

- [ ] Validate publication timestamps and timezone handling.
- [ ] Confirm strict last-24-hour boundaries.
- [ ] Inspect relevance decisions and exclusions.
- [ ] Confirm news exports contain only explicitly relevant records.
- [ ] Confirm job relevance is based on role evidence, not employer name alone.
- [ ] Compare collection counts with stored database counts.

## LLM checks

- [ ] Record whether LLM review was enabled.
- [ ] Record configured provider order without printing credentials.
- [ ] Verify provider/model and attempt metadata where available.
- [ ] Test bounded retry behavior and Retry-After handling.
- [ ] Test HTTP 413 adaptive splitting.
- [ ] Verify malformed or conflicting responses fail safely.
- [ ] Verify privacy quarantine does not expose raw article text or secrets.
- [ ] Clearly distinguish mocked tests from live provider validation.

## Entity-resolution checks

- [ ] Count exact, fuzzy, ambiguous and unmatched outcomes.
- [ ] Review every fuzzy mapping requiring approval.
- [ ] Confirm ambiguous/unmatched mappings were not persisted as confirmed.
- [ ] Inspect entity mapping log and confidence values.
- [ ] Confirm existing records were not modified by mapping review.

## Export verification

- [ ] Record export timestamp and output paths.
- [ ] Verify all expected CSV files exist.
- [ ] Open the Excel workbook.
- [ ] Verify these six worksheet names:
  - [ ] Startups
  - [ ] Products
  - [ ] Research Papers
  - [ ] Jobs
  - [ ] News
  - [ ] Entity Mapping Log
- [ ] Record worksheet row counts.
- [ ] Compare exported counts with database counts and explain filters.
- [ ] Verify source URLs and representative records.
- [ ] Do not claim Google Sheets publishing unless the actual sheet and tabs
      have been independently verified.

## Database integrity and preservation

- [ ] Record record counts by type and source.
- [ ] Check duplicate canonical URLs and content hashes.
- [ ] Check missing fields and malformed timestamps.
- [ ] Run SQLite integrity check in read-only mode where possible.
- [ ] Record database size and modification time before and after.
- [ ] Never reset or delete records as an audit shortcut.

## Final sign-off

- [ ] All failures and limitations are documented.
- [ ] Tests are identified as collected, executed or live-tested accurately.
- [ ] No credentials or private information appear in reports.
- [ ] Export and source evidence is retained.
- [ ] Any publication or submission has explicit approval.
- [ ] Google Form submission has not occurred without explicit permission.

Final status: PASS / PASS WITH LIMITATIONS / FAIL

Reviewer notes:
