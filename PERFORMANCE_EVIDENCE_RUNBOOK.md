# Performance evidence runbook

This runbook completes the measurement side of Gate A without changing infrastructure or exposing credentials.

## Host sample

Run one 15-minute capture during a known slow-feed window and a second capture while exactly one importer runs:

```bash
python scripts/collect_host_telemetry.py \
  --interval 15 \
  --duration 900 \
  --disk-path / \
  --database /path/to/wethepeople.db \
  --docker > host-telemetry.jsonl
```

The collector emits load, CPU, iowait, memory/swap, filesystem capacity, block-device throughput/busy time, SQLite/WAL/SHM sizes, and sanitized per-container CPU/memory. It never reads environments, command lines, network connections, Docker configuration, or database contents. Container names are omitted.

Store the output in the restricted operations evidence location, not in Git. Record the UTC start/end time and whether an importer was running separately.

The repository's manually dispatched **Inspect production backend** workflow can perform the same bounded capture without exposing SSH credentials. Run it from the Gate A revision with `capture_host_telemetry=true` and set `capture_label` to `slow-feed` or `importer`. It discovers the active blue/green `wtp-api-release-*` container, streams this collector to the host, and uploads the JSONL plus UTC metadata as a restricted GitHub Actions artifact retained for seven days. Download the artifact into the restricted operations evidence location before it expires; do not commit it.

## Request/query sample

For the same UTC windows, retain sanitized application logs for these routes:

- `GET /discussions`
- `GET /feed/government`
- `GET /videos`

The request-complete records now include `query_count`, cumulative `db_time_ms`, and the five SQL fingerprints with the greatest cumulative time. Each fingerprint entry includes count, total, p95, and maximum duration. Responses include a `Server-Timing` DB duration and query-count description. Fingerprints contain no SQL literal values or bound parameters.

Summarize p50/p95/p99 origin duration, request count, query count, and cumulative DB time by route. Also count SQLite busy/locked events and their observed wait duration. Do not copy raw authorization headers, cookies, query-string secrets, SQL parameters, process environments, or command arguments into the evidence.

## Query-plan gate for indexes

Do not add a feed index based only on table size or intuition. Capture these before/after artifacts in disposable staging using representative cardinality:

1. SQLite `EXPLAIN QUERY PLAN` for the discussion and government list queries, with filter values removed from the saved artifact.
2. PostgreSQL `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` for the same query shapes after `ANALYZE`.
3. Row estimates versus actual rows, scan type, sort method/memory, shared-buffer hits/reads, planning time, and execution time.
4. The proposed index DDL, index size, write-cost rationale, and the post-index plan.
5. A rollback statement and proof that the application tests pass with and without the candidate index.

Candidate shapes to evaluate—not pre-approved DDL—are the published discussion ordering/filter and the all-government publish-state/type/order query. An index should be merged only if the representative PostgreSQL plan shows a material improvement without duplicating an existing index.

## Gate A evidence checklist

- Focused API tests pass, including constant/page-bounded query-count assertions.
- A production frontend build passes and the affected feed tests pass.
- Slow-window and importer-window host captures exist outside Git.
- Route p50/p95/p99 and query-count/DB-time summaries are recorded.
- SQLite and PostgreSQL plan artifacts justify any proposed indexes.
- No migration, DNS, paid-resource, scheduler, or creator-publishing change is included.
