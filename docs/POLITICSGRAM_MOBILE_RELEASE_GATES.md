# PoliticsGram mobile release gates

Status: **private implementation; no App Store or Google Play submission approved**.

## Durable progress — December 17, 2026

The Expo configuration is now domain-independent. API and public-web origins come from the private
build environment through `WTP_API_URL` and `WTP_PUBLIC_WEB_URL`. EAS builds, or any build with
`WTP_REQUIRE_REMOTE_ORIGINS=1`, fail before packaging when either origin is missing, is not HTTPS,
contains credentials, or includes a path, query, or fragment.

Local development retains explicit loopback defaults. No production origin, credential, provider
secret, store credential, or DNS value is committed to the repository.

Required CI now proves both the source contract and the evaluated Expo release configuration. It
checks that a release without private origins is rejected and that domain-neutral HTTPS test origins
are accepted.

## Current creator-video boundary

The mobile client uses the same creator-video backend lifecycle as the web client and sends TUS video
chunks directly to Cloudflare Stream. PR #764 remains the reviewed, unmerged compatibility fix for
Cloudflare's current direct-upload capability host. Native upload acceptance is not complete until
that change is merged with owner approval and exercised in signed-in private iOS and Android builds.

## Remaining mobile release gates

1. Verify authenticated session restore and refresh-token rotation in release builds.
2. Complete signed-in feed, signed playback, creator upload, processing, moderation, scheduling,
   cancellation, retry/resume, and failure-state acceptance on both platforms.
3. Add recording alongside file selection and ensure interrupted uploads resume safely after
   backgrounding or process restart without persisting provider capability URLs beyond their TTL.
4. Finish reporting, messaging, deep-link routing, and push-notification permission and delivery
   behavior.
5. Verify reduced-data protection and at most one visible muted autoplay.
6. Run private end-to-end tests with the configured PoliticsGram web and API origins.
7. Prepare store metadata, privacy declarations, screenshots, review credentials, and release notes.
8. Stop for owner approval before App Store or Google Play submission.

The mobile release must not be coupled to a hosting migration or the public DNS cutover.
