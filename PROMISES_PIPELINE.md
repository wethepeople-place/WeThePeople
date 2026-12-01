# Promises Pipeline

## Current-state audit

The public API returned `{"total":0,"items":[]}` on 2026-12-02.

The repository currently has the display layer but not a production ingestion pipeline:

- `models/civic_models.py` defines `Promise` and `Milestone`.
- `routers/civic.py` exposes list/detail/create/update endpoints.
- `frontend/src/pages/PromiseDetailPage.tsx` renders a promise record.
- `frontend/src/pages/RepresentativeLookupPage.tsx` requests promises by `person_id`.
- `jobs/seed_promises.py` contains a small, hand-curated, one-time seed.
- No scheduler entry crawls sources, extracts candidate promises, verifies evidence, publishes approved records, or reconciles progress.

The seed file is not a pipeline. It is not scheduled, it contains no review queue, and it silently skips people whose `person_id` is absent from `tracked_members`.

## Production design

```mermaid
flowchart TD
    A[Official source registry] --> B[Fetch and archive documents]
    B --> C[Extract candidate commitments]
    C --> D[Identity, quote, source, and duplicate checks]
    D --> E[Human review queue]
    E -->|Approve| F[Published Promise plus evidence]
    E -->|Reject| G[Rejected candidate with reason]
    F --> H[Congress bills, actions, and votes]
    H --> I[Deterministic milestone reconciliation]
    I --> F
    F --> J[Representative and promise pages]
```

The pipeline must fail closed: an extraction model may propose a candidate, but it may never publish a promise or change its status without source evidence and deterministic validation.

## 1. Source registry

Create `promise_sources`:

| Field | Purpose |
| --- | --- |
| `id` | Primary key |
| `person_id` | Canonical `tracked_members.person_id` |
| `url` | Exact official source URL or feed |
| `source_type` | `official_office`, `campaign`, `speech`, `press_release` |
| `publisher` | Human-readable source name |
| `trust_tier` | `primary_official` or `primary_campaign` |
| `enabled` | Operational switch |
| `etag`, `last_modified` | Conditional-fetch state |
| `last_fetched_at`, `last_success_at` | Monitoring watermarks |
| `failure_count`, `last_error_code` | Bounded diagnostics without secrets |

Only manually approved domains may enter the registry. Do not crawl arbitrary URLs supplied by users or an extraction model.

Initial sources should cover all active members of Congress, beginning with the Maryland delegation used by ZIP `21136`.

## 2. Immutable source archive

Create `promise_documents`:

- `source_id`
- canonical URL and final URL
- publication date and fetch timestamp
- normalized title and text
- SHA-256 content hash
- HTTP provenance (`etag`, `last_modified`, status)
- parser version

Use `(source_id, content_hash)` as the idempotency key. Store the exact evidence document before extraction so every published promise remains auditable even if the web page later changes.

Fetch controls:

- allowlisted `https` domains only
- DNS/IP validation to prevent SSRF
- response-size and timeout limits
- content-type allowlist
- conditional requests using ETag/Last-Modified
- no API keys, tokens, or full response bodies in logs

## 3. Candidate extraction

Create `promise_candidates` as a staging table. A server-side OpenRouter call may convert a new document into strict JSON candidates, but must include:

```json
{
  "person_id": "andy_harris",
  "title": "Short normalized commitment",
  "verbatim_quote": "Exact supporting words from the archived document",
  "source_document_id": 123,
  "source_url": "https://official.example/...",
  "promise_date": "2026-11-01",
  "category": "immigration",
  "action_type": "introduce_bill",
  "target_date": null,
  "linked_bill_ids": [],
  "extraction_confidence": 0.91
}
```

The quote must be found byte-for-byte in the normalized source document. Reject candidates that merely describe a position, prediction, aspiration, or third-party claim. A promise requires a future-facing commitment by the identified person.

## 4. Validation and deduplication

Before a candidate reaches review:

1. Resolve `person_id` against an active tracked person.
2. Confirm the source belongs to that person's approved source registry.
3. Confirm the verbatim quote exists in the archived document.
4. Confirm the source date is present and plausible.
5. Normalize the action, object, category, and target date.
6. Compute `canonical_hash = sha256(person_id + normalized_action + normalized_object + target_date)`.
7. Reject exact duplicates; flag semantic near-duplicates for reviewer comparison.
8. Reject candidates below the configured extraction-confidence threshold.

