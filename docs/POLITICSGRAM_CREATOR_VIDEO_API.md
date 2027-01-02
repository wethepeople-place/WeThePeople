# PoliticsGram creator video publishing API

Status: controlled production pilot. Direct Cloudflare Stream upload, processing, automated review,
publication, and signed playback passed live acceptance on December 15, 2026. Broad creator access,
partner rollout, and the permanent-domain move remain gated.

## Publishing paths

Creators can publish a video in either of two ways:

1. **Direct resumable upload** — the PoliticsGram web or mobile client requests a short-lived TUS
   capability, uploads directly to Cloudflare Stream, then submits the processed video for review.
2. **Remote import** — Postiz or another publishing tool sends PoliticsGram a temporary HTTPS media
   URL. Cloudflare copies it without routing the video bytes through the PoliticsGram API server.

Both paths require a verified creator, rights confirmation, a reviewed issue, processing success,
and signed playback. Submission enters a private pending-review state. The automated gate generates
a private Cloudflare speech transcript, samples representative private frames, and sends the creator
caption, generated transcript, and sampled frames to the configured OpenRouter moderation model.
Only an explicit safe decision publishes. Transcript generation in progress is retried by the minute
publisher. Missing, malformed, wrong-language, provider-failed, model-failed, ambiguous, or
cross-modal disagreement remains private for a different administrator. Creators cannot manually
approve their own videos.

The controlled pilot defaults to English speech through
`WTP_CREATOR_VIDEO_SPOKEN_LANGUAGE=en`. Non-English public access remains disabled until the
composer and publishing API collect and persist a supported per-upload spoken-language choice.
Complete-motion review is still not claimed by this gate.

## Authentication

Browser clients may use their PoliticsGram bearer session. External publishing tools should send:

```http
X-WTP-API-KEY: <creator API key>
```

Use least-privilege API keys:

- `creator:upload` — create, import, inspect, refresh, and cancel the creator's own videos.
- `creator:publish` — submit the creator's processed video to the moderation queue.

Never give Postiz an `admin` key.

## Versioned endpoints

Base path: `/v1/creator/videos`

| Method | Path | Scope | Purpose |
|---|---|---|---|
| `POST` | `/uploads` | `creator:upload` | Authorize a resumable TUS upload |
| `POST` | `/imports` | `creator:upload` | Import a temporary HTTPS media URL |
| `GET` | `/uploads` | `creator:upload` | List the creator's assets |
| `GET` | `/uploads/{id}` | `creator:upload` | Read processing/publication state |
| `POST` | `/uploads/{id}/refresh` | `creator:upload` | Refresh processing state |
| `POST` | `/uploads/{id}/submit` | `creator:publish` | Submit a ready video for review |
| `DELETE` | `/uploads/{id}` | `creator:upload` | Cancel an unpublished asset |

The existing unversioned endpoints remain temporarily available to current first-party clients.

## Remote import request

```json
{
  "client_upload_id": "postiz-job-opaque-0001",
  "media_url": "https://temporary-media-host.example/video.mp4?signature=...",
  "caption": "What this vote means for our community.",
  "issue_slug": "voting-elections",
  "rights_confirmed": true,
  "scheduled_for": "2026-12-16T14:00:00-05:00"
}
```

`client_upload_id` is the idempotency key. Retrying the same request returns the original asset;
reusing it for different media returns `409`. PoliticsGram stores only the source hostname and a
SHA-256 fingerprint, never the temporary media URL or its query token.

Remote URLs must use public HTTPS hosts. URLs containing embedded credentials, fragments, localhost,
or non-public IP addresses are rejected. Keep the source URL valid long enough for Cloudflare to
finish downloading it.

## Postiz adapter flow

1. Create one PoliticsGram API key with `creator:upload` and `creator:publish`.
2. After Postiz prepares its media, call `POST /v1/creator/videos/imports` with a stable Postiz job ID.
3. Poll the returned asset through `GET /v1/creator/videos/uploads/{id}` until `upload_status=ready`.
4. Call `POST /v1/creator/videos/uploads/{id}/submit`.
5. PoliticsGram runs the fail-closed automated gate. An explicit safe result publishes or schedules
   the video; uncertain or failed checks remain private for human review. The publication worker
   releases approved scheduled videos when due and recovers abandoned review claims.

## Native interruption recovery — prepared December 20, 2026

The iOS/Android upload composer now has a device-local recovery draft. When a creator selects a
video, the app copies it into its private Documents container and persists the user-scoped caption,
issue, rights confirmation, upload identifier, progress, expiry, and short-lived Cloudflare TUS
capability. It never stores video bytes in PoliticsGram's API or sends them through that server.

After suspension or process termination, the app restores the local file, re-checks the private asset
state through the API, verifies the capability has not expired, and lets the creator resume. The TUS
client performs HEAD against Cloudflare and continues PATCH requests from Cloudflare's confirmed
offset. The capability is not logged or placed in public evidence. Successful submission removes the
local draft and retry copy. Explicit discard first cancels the unpublished server asset, then removes
the local state so the creator is not blocked by an abandoned active upload.

This is interruption-safe recovery, not a claim that iOS or Android will keep JavaScript networking
running indefinitely while the app is backgrounded. The transfer may suspend; returning to the app
resumes without restarting completed chunks. A production device acceptance run must still cover
backgrounding, force-quit, network loss, capability expiry, low-storage failure, submit, and discard
on both platforms before store submission.

## Mobile draft account isolation

The iOS and Android composer resets its in-memory draft when the signed-in account changes.
Leaving the composer aborts its API requests, processing checks, and direct TUS transfer. The
saved draft stays with its original account and can resume from the confirmed Cloudflare offset.
Selecting a file requires a fresh rights confirmation.

Local transport checks use Node 24 and mocked requests. Run
`node --test mobile/tests/creator-upload-cancellation.test.mjs` from the repository root.

## Mobile transfer checkpoints

The mobile composer waits for local draft storage before requesting authorization and again
before sending video bytes to Cloudflare. The saved record includes the retry file, original
request ID, and, once issued, the upload ID and short-lived transfer capability. Local reads,
writes, and discard operations are ordered per account. The app rechecks the server and TUS
offset after reopening. A failed checkpoint stops the transfer and shows a retry message.

## Production activation checklist

- Keep the canonical migration graph current; creator-video imports entered at `canonical_creator_video_imports_025`.
- Configure Cloudflare Stream API token, webhook secret, account, and customer playback host.
- Point the Stream webhook at `/creator/videos/webhooks/cloudflare-stream`.
- Set approved playback origins for `politicsgram.com` and `www.politicsgram.com`.
- Direct upload, pending review, AI-safe publication, and signed playback passed live acceptance.
- Audio/transcript-aware review is implemented for the configured pilot language; verify it live with a safe owner-controlled test before expanding the pilot.
- Run a real remote import, scheduled release, cancellation, per-upload language support, and abuse-evasion test before broad access.
- Keep partner credentials least-privilege and revocable; keep the permanent-domain move on hold until all gates pass.
