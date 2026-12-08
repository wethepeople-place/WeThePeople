# Promise backfill production runbook

Snapshot: 2026-12-08

## Current accounting

- Roster: 539 candidates.
- Candidates with active published records at the snapshot: 25.
- Completed test research: 10 candidates.
- Test candidates awaiting first publication: 8.
- Existing candidates with source upgrades held for review: Nancy Pelosi and Andy Harris.
- Genuinely unresearched after this test: 506.
- Production queue: 26 batches of up to 20 candidates.

## Publication rules

1. Publish only forward-looking campaign promises, office commitments, or policy positions with a direct source.
2. Exclude retrospective accomplishments.
3. Store detailed subcommitments as milestones, not duplicate parent promises.
4. A verified source publication date may populate `promise_date`; approximate and unverified dates remain null.
5. Never overwrite a user-created promise.
6. Existing-record expansions require a separate editorial change and are not applied automatically.
7. A candidate is complete only when records are published or research explicitly concludes that no publishable source exists.

## Queue states

- `complete_existing / published`: already had active promise rows.
- `complete / reviewed_pending_publish`: researched in the test and normalized for publication.
- `complete / published_existing_source_upgrade_held`: already published; proposed source change is held.
- `queued / no_records`: assigned to one of the 20-candidate production batches.
- Future terminal state: `research_complete_no_publishable_source`.

## Taxonomy

Categories are lowercase snake-case identifiers. This batch preserves distinct
topics such as `ethics`, `tribal_sovereignty`, `crypto`, and `space`
instead of silently forcing them into unrelated categories. The validation job
rejects spaces and undocumented values inside the batch.

## Next execution

Run production batches in queue order. Each research export must pass the same
normalization, retrospective exclusion, parent/milestone grouping, source-date,
duplicate, and source-upgrade checks before its publication workflow is enabled.
