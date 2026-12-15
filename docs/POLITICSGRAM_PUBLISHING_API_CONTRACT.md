# PoliticsGram Publishing API contract slice

Date: 2026-12-14

Status: private contract proposal; implementation and partner credentials are intentionally not active

## Durable progress — 2026-12-15

The disabled persistence foundation is now implemented for partner approvals,
OAuth clients, idempotency records, webhook subscriptions, and bounded webhook
deliveries. Every client and subscription defaults to disabled. The schema stores
hashed client secrets, hashed idempotency keys, payload hashes, and signing-key
versions; it never stores raw credentials, raw idempotency keys, webhook signing
secrets, or webhook payloads.

No partner credentials have been issued and no Publishing API route is enabled.

## Completed in this slice

- Domain-independent OpenAPI 3.1 contract under the relative `/publishing/v1` server path.
- Approved-partner OAuth model with authorization-code and client-credentials grants.
- Required idempotency keys for every mutation and optimistic concurrency for edits.
- Direct resumable Cloudflare Stream upload authorization; video bytes cannot be sent in an API request.
- Upload processing/failure status, post draft/review/scheduling/edit/cancel status, captions, thumbnail selection, and rights confirmation.
- Signed, deduplicated webhook envelope and subscription lifecycle.
- Explicit rate-limit and retry headers plus stable problem responses.
- A private `postiz` compatibility marker without publishing an integration against any domain.

## Verification

`pytest -q tests/test_politicsgram_publishing_openapi_contract.py`

The contract test rejects either product domain in the server contract, duplicate operation IDs, missing lifecycle endpoints, mutations without idempotency, upload bodies that could accept video bytes, and unsigned/incomplete webhook coverage.

## Next implementation slice

1. Implement token issuance with PKCE for authorization-code grants and hashed client secrets for approved partners.
2. Adapt the existing creator-video service to the contract without duplicating video lifecycle state.
3. Implement webhook signing, bounded retries, dead-letter visibility, and replay controls.
4. Generate and test a Postiz provider against a private staging origin only.

Do not issue partner credentials, enable public routes, publish the Postiz provider, or point documentation at a public domain without owner approval and a passing private end-to-end test.
