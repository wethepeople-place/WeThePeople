# Performance and Data Freshness Launch Gate

**Owner priority set:** December 9, 2026  
**Status:** Active — next primary goal

## Outcome

Before creator outreach or launch marketing, WeThePeople must feel fast on mobile and desktop and must clearly distinguish current, delayed, stale, and unavailable data.

This goal is a launch gate, not cosmetic cleanup.

## 1. Measure before changing

- Record browser navigation timings for Feed, Agenda, Promise candidate, Find Your Rep, Politics Activity, company profiles, Jobs, Forecasts, and Profile.
- Record API p50/p95 response time, response size, cache status, and request count for those journeys.
- Identify duplicate requests, serial waterfalls, oversized payloads, blocking media, failed thumbnails, and long AI/tool calls.
- Establish one reproducible mobile-network test profile and retain the raw evidence.

## 2. Fast loads

- Set explicit performance budgets for first useful content and interaction.
- Prioritize visible content; defer below-fold media and nonessential requests.
- Eliminate repeated and unnecessary fetches without publicly caching authenticated data.
- Confirm every feed, agenda, and saved card has a valid thumbnail or an intentional fallback.
- Profile Find Your Rep and eliminate the long “Looking up representatives” failure path.
- Preserve zero-downtime Hetzner deployment and rollback behavior.

## 3. Current data

- Inventory every public dataset, source, importer, schedule, last successful run, and freshness expectation.
- Add or verify trustworthy `last updated` metadata based on source/import timestamps—not browser fetch time.
- Detect failed or stalled jobs, empty coverage, old timestamps, and partial sector/candidate coverage.
- Show a safe degraded or stale state instead of silently presenting old data as current.
- Verify Politics Activity, representatives, bills/votes, forecasts, promises, jobs, company data, and thumbnails against live production.

## Acceptance gate

- No critical user journey is blocked by a red/error page or an indefinite loader.
- Representative lookup returns accurate district-specific results or an honest, quick failure.
- Every visible media card has a thumbnail or intentional fallback.
- Performance and freshness checks run automatically and report actionable failures.
- Live production evidence is captured before this goal is marked complete.

## Security constraints carried forward

- Do not weaken the authenticated-response `private, no-store` policy to improve apparent speed.
- Do not remove or overwrite encrypted backups until a private, restore-tested replacement exists.
- Validate real visitor IP preservation through the Hetzner proxy before changing rate-limit architecture.
- Preserve admin-only promise/milestone mutations and discussion re-moderation.
- Keep Civic Guide tools read-only and separate user-generated text from trusted citations.

## Archived submissions

The following PRs were closed on December 9, 2026 because their branches had diverged and were 185–410 commits behind current `main`:

- #413 — ACT mobile hero crop
- #378 — TikTok inline feed playback
- #263 — mobile feed overflow
- #261 — forecast bill summary bullets
- #252 — TikTok thumbnails
- #239 — expanded Civic Guide reading
- #238 — TikTok agenda previews
- #235 — dual-source agenda trends
- #233 — issue navigation, representative loading, and forecast links
- #227 — Civic Guide technology profile links

Their branches were retained so no unique code was erased. Reuse only requirements that remain valid after inspecting current production and current `main`; do not merge the stale branches directly.
