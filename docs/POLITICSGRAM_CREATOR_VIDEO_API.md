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

## Web recovery

The open composer keeps the same upload ID when retrying the same file and metadata. It resumes
the direct transfer from the Cloudflare TUS offset while the tab holds the capability. When the
server already reports processing or ready, the composer continues from that stage without sending
the video again. An upload already in review, scheduled, or published is treated as submitted.
Selecting another file starts a new upload and requires fresh rights confirmation. Recovery after
closing the composer or browser is a separate acceptance item.

## Web private draft flow

The enabled web composer offers **Save private draft** after rights confirmation. The file transfers
directly to Cloudflare and finishes processing without a moderation submission. **Video drafts**
loads the signed-in creator’s processing and ready uploads by ID, so a creator can reopen the composer
and submit a ready draft without the source file. Initial authorization, expiry, and in-progress
transfer recovery continue to use the existing TUS flow.

## Production activation checklist

- Keep the canonical migration graph current; creator-video imports entered at `canonical_creator_video_imports_025`.
- Configure Cloudflare Stream API token, webhook secret, account, and customer playback host.
- Point the Stream webhook at `/creator/videos/webhooks/cloudflare-stream`.
- Set approved playback origins for `politicsgram.com` and `www.politicsgram.com`.
- Direct upload, pending review, AI-safe publication, and signed playback passed live acceptance.
- Audio/transcript-aware review is implemented for the configured pilot language; verify it live with a safe owner-controlled test before expanding the pilot.
- Run a real remote import, scheduled release, cancellation, per-upload language support, and abuse-evasion test before broad access.
- Keep partner credentials least-privilege and revocable; keep the permanent-domain move on hold until all gates pass.
