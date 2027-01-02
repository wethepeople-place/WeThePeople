# PoliticsGram provider for Postiz — private pilot bundle

This is an **unpublished, configuration-only integration bundle** for Postiz. It is pinned to
`gitroomhq/postiz-app` commit `88553bf54858e9281c8f9704cc2180f5e878e4ba`, verified on
December 22, 2026. Nothing in this directory registers a provider, activates credentials, calls a
production service, or selects a public domain.

The bundle is also pinned to the PoliticsGram OpenAPI contract at WeThePeople commit
`51485b3f0f349ef9cb69bd59ebffb34ec6e37b8b` (`docs/publishing-api/openapi.json`). Re-compare
both pins before applying it after either repository moves.

## What this slice implements

- Exactly one video per Postiz post; images, mixed media, and comment-thread media fail clearly.
- An explicit per-post rights confirmation and required PoliticsGram issue slug.
- Optional PoliticsGram `scheduled_for` metadata.
- Creator-bound API-key authentication for the current private-pilot contract.
- `POST /v1/creator/videos/imports` with a stable `postiz:<post-id>` idempotency key.
- Direct Cloudflare remote import: the temporary Postiz media URL is sent to PoliticsGram so
  Cloudflare fetches it. PoliticsGram does not proxy the video bytes.
- Pending processing, moderation, scheduled, published, rejected, cancelled, and provider-failure
  states through Postiz's `postPending` / `checkPostStatus` / `finalizePost` workflow.
- Small workflow state containing upload and post identifiers only. The request transport rejects
  redirects and keeps API keys, signed media URLs, and raw bodies out of workflow errors.
- A read-before-submit retry guard, so an unknown submit outcome cannot duplicate publication.
- A configured HTTPS API origin and published-post URL template; there is no domain default.

## Applying to a private Postiz fork

1. Confirm the fork still matches the pinned upstream commit or re-run the interface comparison.
2. Copy the three files according to `POSTIZ_PATCH_MANIFEST.json`.
3. Apply the three explicit registry edits in the manifest.
4. Keep the provider hidden until private acceptance passes.
5. Configure an HTTPS API origin, an approved creator API key, and an HTTPS post URL template that
   contains `{upload_id}`. Store these only in Postiz's encrypted integration storage.
6. Run a real private acceptance matrix: import, interrupted/provider retry, processing, moderation
   allow/reject, schedule, publication, cancellation, expired media URL, rate limit, and outage.

When `scheduledFor` is used, schedule the Postiz job near the same time or first verify that the
Postiz pending-workflow polling horizon covers the requested delay. A long future PoliticsGram
schedule should not be left inside a short-lived Postiz workflow.

The current creator API key is deliberately a private Stage A bridge. OAuth, approved-partner
credentials, signed webhooks, edit/cancel post operations, and general partner activation remain
gated by the later Publishing API stages. This provider must not be publicly released until those
stages and their security review are complete.

## Local verification

Run `node --test integrations/postiz-politicsgram/tests/provider.test.mjs` with Node 24.
The tests execute the adapter with stubbed Postiz imports and HTTP responses.

## Known acceptance items

- Verify the final public post route before setting `postUrlTemplate`.
- Verify the remote import path with a short-lived Postiz media URL and ensure its lifetime covers
  Cloudflare's initial fetch.
- Confirm Postiz's worker can reach only the approved API origin and that request logs redact
  `X-WTP-API-KEY`.
- Exercise the 429/5xx retry budget and confirm a permanent 4xx becomes a clear failed post.
- Keep thumbnail support disabled in this provider until the Publishing API exposes a partner-safe
  thumbnail endpoint. Captions use the Postiz message and are limited to 5,000 characters.

No paid service, production mutation, public integration listing, app-store submission, or domain
cutover is part of this bundle.
