# PoliticsGram private Publishing API contract

Status: **private pilot; domain-independent; broad partner release disabled**.

This contract replaces the stale draft design in PR #705 with the creator-video lifecycle that
actually passed production acceptance. It deliberately describes relative API paths, so moving the
public website from WeThePeople to PoliticsGram does not require changing partner integrations.

## Proven baseline

The live private pilot supports:

- direct resumable TUS uploads to Cloudflare Stream without proxying video bytes through the API;
- remote HTTPS imports for Postiz-style tools;
- creator-scoped idempotency through `client_upload_id`;
- verified ownership, reviewed civic topics, rights confirmation, duration and capacity limits;
- private `pending_review` state before publication;
- fail-closed caption plus representative-frame AI review;
- human review when the model, provider, evidence, topic, or capacity is uncertain;
- scheduled publication and short-lived signed playback;
- revocable API keys restricted to `creator:upload` and `creator:publish`.

The direct-upload path passed live upload, processing, pending-review, explicit-safe publication,
and signed-playback acceptance on December 15, 2026. The remote-import path is implemented but must
still pass a real Postiz-style production acceptance test.

The pilot safety gate does **not** claim to understand the complete motion sequence or audio track.
Broad creator access and the permanent-domain move remain blocked until audio/transcript review,
abuse-evasion testing, and remote-import acceptance pass.

## Canonical private flow

1. The creator or approved private tool creates a direct upload or remote import with a stable
   `client_upload_id`.
2. Video bytes travel directly to Cloudflare Stream.
3. The client reads or refreshes processing status until the asset is ready.
4. Submission moves the asset to private `pending_review`.
5. An explicit safe automated decision publishes immediately or schedules release.
6. Uncertain or failed decisions stay private for a different administrator.
7. Creators cannot manually approve their own videos.

The machine-readable contract is `docs/publishing-api/openapi.json`.

## Authentication

The private pilot uses the existing high-entropy, hashed, revocable API-key system:

```http
X-WTP-API-KEY: <creator key>
```

Only these scopes are permitted for a publishing integration:

- `creator:upload` — create, import, list, inspect, refresh, and cancel owned assets;
- `creator:publish` — edit an owned ready draft and submit it to moderation.

Never issue an `admin` key to Postiz or another creator tool. The current private adapter remains
creator-bound; it does not impersonate unrelated accounts.

## Idempotency and sensitive inputs

`client_upload_id` is the creator-scoped idempotency key. An exact retry returns the original asset;
conflicting reuse returns `409`.

Short-lived Cloudflare TUS capability URLs are returned only when needed and are never persisted.
Remote import URLs are forwarded directly to Cloudflare; only the source hostname and a SHA-256
fingerprint are retained. Query tokens and full URLs must never enter logs, idempotency response
bodies, audit details, or webhook payloads.

## Ready-draft edits

`PATCH /v1/creator/videos/uploads/{upload_id}` accepts a new caption, a timezone-aware future
publication time, or both. Pass `"scheduled_for": null` to clear a schedule. The caller needs
`creator:publish` and must own the ready draft. Edits are rate-limited separately from import and
upload authorization. Submission and cancellation close editing.

Keep the returned upload ID for status checks and edits. After changing saved metadata, replaying
the original create request can return `409` because the existing draft now has different metadata.
Recover through the status and draft routes rather than authorizing a replacement upload.

## What is preserved from PR #705

PR #705 correctly established these long-term requirements:

- a domain-independent contract;
- approved partners rather than unrestricted integrations;
- scoped credentials and stable errors;
- retry-safe mutations;
- signed outbound status webhooks;
- OAuth authorization-code plus PKCE when outside partners need delegated account access.

Those requirements remain valid, but the old branch must not be merged. Its migration conflicts with
the production chain, its API shape duplicates the working creator API, its generic idempotency
response body could persist upload capability URLs, and its webhook-delivery rows cannot reconstruct
a retry payload.

## Staged partner roadmap

### Stage A — private Postiz adapter

Use the proven `/v1/creator/videos` lifecycle with one creator-bound, expiring, revocable key.
Complete one real remote import, pending-review, safe publication, signed-playback, cancellation, and
key-revocation test.

### Stage B — approved-partner governance

Add a partner registry and bind existing API-key records to approved partners. Default every partner
and binding to pending/disabled. Do not introduce a second media lifecycle or a second creator-key
store.

### Stage C — signed outbound webhooks

Add minimal redacted event envelopes for processing, ready, failed, pending-review, scheduled,
published, rejected, and cancelled transitions. Persist either the exact non-secret retry payload or
a durable canonical event reference; a payload hash alone is not sufficient. Validate callback URLs
against SSRF and redirect abuse before activation.

### Stage D — OAuth only when required

Add authorization-code plus PKCE for delegated creator authorization and client credentials only for
strictly service-owned operations. Store hashed client secrets and refresh-token material using the
platform secret-management boundary. OAuth routes stay absent until a real approved partner requires
them.

## Release gates

The following remain mandatory before broad partner access or the permanent-domain move:

1. Real Postiz-style remote import passes end to end.
2. Audio/transcript and representative-frame safety checks both pass or fail closed.
3. Scheduled release, cancellation, replay/idempotency, provider outage, model outage, and abuse
   cases pass.
4. Temporary integration credentials are revoked after acceptance.
5. Current production health, migration head, worker status, and signed playback are rechecked.
