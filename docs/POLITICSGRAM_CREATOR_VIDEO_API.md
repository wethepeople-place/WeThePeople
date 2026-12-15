# PoliticsGram creator video publishing API

Status: pre-launch, feature-gated. The API remains disabled until Cloudflare Stream credentials,
the database migrations, the webhook, and production acceptance checks are complete.

## Publishing paths

Creators can publish a video in either of two ways:

1. **Direct resumable upload** — the PoliticsGram web or mobile client requests a short-lived TUS
   capability, uploads directly to Cloudflare Stream, then submits the processed video for review.
2. **Remote import** — Postiz or another publishing tool sends PoliticsGram a temporary HTTPS media
   URL. Cloudflare copies it without routing the video bytes through the PoliticsGram API server.

Both paths require a verified creator, rights confirmation, a reviewed issue, processing success,
human moderation, and signed playback. A remote import never bypasses moderation.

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
5. PoliticsGram moderators approve or reject it. If `scheduled_for` is in the future, approval sets
   the state to `scheduled`; the publication worker releases it when due.

## Production activation checklist

- Apply Alembic through `canonical_creator_video_imports_025`.
- Configure Cloudflare Stream API token, webhook secret, account, and customer playback host.
- Point the Stream webhook at `/creator/videos/webhooks/cloudflare-stream`.
- Set approved playback origins for `politicsgram.com` and `www.politicsgram.com`.
- Run direct upload, remote import, moderation, scheduled release, playback, cancellation, and abuse tests.
- Enable `WTP_CREATOR_VIDEO_UPLOADS_ENABLED=1` only after acceptance passes.
