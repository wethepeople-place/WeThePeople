"""Fail-closed automated safety review for processed creator videos.

The reviewer samples private Cloudflare thumbnails and sends only the caption and
sampled images to the configured moderation model. An explicit allow decision
can publish; outages, malformed responses, and uncertain results remain private
for human review.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import requests

from models.creator_video_models import CreatorVideoUpload
from models.database import SessionLocal
from services.cloudflare_stream import CloudflareStreamClient
from services.creator_video_publication import as_utc, publish_creator_video
from utils.secrets import get_secret


logger = logging.getLogger(__name__)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_FRAME_BYTES = 1_500_000
MAX_FRAMES = 5
STALE_REVIEW_MINUTES = 10

_SYSTEM_PROMPT = """You are the automated safety reviewer for a civic community video.
Review the supplied caption and representative private video frames.
Return JSON only: {"action":"allow"|"review","reason":"short reason"}.

Allow political opinions, criticism of officials, disagreement, satire, ordinary
profanity, relationship humor, and non-graphic newsworthy material. Return
"review" for threats or encouragement of violence, targeted harassment, hate
directed at protected classes, sexual exploitation or nudity involving minors,
non-consensual intimate content, graphic gore, exposed highly sensitive personal
data, obvious malicious spam/scams, or when the sampled evidence is too
ambiguous to make a confident safety decision. Only "allow" can publish."""


@dataclass(frozen=True)
class _ReviewSnapshot:
    provider_uid: str
    duration_seconds: float | None
    caption: str
    issue_slug: str


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _playback_host() -> str:
    host = os.getenv("CLOUDFLARE_STREAM_CUSTOMER_HOST", "").strip().lower()
    if not re.fullmatch(r"customer-[a-z0-9]+\.cloudflarestream\.com", host):
        raise RuntimeError("invalid_cloudflare_playback_host")
    return host


def _sample_times(duration_seconds: float | None) -> list[float]:
    duration = max(1.0, float(duration_seconds or 1.0))
    candidates = (0.5, duration * 0.25, duration * 0.5, duration * 0.75, max(0.5, duration - 0.5))
    result: list[float] = []
    for value in candidates:
        rounded = round(min(max(0.0, value), max(0.0, duration - 0.1)), 1)
        if rounded not in result:
            result.append(rounded)
    return result[:MAX_FRAMES]


def _collect_review_frames(provider_uid: str, duration_seconds: float | None) -> list[bytes]:
    if not provider_uid:
        raise RuntimeError("creator_video_provider_uid_missing")
    provider = CloudflareStreamClient.from_environment()
    playback = provider.create_playback_token(provider_uid, expires_in_seconds=300)
    base = f"https://{_playback_host()}/{playback.token}/thumbnails/thumbnail.jpg"
    frames: list[bytes] = []
    for position in _sample_times(duration_seconds):
        response = requests.get(
            base,
            params={"time": f"{position:.1f}s", "height": "360", "fit": "clip"},
            timeout=(3, 15),
        )
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
        if content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise RuntimeError("creator_video_thumbnail_invalid_type")
        if len(response.content) < 100 or len(response.content) > MAX_FRAME_BYTES:
            raise RuntimeError("creator_video_thumbnail_invalid_size")
        frames.append(response.content)
    if not frames:
        raise RuntimeError("creator_video_thumbnails_unavailable")
    return frames


def _safe_reason(value: object) -> str:
    if not isinstance(value, str):
        return "Automated review requested a human decision."
    return re.sub(r"\s+", " ", value).strip()[:300] or "Automated review requested a human decision."


def _ai_decision(
    *, caption: str, issue_slug: str, duration_seconds: float | None, frames: list[bytes]
) -> tuple[Literal["allow", "review"], str]:
    api_key = get_secret("OPENROUTER_API_KEY", required=True)
    content: list[dict] = [{
        "type": "text",
        "text": (
            f"Caption: {caption or '[No caption]'}\n"
            f"Civic topic: {issue_slug}\n"
            f"Duration: {duration_seconds or 'unknown'} seconds\n"
            f"Frames sampled: {len(frames)}"
        ),
    }]
    for frame in frames[:MAX_FRAMES]:
        encoded = base64.b64encode(frame).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})

    response = requests.post(
        OPENROUTER_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.getenv("WTP_PUBLIC_APP_URL", "https://wethepeople.place"),
            "X-Title": "PoliticsGram Creator Video Safety Review",
        },
        json={
            "model": os.getenv("WTP_VIDEO_MODERATION_MODEL", os.getenv("WTP_MODERATION_MODEL", "openai/gpt-4o-mini")),
            "temperature": 0,
            "max_tokens": 160,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
        },
        timeout=(5, 35),
    )
    response.raise_for_status()
    payload = json.loads(response.json()["choices"][0]["message"]["content"])
    action = payload.get("action")
    if action not in {"allow", "review"}:
        raise ValueError("creator_video_moderation_invalid_decision")
    return action, _safe_reason(payload.get("reason"))


def _claim_review(upload_id: str) -> _ReviewSnapshot | None:
    """Atomically claim one review and return detached network-call inputs."""
    with SessionLocal() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        if (
            row is None
            or row.upload_status != "ready"
            or row.publication_status != "pending_review"
            or row.moderation_status != "pending"
        ):
            return None
        row.moderation_status = "reviewing"
        row.moderation_reason = "Automated safety review in progress."
        db.commit()
        db.refresh(row)
        return _ReviewSnapshot(
            provider_uid=row.provider_uid or "",
            duration_seconds=row.duration_seconds,
            caption=row.caption,
            issue_slug=row.issue_slug,
        )


def recover_stale_creator_video_reviews(
    *,
    observed_at: datetime | None = None,
    stale_after_minutes: int = STALE_REVIEW_MINUTES,
) -> int:
    """Return abandoned review claims to the private human-review queue."""
    if stale_after_minutes < 1:
        raise ValueError("stale_after_minutes must be positive")
    now = observed_at or datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=stale_after_minutes)
    with SessionLocal() as db:
        rows = (
            db.query(CreatorVideoUpload)
            .filter(
                CreatorVideoUpload.upload_status == "ready",
                CreatorVideoUpload.publication_status == "pending_review",
                CreatorVideoUpload.moderation_status == "reviewing",
                CreatorVideoUpload.updated_at <= cutoff,
            )
            .all()
        )
        for row in rows:
            row.moderation_status = "pending"
            row.moderation_reason = (
                "Automated safety review did not finish; waiting for human review or retry."
            )
        db.commit()
        return len(rows)


def _restore_pending(upload_id: str, reason: str) -> None:
    with SessionLocal() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        if row is None or row.moderation_status != "reviewing":
            return
        row.moderation_status = "pending"
        row.moderation_reason = reason[:500]
        db.commit()


def moderate_creator_video(upload_id: str) -> None:
    """Claim and review one pending processed video without holding a DB connection."""
    snapshot = _claim_review(upload_id)
    if snapshot is None:
        return
    try:
        frames = _collect_review_frames(snapshot.provider_uid, snapshot.duration_seconds)
        action, reason = _ai_decision(
            caption=snapshot.caption,
            issue_slug=snapshot.issue_slug,
            duration_seconds=snapshot.duration_seconds,
            frames=frames,
        )
    except Exception as exc:
        logger.warning("Creator video AI review unavailable for %s: %s", upload_id, exc)
        _restore_pending(
            upload_id,
            "Automated safety review unavailable; waiting for human review.",
        )
        return

    with SessionLocal() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        if (
            row is None
            or row.upload_status != "ready"
            or row.publication_status != "pending_review"
            or row.moderation_status != "reviewing"
        ):
            return
        if action != "allow":
            row.moderation_status = "pending"
            row.moderation_reason = f"Automated safety review needs human review: {reason}"[:500]
            db.commit()
            logger.warning("Creator video %s held for human review: %s", upload_id, reason)
            return

        reserved = db.query(CreatorVideoUpload.id).filter(
            CreatorVideoUpload.publication_status.in_(("scheduled", "published"))
        ).count()
        if reserved >= _positive_int("WTP_CREATOR_VIDEO_MAX_PUBLISHED", 20):
            row.moderation_status = "pending"
            row.moderation_reason = "Automated review passed, but publication capacity is full."
            db.commit()
            return

        now = datetime.now(timezone.utc)
        row.moderation_status = "approved"
        row.moderation_reason = f"Automated safety review approved: {reason}"[:500]
        row.reviewed_by_user_id = None
        row.reviewed_at = now
        if row.scheduled_for and as_utc(row.scheduled_for) > now:
            row.publication_status = "scheduled"
        else:
            try:
                publish_creator_video(row, db)
            except ValueError:
                row.moderation_status = "pending"
                row.moderation_reason = "Automated review passed, but the selected civic issue is unavailable."
                db.commit()
                return
        db.commit()
        logger.info("Creator video %s passed automated safety review", upload_id)
