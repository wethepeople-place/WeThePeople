# Legislative activity synchronization

The Activity page reads durable `BillAction` and `Vote` rows. Reloading the
page never contacts congressional providers directly. Three isolated systemd
timers keep those rows current without enabling the broad application
scheduler:

- `wtp-congress-legislation-sync.timer` - Congress.gov bill actions every six hours;
- `wtp-house-votes-sync.timer` - House roll calls daily; and
- `wtp-senate-votes-sync.timer` - Senate roll calls daily.

All three services acquire `/opt/wethepeople/data/.legislative-activity-sync.lock`
before entering the API container. This preserves SQLite's single-writer model
and prevents a delayed importer from overlapping the next one.

## Production rollout

Before installing or starting a timer:

1. Verify the exact deployed commit, container health, restart count, free disk
   space, and SQLite integrity.
2. Create and verify a transaction-consistent SQLite backup outside the live
   database path.
3. Copy the six unit files from `deploy/` to `/etc/systemd/system/`, run
   `systemctl daemon-reload`, and inspect each unit with `systemd-analyze verify`.
4. Start each service once, one at a time. Confirm a successful `pipeline_runs`
   record and reconcile the newest stored roll/action against the official
   source before enabling its timer.
5. Enable the timers only after all three canaries pass. Do not enable
   `wethepeople-scheduler.service` as part of this rollout.

The public freshness panel reads the latest matching `pipeline_runs` record.
`success` and Congress `checkpoint` runs are healthy; failed or partial runs
are failures; a successful source becomes overdue after two missed intervals.

## Catch-up verification

After the canaries, verify:

- House and Senate maximum roll numbers and vote dates;
- newest `bill_actions.action_date`;
- zero duplicate `(congress, chamber, session, roll_number)` records;
- SQLite `PRAGMA integrity_check` returns `ok`; and
- `/activity/recent` reports non-`UNKNOWN` source states and the expected newest
  events.

If a canary fails, leave its timer disabled, keep the pre-rollout backup, and
review `journalctl -u <service>` plus the latest `pipeline_runs` error before
retrying.

