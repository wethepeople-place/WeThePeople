# PoliticsGram launch performance gate

Date: 2026-12-19

Status: Required before creator outreach, store submission, or `politicsgram.com` DNS cutover

## Decision

Build and verify the product on the existing domain first. Rehearse the final stack on a candidate U.S. origin, prove it beats production, then move the domain last. A domain change is not a performance strategy.

The leading origin candidate is a **Hetzner Cloud Dedicated AMD instance in Ashburn, Virginia**, with PostgreSQL in the same location and private network. This is a candidate, not a purchase authorization. The earlier capacity record placed production in Helsinki. Confirm the active API origin, provider, region, and machine size in the current deployment inventory before labeling the control. Import-worker placement alone does not identify which server serves API traffic.

Do not select Render, DigitalOcean, AWS, or another provider from marketing claims. A challenger replaces the Ashburn candidate only if the same build, data snapshot, cache policy, and load profile produce lower U.S. p95/p99 latency with acceptable reliability, rollback, and cost.

## Fast-path architecture

| Traffic | Launch path | Rule |
|---|---|---|
| HTML, JavaScript, CSS, images | Cloudflare edge | Immutable hashed assets; compress; long edge/browser cache |
| Public feed reads | Cloudflare edge plus Ashburn API | Short `s-maxage` with `stale-while-revalidate`; never cache personalized output |
| Login, posts, comments, messages | Ashburn API | Private/no-store; connection-pooled database access |
| Database | PostgreSQL beside the API | Same provider location/private network; no cross-ocean query path |
| Creator video upload/playback | Cloudflare Stream | Browser/app uploads directly with resumable TUS; video bytes never traverse the VPS |
| Background imports and media work | Separate workers | Never compete with interactive API CPU, memory, or database connections |

iOS and Android use the same API and Stream edge. No separate slow mobile backend is introduced.

## Internal performance budget

The public Core Web Vitals pass line is not ambitious enough for the owner requirement. PoliticsGram uses these stricter internal targets at the 75th percentile, segmented by mobile and desktop:

| Measurement | Launch target | Hard failure |
|---|---:|---:|
| Mobile LCP | <= 2.0 s | > 2.5 s |
| INP | <= 150 ms | > 200 ms |
| CLS | <= 0.05 | > 0.10 |
| Cached static/HTML TTFB from U.S. probes | <= 150 ms | > 300 ms |
| Public feed API p95 under 20-user gate | <= 400 ms | > 500 ms |
| Other primary read APIs p95 | <= 500 ms | > 750 ms |
| Primary read APIs p99 | <= 1,000 ms | > 1,500 ms |
| Authenticated write API p95 in staging | <= 500 ms | > 1,000 ms |
| Database query p95 | <= 50 ms | > 100 ms |
| Application error rate | < 0.1% | >= 0.5% |

The feed must render useful text before external embeds load. Only one visible video may preload/play. Below-fold embeds, charts, Civic Guide, and nonessential panels must stay lazy.

## Candidate benchmark protocol

1. Capture a read-only control from current production.
2. Restore a sanitized/current database snapshot to the candidate without changing production.
3. Deploy the same commit and environment policy to the candidate.
4. Warm both origins identically, then run `tests/load/launch-gate.js` from the same U.S. runner at least three times.
5. Record p50, p95, p99, failure rate, throughput, CPU, memory, database connections, slow queries, cache status, and cold-start behavior.
6. Run a 50-user stress gate and recovery check only after the 20-user gate passes.
7. Keep production and rollback intact. No public DNS change occurs during benchmarking.

The candidate wins only when all three launch-gate runs pass and its median p95 improves on the production control by at least 20% without worse p99 or error rate.

### Evidence workflow

The manual `.github/workflows/launch-performance-gate.yml` workflow now runs the 20-user profile exactly three times and retains each raw k6 summary and log for 90 days. Operators must provide a target label, control/candidate classification, total monthly cost, and non-secret deployment and rollback evidence. The normalized report records:

- p50, p95, and p99 for overall requests, feed, health, database connectivity, dashboard, people, and search;
- failure rate, throughput, request count, target commit, concurrency, and all three k6 exit codes;
- the measured `SELECT 1` database round-trip exposed by `/health`;
- monthly cost plus deployment and rollback notes.

Run the control and candidate from the same verified U.S. probe location with the same benchmark revision. Enter the full API commit from each deployment record. The workflow checks the API's `/health` version before and after every run, retains only the version, and stores the benchmark Git SHA separately. Missing, unknown, or mismatched health versions fail the gate. Compare only equivalent deployments, cache policies and data snapshots. Download both `launch-gate-report.json` artifacts and apply the deterministic decision rule:

```bash
python scripts/performance/launch_gate_report.py compare \
  helsinki-control.json ashburn-candidate.json \
  --output hosting-decision.json
```

A passing comparison requires three passing runs for both targets, at least 20% candidate feed-p95 improvement, no feed-p99 or error-rate regression, candidate database p95 at or below 50 ms, and the same deployed commit. Cost, operational reliability, deployment, and rollback evidence remain owner-reviewed inputs; the script does not authorize a purchase or migration.

### Durable progress — 2026-12-19

Prepared the repeatable measurement machinery only. No candidate server or database was purchased, no live benchmark was launched, and production, DNS, mobile-store submissions, and public integrations were unchanged. The first real control run and any paid U.S. candidate remain approval-bound.

## Cutover order

1. Finish creator uploads and publishing API behind disabled flags.
2. Finish web, iOS, and Android behavior against the existing API.
3. Benchmark and choose the U.S. origin.
4. Rehearse database migration, rollback, observability, backups, and domain configuration.
5. Lower DNS TTL, freeze risky schema work, take the final backup, migrate, smoke test, and only then point `politicsgram.com`.
6. Keep `the legacy public domain` redirects and rollback available until error rate, latency, uploads, auth, and messaging are stable.

## Approval boundaries

Creating a paid server/database, changing production data, enabling creator uploads, submitting mobile apps, or changing public DNS requires owner approval after the exact cost and rollback plan are shown. Read-only measurement and code/test preparation do not.

## Official references checked

- Hetzner locations and Ashburn dedicated AMD availability: https://docs.hetzner.com/cloud/general/locations/
- Hetzner cloud server resource types: https://docs.hetzner.com/cloud/servers/overview/
- Cloudflare direct creator uploads: https://developers.cloudflare.com/stream/uploading-videos/direct-creator-uploads/
- Cloudflare cache behavior: https://developers.cloudflare.com/cache/get-started/
- Core Web Vitals thresholds: https://web.dev/articles/vitals

