# Congress legislation synchronization

`jobs/sync_congress_legislation.py` synchronizes the current Congress from the
official Congress.gov v3 API into the local `bills`, `bill_actions`, and
`member_bills_groundtruth` tables.

It retrieves the complete bill index and, for every new or changed bill:

- bill detail and introduction date;
- complete action history and a transparent lifecycle classification;
- sponsor and active cosponsor Bioguide links;
- official CRS summaries;
- CRS legislative subjects and policy area; and
- the latest official text URL.

Each completed bill stores the Congress.gov update timestamp, retrieval
timestamp, endpoint, completeness flags, and a SHA-256 hash of the normalized
source responses in `metadata_json.congress_sync`. API keys are never written to
the database, logs, or reports.

## Restart and failure behavior

The complete bill index is ordered by most recently updated. Unchanged bills
cost no detail requests. Each bill commits atomically, so a failed bill leaves
no partial timeline or sponsorship replacement. Every run stops cleanly after
750 new/changed bill attempts or 45 minutes, whichever comes first. Those
defaults cannot be raised above 1,000 bills or 60 minutes. The request, bill,
or time budget produces a successful `checkpoint` run; the next run rescans
the index, skips completed unchanged bills, and continues the backlog.
Individual source or validation failures produce a non-zero `partial` run and
are listed in the JSON report.

## Staging rehearsal

Use a database whose filename includes `staging`, then start with a bounded
sample:

```powershell
$env:WTP_DB_URL='sqlite:///runtime_data/congress-legislation-staging.db'
$env:CONGRESS_API_KEY='<stored secret>'
python jobs/sync_congress_legislation.py --congress 119 --max-bills 25 --max-requests 200
```

Run the same command again. A healthy idempotency check reports every sampled
bill as `unchanged` and normally uses one index request.

## Production gate

The scheduler entry is inert in staging and production unless
`WTP_ENABLE_CONGRESS_LEGISLATION_SYNC=1`. Enabling that flag, running the first
full synchronization, migrating existing production bill rows, and deploying
the related API/UI changes require separate production approval plus a verified
database backup and rollback image.

The initial backfill is expected to checkpoint in small, restartable batches.
The six-hour schedule prioritizes recently changed bills and safely completes
the backlog over repeated runs. Steady-state runs only enrich bills whose
Congress.gov `updateDate` changed. `--max-bills` remains a bounded staging
sample control; production batching uses `--max-detail-bills` so unchanged
bills do not consume the per-run record allowance or prevent forward progress.

Unless `--congress` or `WTP_CURRENT_CONGRESS` explicitly overrides it, the job
calculates the Congress in session and changes over on January 3 of each
odd-numbered year. January 1-2 remain assigned to the outgoing Congress.

## Production monitoring

`jobs/check_congress_legislation_sync.py` reads the database-backed
`pipeline_runs` manifest and exits non-zero when the latest run failed, is
partial, never ran, or is more than eight hours old. The scheduled GitHub
Actions monitor runs every six hours and also requires the production systemd
timer to be both enabled and active. A failed monitor creates a visible failed
workflow notification without exposing API keys or database credentials.