Add a unique constraint for published promises on `(person_id, canonical_hash)`.

## 5. Human review queue

Add authenticated admin endpoints and a small review screen:

- `GET /ops/promises/candidates?status=pending_review`
- `POST /ops/promises/candidates/{id}/approve`
- `POST /ops/promises/candidates/{id}/reject`
- `POST /ops/promises/{id}/reconcile`

Approval must record reviewer, time, source quote, and any edits. Rejection must require a reason such as `not_a_commitment`, `wrong_person`, `weak_source`, `duplicate`, or `unsupported_quote`.

Community-created records may remain supported, but they should not appear as **sourced promises** until they pass the same review process.

## 6. Evidence-backed publication

Keep the existing `promises` table as the public record and add:

- `canonical_hash`
- `publication_status` (`draft`, `pending_review`, `published`, `rejected`)
- `source_publisher`
- `source_quote`
- `source_document_id`
- `reviewed_by`, `reviewed_at`
- `last_verified_at`
- `extraction_confidence`

Create `promise_evidence` for additional sources and later status evidence. The public API should return the primary source, quote, last verification time, evidence count, and linked bills/actions.

`GET /civic/promises` must default to `publication_status=published`.

## 7. Progress reconciliation

Do not let a language model assign `fulfilled` or `broken`.

Use existing Congress.gov bill, member-action, and vote data to create deterministic milestones:

| Promise action | Milestones |
| --- | --- |
| Introduce a bill | Bill introduced  committee action  chamber passage  enacted |
| Bring a bill to a vote | Scheduled/reported  floor vote occurred |
| Vote for/against a bill | Relevant roll call found  member position matched |
| Hold a hearing | Committee event published  event occurred |
| Block an action | Deadline/event passed  prohibited outcome did or did not occur |

Status rules:

- `pending`: no qualifying action yet.
- `in_progress`: at least one evidence-backed milestone achieved.
- `partially_fulfilled`: meaningful milestones achieved but the promised outcome is incomplete.
- `fulfilled`: terminal promised outcome achieved with evidence.
- `broken`: explicit contradictory action or a stated deadline passed without the promised outcome; reviewer confirmation required.
- `retired`: duplicate, superseded, irrelevant, or withdrawn, with reason.

Every status transition writes an evidence row and audit entry.

## 8. Scheduler integration

Add these jobs to `jobs/scheduler.py` and `utils/job_intervals.py`:

| Job | Cadence | Position |
| --- | --- | --- |
| `sync_promise_sources` | 24 hours | After member/source roster refresh |
| `extract_promise_candidates` | 24 hours | Immediately after source sync |
| `reconcile_promise_progress` | 6 hours | After `sync_congress_legislation`; also consumes daily votes/member actions |

Each job must be idempotent, bounded by a database lock/watermark, and included in `monitor_pipeline.py`. The scheduler should report counts for fetched, unchanged, extracted, staged, approved, rejected, reconciled, and failed items.

## 9. Cache and UI behavior

- Publish/update events invalidate any server-side promise-list cache for the affected `person_id`.
- Browser/CDN caching may use a short public TTL because published promises contain no visitor data.
- The representative page should show `No verified promises yet` when empty, not imply that the person made no promises.
- The `What happens next?` action should filter forecasts to the selected person and published promise when one exists.

## Rollout order

1. Add migrations for source, document, candidate, evidence, and audit fields.
2. Build the source registry and importer for Andy Harris, Angela Alsobrooks, and Chris Van Hollen.
3. Build archive + strict candidate extraction in dry-run mode.
4. Add the admin review queue; publish nothing automatically.
5. Approve an initial Maryland set and verify it on the ZIP `21136` page.
6. Add Congress-linked milestone reconciliation.
7. Expand source coverage to all active members of Congress.
8. Enable scheduled jobs and pipeline monitoring.

## Acceptance criteria

- Every displayed promise has a canonical person, primary source, exact quote, source date, reviewer, and verification timestamp.
- No model-generated candidate can publish itself or change a promise status.
- Re-running any job creates no duplicates.
- A changed or removed source does not erase archived evidence.
- Pipeline health reports freshness and review-backlog age.
- The three ZIP `21136` representatives show sourced promises when verified records exist, while genuinely empty records say `No verified promises yet`.

