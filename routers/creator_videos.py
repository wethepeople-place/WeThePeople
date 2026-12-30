"""Authenticated native-video upload lifecycle for PoliticsGram creators.

Uploads remain pending while an independent automated safety reviewer samples
private provider frames. Only an explicit safe result can publish automatically;
uncertain results and provider/model outages remain private for human review.
"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.auth_models import User
from models.creator_video_models import CreatorVideoUpload
from models.database import get_db
from models.issue_models import Issue
from services.cloudflare_stream import (
    CloudflareStreamClient,
    CloudflareStreamConfigurationError,
    CloudflareStreamError,
    CloudflareStreamSecurityError,
    CloudflareStreamUnavailableError,
    StreamVideoSnapshot,
)
from services.creator_video_publication import as_utc, publish_creator_video
from services.rate_limit_store import check_rate_limit
from services.rbac import require_role, require_scope


router = APIRouter(prefix="/creator/videos", tags=["creator-videos"])

MAX_UPLOAD_BYTES = 2_147_483_648
MAX_DURATION_SECONDS = 180
MAX_ACTIVE_UPLOADS = 2
UPLOADS_PER_MINUTE = 3
DRAFT_EDITS_PER_MINUTE = 20
ALLOWED_MIME_TYPES = {"video/mp4", "video/quicktime"}
CLIENT_UPLOAD_ID = re.compile(r"^[A-Za-z0-9._:-]{8,64}$")


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _max_reserved_seconds() -> int:
    return _positive_int("WTP_CREATOR_VIDEO_MAX_RESERVED_MINUTES", 100) * 60


def _max_published_videos() -> int:
    return _positive_int("WTP_CREATOR_VIDEO_MAX_PUBLISHED", 20)


def _max_assets_per_user() -> int:
    return _positive_int("WTP_CREATOR_VIDEO_MAX_ASSETS_PER_USER", 10)


def _normalized_schedule(value: datetime | None) -> datetime | None:
    """Normalize persisted schedules before idempotency comparisons.

    Some production database drivers return UTC timestamps without tzinfo even
    when SQLAlchemy's column is timezone-aware. Treat those values as UTC so
    an identical replay remains identical across supported databases.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _requested_caption(value: str) -> str:
    return value or "Shared a video."


class CreatorVideoUploadCreate(BaseModel):
    client_upload_id: str = Field(min_length=8, max_length=64)
    size_bytes: int = Field(ge=1, le=MAX_UPLOAD_BYTES)
    mime_type: Literal["video/mp4", "video/quicktime"]
    caption: str = Field(default="", max_length=5000)
    issue_slug: str = Field(min_length=1, max_length=100)
    proposed_agenda_title: str | None = Field(default=None, min_length=3, max_length=160)
    proposed_agenda_summary: str | None = Field(default=None, min_length=20, max_length=1000)
    rights_confirmed: bool
    scheduled_for: datetime | None = None

    @field_validator("client_upload_id")
    @classmethod
    def valid_client_upload_id(cls, value: str) -> str:
        if not CLIENT_UPLOAD_ID.fullmatch(value):
            raise ValueError("Use an opaque upload id containing letters, numbers, dot, colon, dash, or underscore")
        return value

    @field_validator("caption")
    @classmethod
    def clean_caption(cls, value: str) -> str:
        return value.strip()

    @field_validator("proposed_agenda_title", "proposed_agenda_summary")
    @classmethod
    def clean_agenda_text(cls, value: str | None) -> str | None:
        return " ".join(value.split()) if value is not None else None

    @model_validator(mode="after")
    def validate_proposed_agenda(self):
        if bool(self.proposed_agenda_title) != bool(self.proposed_agenda_summary):
            raise ValueError("Provide both the proposed agenda name and explanation")
        if self.proposed_agenda_title and self.issue_slug != "uncategorized":
            raise ValueError("A proposed agenda must use New / Uncategorized")
        return self

    @field_validator("scheduled_for")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Scheduled publication time must include a timezone")
        return value


class CreatorVideoImportCreate(BaseModel):
    client_upload_id: str = Field(min_length=8, max_length=64)
    media_url: str = Field(min_length=12, max_length=2048)
    caption: str = Field(default="", max_length=5000)
    issue_slug: str = Field(min_length=1, max_length=100)
    rights_confirmed: bool
    scheduled_for: datetime | None = None

    @field_validator("client_upload_id")
    @classmethod
    def valid_client_upload_id(cls, value: str) -> str:
        if not CLIENT_UPLOAD_ID.fullmatch(value):
            raise ValueError("Use an opaque upload id containing letters, numbers, dot, colon, dash, or underscore")
        return value

    @field_validator("media_url")
    @classmethod
    def valid_media_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError("Use an HTTPS media URL without credentials or a fragment")
        hostname = parsed.hostname.rstrip(".").lower()
        if hostname == "localhost" or hostname.endswith((".localhost", ".local")):
            raise ValueError("Private media hosts are not allowed")
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address and not address.is_global:
            raise ValueError("Private media hosts are not allowed")
        return value

    @field_validator("caption")
    @classmethod
    def clean_caption(cls, value: str) -> str:
        return value.strip()

    @field_validator("scheduled_for")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Scheduled publication time must include a timezone")
        return value

class CreatorVideoDraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    caption: str = Field(default="", max_length=5000)
    scheduled_for: AwareDatetime | None = None

    @model_validator(mode="after")
    def require_field(self):
        if not self.model_fields_set:
            raise ValueError("Provide a caption or scheduled publication time")
        return self


class CreatorVideoUploadItem(BaseModel):
    id: str
    client_upload_id: str
    upload_status: str
    publication_status: str
    moderation_status: str
    processing_progress: int
    failure_code: str | None
    caption: str
    issue_slug: str
    proposed_agenda_title: str | None
    proposed_agenda_summary: str | None
    mime_type: str
    size_bytes: int
    ingest_method: Literal["direct_upload", "remote_import"]
    source_host: str | None
    max_duration_seconds: int
    scheduled_for: str | None
    duration_seconds: float | None
    width: int | None
    height: int | None
    upload_expires_at: str | None
    ready_at: str | None
    created_at: str
    updated_at: str
    upload_url: str | None = None
    upload_protocol: Literal["tus"] | None = None
    resume_required: bool = False


class CreatorVideoUploadList(BaseModel):
    items: list[CreatorVideoUploadItem]


class SubmissionResponse(BaseModel):
    id: str
    publication_status: Literal["pending_review"]
    moderation_status: Literal["pending"]
    message: str


class AutomatedReviewResponse(BaseModel):
    id: str
    moderation_status: Literal["pending", "reviewing"]
    message: str


class ModerationDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str = Field(default="", max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return value.strip()


class ModerationResult(BaseModel):
    id: str
    moderation_status: Literal["approved", "rejected"]
    publication_status: Literal["scheduled", "published", "rejected"]
    discussion_post_id: int | None
    reviewed_at: str


class ReviewQueueItem(BaseModel):
    id: str
    creator_user_id: int
    creator_display_name: str
    caption: str
    issue_slug: str
    duration_seconds: float | None
    width: int | None
    height: int | None
    size_bytes: int
    ingest_method: Literal["direct_upload", "remote_import"]
    submitted_at: str


class ReviewQueue(BaseModel):
    items: list[ReviewQueueItem]


class PlaybackResponse(BaseModel):
    hls_url: str
    dash_url: str
    iframe_url: str
    expires_at: str


def get_stream_client() -> CloudflareStreamClient:
    return CloudflareStreamClient.from_environment()


def _enabled() -> bool:
    return os.getenv("WTP_CREATOR_VIDEO_UPLOADS_ENABLED", "0") == "1"


def _require_enabled() -> None:
    if not _enabled():
        raise HTTPException(status_code=503, detail="Creator video uploads are not enabled")


def _require_verified_creator(user: User) -> None:
    if user.role == "admin":
        return
    if user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Verify your email before uploading video")


def _require_capacity(user: User, db: Session) -> None:
    retained = db.query(CreatorVideoUpload).filter(
        CreatorVideoUpload.upload_status.notin_(("cancelled", "deleted")),
    )
    creator_assets = retained.filter(CreatorVideoUpload.user_id == user.id).count()
    if creator_assets >= _max_assets_per_user():
        raise HTTPException(status_code=409, detail="Your creator video storage limit has been reached")

    reserved_seconds = retained.with_entities(
        func.coalesce(
            func.sum(
                func.coalesce(
                    CreatorVideoUpload.duration_seconds,
                    CreatorVideoUpload.max_duration_seconds,
                )
            ),
            0,
        )
    ).scalar()
    if float(reserved_seconds or 0) + MAX_DURATION_SECONDS > _max_reserved_seconds():
        raise HTTPException(status_code=503, detail="Creator video pilot capacity has been reached")


def _playback_origins() -> tuple[str, ...]:
    raw = os.getenv("WTP_CREATOR_VIDEO_PLAYBACK_ORIGINS", "http://localhost:5173")
    return tuple(value.strip() for value in raw.split(",") if value.strip())


def _playback_host() -> str:
    host = os.getenv("CLOUDFLARE_STREAM_CUSTOMER_HOST", "").strip().lower()
    if not re.fullmatch(r"customer-[a-z0-9]+\.cloudflarestream\.com", host):
        raise HTTPException(status_code=503, detail="Video playback is not configured")
    return host


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return _as_utc(value).isoformat() if value else None


def _serialize(
    row: CreatorVideoUpload,
    *,
    upload_url: str | None = None,
    resume_required: bool = False,
) -> dict:
    return {
        "id": row.id,
        "client_upload_id": row.client_upload_id,
        "upload_status": row.upload_status,
        "publication_status": row.publication_status,
        "moderation_status": row.moderation_status,
        "processing_progress": row.processing_progress,
        "failure_code": row.failure_code,
        "caption": row.caption,
        "issue_slug": row.issue_slug,
        "proposed_agenda_title": row.proposed_agenda_title,
        "proposed_agenda_summary": row.proposed_agenda_summary,
        "mime_type": row.mime_type,
        "size_bytes": row.size_bytes,
        "ingest_method": row.ingest_method,
        "source_host": row.source_host,
        "max_duration_seconds": row.max_duration_seconds,
        "scheduled_for": _iso(row.scheduled_for),
        "duration_seconds": row.duration_seconds,
        "width": row.width,
        "height": row.height,
        "upload_expires_at": _iso(row.upload_expires_at),
        "ready_at": _iso(row.ready_at),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "upload_url": upload_url,
        "upload_protocol": "tus" if upload_url else None,
        "resume_required": resume_required,
    }


def _rate_limit(
    request: Request,
    user: User,
    db: Session,
    *,
    draft_edit: bool = False,
) -> None:
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(
        ip=f"user:{user.id}:ip:{host}",
        endpoint="creator-videos:edit-draft" if draft_edit else "creator-videos:authorize",
        max_requests=DRAFT_EDITS_PER_MINUTE if draft_edit else UPLOADS_PER_MINUTE,
        window_seconds=60,
        db=db,
    )
    if not allowed:
        retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
        raise HTTPException(
            status_code=429,
            detail="Too many draft edits" if draft_edit else "Too many upload attempts",
            headers={"Retry-After": str(retry_after)},
        )


def _owned(upload_id: str, user: User, db: Session) -> CreatorVideoUpload:
    row = db.get(CreatorVideoUpload, upload_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Video upload not found")
    return row


def _provider_http_error(exc: CloudflareStreamError) -> HTTPException:
    if isinstance(exc, CloudflareStreamConfigurationError):
        return HTTPException(status_code=503, detail="Video upload service is not configured")
    if isinstance(exc, CloudflareStreamSecurityError):
        return HTTPException(status_code=401, detail="Invalid video provider signature")
    return HTTPException(status_code=503, detail="Video upload service is temporarily unavailable")


def _apply_snapshot(row: CreatorVideoUpload, snapshot: StreamVideoSnapshot) -> bool:
    exceeds_limit = bool(
        (snapshot.duration_seconds and snapshot.duration_seconds > row.max_duration_seconds)
        or (snapshot.size_bytes and snapshot.size_bytes > MAX_UPLOAD_BYTES)
    )
    if exceeds_limit:
        row.upload_status = "failed"
        row.failure_code = "creator_video_limit_exceeded"
        return True
    row.processing_progress = snapshot.progress
    row.duration_seconds = snapshot.duration_seconds
    row.width = snapshot.width
    row.height = snapshot.height
    if row.ingest_method == "remote_import" and snapshot.size_bytes:
        row.size_bytes = snapshot.size_bytes
    if snapshot.ready_to_stream:
        row.upload_status = "ready"
        row.processing_progress = 100
        row.failure_code = None
        row.ready_at = datetime.now(timezone.utc)
    elif snapshot.state == "error":
        row.upload_status = "failed"
        row.failure_code = snapshot.failure_code or "video_processing_failed"
    elif snapshot.state in {"queued", "inprogress", "downloading"}:
        row.upload_status = "processing"
    elif snapshot.state in {"pendingupload", "uploading", ""}:
        row.upload_status = "uploading"
    return False


@router.post("/uploads", status_code=status.HTTP_201_CREATED, response_model=CreatorVideoUploadItem)
def create_upload(
    body: CreatorVideoUploadCreate,
    request: Request,
    user: User = Depends(require_scope("creator:upload")),
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    _require_enabled()
    _require_verified_creator(user)
    _rate_limit(request, user, db)
    if not body.rights_confirmed:
        raise HTTPException(status_code=422, detail="Confirm that you have the right to upload this video")
    issue = db.get(Issue, body.issue_slug)
    if issue is None:
        raise HTTPException(status_code=422, detail="Choose a reviewed PoliticsGram issue")
    if body.scheduled_for and body.scheduled_for <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Scheduled publication time must be in the future")

    existing = db.query(CreatorVideoUpload).filter_by(
        user_id=user.id, client_upload_id=body.client_upload_id
    ).first()
    if existing:
        same_request = (
            existing.size_bytes == body.size_bytes
            and existing.mime_type == body.mime_type
            and existing.issue_slug == body.issue_slug
            and existing.caption == _requested_caption(body.caption)
            and existing.proposed_agenda_title == body.proposed_agenda_title
            and existing.proposed_agenda_summary == body.proposed_agenda_summary
            and _normalized_schedule(existing.scheduled_for)
            == _normalized_schedule(body.scheduled_for)
        )
        if not same_request:
            raise HTTPException(status_code=409, detail="Upload id was already used for different video metadata")
        return _serialize(existing, resume_required=existing.upload_status in {"authorized", "uploading"})

    active = db.query(CreatorVideoUpload.id).filter(
        CreatorVideoUpload.user_id == user.id,
        CreatorVideoUpload.upload_status.in_(("authorizing", "authorized", "uploading", "processing")),
    ).count()
    if active >= MAX_ACTIVE_UPLOADS:
        raise HTTPException(status_code=409, detail="Finish or cancel an active upload before starting another")
    _require_capacity(user, db)

    now = datetime.now(timezone.utc)
    row = CreatorVideoUpload(
        id=str(uuid4()),
        user_id=user.id,
        client_upload_id=body.client_upload_id,
        caption=body.caption or "Shared a video.",
        issue_slug=body.issue_slug,
        proposed_agenda_title=body.proposed_agenda_title,
        proposed_agenda_summary=body.proposed_agenda_summary,
        mime_type=body.mime_type,
        size_bytes=body.size_bytes,
        max_duration_seconds=MAX_DURATION_SECONDS,
        ingest_method="direct_upload",
        rights_confirmed_at=now,
        scheduled_for=body.scheduled_for.astimezone(timezone.utc) if body.scheduled_for else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        authorization = provider.create_resumable_upload(
            user_id=user.id,
            expected_bytes=body.size_bytes,
            max_duration_seconds=MAX_DURATION_SECONDS,
            playback_origins=_playback_origins(),
        )
    except CloudflareStreamError as exc:
        row.upload_status = "failed"
        row.failure_code = exc.code
        db.commit()
        raise _provider_http_error(exc) from exc
    row.provider_uid = authorization.provider_uid
    row.upload_expires_at = authorization.expires_at
    row.upload_status = "authorized"
    row.failure_code = None
    db.commit()
    db.refresh(row)
    return _serialize(row, upload_url=authorization.upload_url)


@router.post("/imports", status_code=status.HTTP_202_ACCEPTED, response_model=CreatorVideoUploadItem)
def import_upload(
    body: CreatorVideoImportCreate,
    request: Request,
    user: User = Depends(require_scope("creator:upload")),
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    """Import media supplied by Postiz or another creator publishing tool."""
    _require_enabled()
    _require_verified_creator(user)
    _rate_limit(request, user, db)
    if not body.rights_confirmed:
        raise HTTPException(status_code=422, detail="Confirm that you have the right to publish this video")
    if db.get(Issue, body.issue_slug) is None:
        raise HTTPException(status_code=422, detail="Choose a reviewed PoliticsGram issue")
    if body.scheduled_for and body.scheduled_for <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Scheduled publication time must be in the future")

    parsed = urlparse(body.media_url)
    source_host = parsed.hostname.rstrip(".").lower()
    source_url_hash = hashlib.sha256(body.media_url.encode("utf-8")).hexdigest()
    existing = db.query(CreatorVideoUpload).filter_by(
        user_id=user.id, client_upload_id=body.client_upload_id
    ).first()
    if existing:
        same_request = (
            existing.ingest_method == "remote_import"
            and existing.source_url_hash == source_url_hash
            and existing.issue_slug == body.issue_slug
            and existing.caption == _requested_caption(body.caption)
            and _normalized_schedule(existing.scheduled_for)
            == _normalized_schedule(body.scheduled_for)
        )
        if not same_request:
            raise HTTPException(status_code=409, detail="Upload id was already used for different video metadata")
        return _serialize(existing)

    active = db.query(CreatorVideoUpload.id).filter(
        CreatorVideoUpload.user_id == user.id,
        CreatorVideoUpload.upload_status.in_(("authorizing", "authorized", "uploading", "processing")),
    ).count()
    if active >= MAX_ACTIVE_UPLOADS:
        raise HTTPException(status_code=409, detail="Finish or cancel an active upload before starting another")
    _require_capacity(user, db)

    now = datetime.now(timezone.utc)
    row = CreatorVideoUpload(
        id=str(uuid4()),
        user_id=user.id,
        client_upload_id=body.client_upload_id,
        caption=body.caption or "Shared a video.",
        issue_slug=body.issue_slug,
        mime_type="video/remote",
        size_bytes=1,
        max_duration_seconds=MAX_DURATION_SECONDS,
        ingest_method="remote_import",
        source_host=source_host,
        source_url_hash=source_url_hash,
        rights_confirmed_at=now,
        scheduled_for=body.scheduled_for.astimezone(timezone.utc) if body.scheduled_for else None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    try:
        snapshot = provider.import_video_from_url(
            user_id=user.id,
            media_url=body.media_url,
            max_duration_seconds=MAX_DURATION_SECONDS,
            playback_origins=_playback_origins(),
        )
    except CloudflareStreamError as exc:
        row.upload_status = "failed"
        row.failure_code = exc.code
        db.commit()
        raise _provider_http_error(exc) from exc
    row.provider_uid = snapshot.provider_uid
    exceeded_limit = _apply_snapshot(row, snapshot)
    if exceeded_limit and row.provider_uid:
        try:
            provider.delete_video(row.provider_uid)
        except CloudflareStreamError:
            pass
    db.commit()
    db.refresh(row)
    return _serialize(row)


@router.get("/uploads", response_model=CreatorVideoUploadList)
def list_uploads(
    user: User = Depends(require_scope("creator:upload")), db: Session = Depends(get_db)
):
    rows = db.query(CreatorVideoUpload).filter_by(user_id=user.id).order_by(
        CreatorVideoUpload.created_at.desc()
    ).limit(50).all()
    return {"items": [_serialize(row) for row in rows]}


@router.get("/uploads/{upload_id}", response_model=CreatorVideoUploadItem)
def get_upload(
    upload_id: str,
    user: User = Depends(require_scope("creator:upload")),
    db: Session = Depends(get_db),
):
    return _serialize(_owned(upload_id, user, db))


@router.patch("/uploads/{upload_id}", response_model=CreatorVideoUploadItem)
def edit_upload_draft(
    upload_id: str,
    body: CreatorVideoDraftEdit,
    request: Request,
    user: User = Depends(require_scope("creator:publish")),
    db: Session = Depends(get_db),
):
    _require_enabled()
    _require_verified_creator(user)
    row = _owned(upload_id, user, db)
    _rate_limit(request, user, db, draft_edit=True)
    if row.upload_status != "ready" or row.publication_status != "draft":
        raise HTTPException(status_code=409, detail="Only ready videos that are still drafts can be edited")

    changes = {}
    if "caption" in body.model_fields_set:
        caption = _requested_caption(body.caption.strip())
        if caption != row.caption:
            changes[CreatorVideoUpload.caption] = caption
    if "scheduled_for" in body.model_fields_set:
        scheduled_for = _normalized_schedule(body.scheduled_for)
        if scheduled_for != _normalized_schedule(row.scheduled_for):
            if scheduled_for is not None and scheduled_for <= datetime.now(timezone.utc):
                raise HTTPException(status_code=422, detail="Scheduled publication time must be in the future")
            changes[CreatorVideoUpload.scheduled_for] = scheduled_for

    if changes:
        # Match the editable state in the write too, so a racing submit or
        # cancellation cannot turn a metadata update into an edit after review.
        edited = (
            db.query(CreatorVideoUpload)
            .filter_by(id=upload_id, user_id=user.id, upload_status="ready", publication_status="draft")
            .update(changes, synchronize_session=False)
        )
        if not edited:
            raise HTTPException(status_code=409, detail="Only ready videos that are still drafts can be edited")
        db.commit()
        db.refresh(row)
    return _serialize(row)


@router.post("/uploads/{upload_id}/refresh", response_model=CreatorVideoUploadItem)
def refresh_upload(
    upload_id: str,
    user: User = Depends(require_scope("creator:upload")),
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    _require_enabled()
    row = _owned(upload_id, user, db)
    if not row.provider_uid:
        raise HTTPException(status_code=409, detail="Video provider authorization is incomplete")
    try:
        snapshot = provider.get_video(row.provider_uid)
    except CloudflareStreamError as exc:
        raise _provider_http_error(exc) from exc
    exceeded_limit = _apply_snapshot(row, snapshot)
    if exceeded_limit and row.provider_uid:
        try:
            provider.delete_video(row.provider_uid)
        except CloudflareStreamError:
            pass
    db.commit()
    db.refresh(row)
    return _serialize(row)


@router.post("/uploads/{upload_id}/submit", response_model=SubmissionResponse)
def submit_upload(
    upload_id: str,
    user: User = Depends(require_scope("creator:publish")),
    db: Session = Depends(get_db),
):
    _require_enabled()
    _require_verified_creator(user)
    row = _owned(upload_id, user, db)
    if row.upload_status != "ready":
        raise HTTPException(status_code=409, detail="Wait for video processing to finish before submitting")
    if row.publication_status not in {"draft", "pending_review"}:
        raise HTTPException(status_code=409, detail="This video can no longer be submitted")
    row.publication_status = "pending_review"
    row.moderation_status = "pending"
    row.moderation_reason = "Waiting for automated safety review."
    db.commit()
    return {
        "id": row.id,
        "publication_status": "pending_review",
        "moderation_status": "pending",
        "message": "Video is pending automated safety review",
    }


@router.get("/admin/review-queue", response_model=ReviewQueue)
def review_queue(
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(CreatorVideoUpload)
        .filter_by(
            upload_status="ready",
            publication_status="pending_review",
            moderation_status="pending",
        )
        .order_by(CreatorVideoUpload.updated_at.asc(), CreatorVideoUpload.id.asc())
        .limit(100)
        .all()
    )
    return {
        "items": [
            {
                "id": row.id,
                "creator_user_id": row.user_id,
                "creator_display_name": row.user.display_name or "Community member",
                "caption": row.caption,
                "issue_slug": row.issue_slug,
                "duration_seconds": row.duration_seconds,
                "width": row.width,
                "height": row.height,
                "size_bytes": 0 if row.ingest_method == "remote_import" else row.size_bytes,
                "ingest_method": row.ingest_method,
                "submitted_at": _iso(row.updated_at),
            }
            for row in rows
        ]
    }


@router.post(
    "/admin/uploads/{upload_id}/auto-review",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AutomatedReviewResponse,
)
def retry_automated_review(
    upload_id: str,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    row = db.get(CreatorVideoUpload, upload_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Video upload not found")
    if row.upload_status != "ready" or row.publication_status != "pending_review":
        raise HTTPException(status_code=409, detail="Video is not waiting for moderation")
    if row.moderation_status not in {"pending", "reviewing"}:
        raise HTTPException(status_code=409, detail="Video already has a moderation decision")
    if row.moderation_status == "pending":
        row.moderation_reason = "Waiting for automated safety review."
        db.commit()
    return {
        "id": row.id,
        "moderation_status": row.moderation_status,
        "message": (
            "Automated safety review is already running"
            if row.moderation_status == "reviewing"
            else "Automated safety review started"
        ),
    }


@router.post("/admin/uploads/{upload_id}/moderate", response_model=ModerationResult)
def moderate_upload(
    upload_id: str,
    body: ModerationDecision,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    row = db.get(CreatorVideoUpload, upload_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Video upload not found")
    if row.user_id == admin.id:
        raise HTTPException(status_code=403, detail="Creators cannot moderate their own videos")
    if row.upload_status != "ready" or row.publication_status != "pending_review":
        raise HTTPException(status_code=409, detail="Video is not waiting for moderation")
    if body.decision == "rejected" and not body.reason:
        raise HTTPException(status_code=422, detail="A rejection reason is required")

    now = datetime.now(timezone.utc)
    row.moderation_status = body.decision
    row.moderation_reason = body.reason or None
    row.reviewed_by_user_id = admin.id
    row.reviewed_at = now
    if body.decision == "approved":
        reserved_publications = db.query(CreatorVideoUpload.id).filter(
            CreatorVideoUpload.publication_status.in_(("scheduled", "published"))
        ).count()
        if reserved_publications >= _max_published_videos():
            raise HTTPException(status_code=409, detail="Creator video publication limit has been reached")
        if row.scheduled_for and as_utc(row.scheduled_for) > now:
            row.publication_status = "scheduled"
        else:
            try:
                publish_creator_video(row, db)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail="The selected issue no longer exists") from exc
    else:
        row.publication_status = "rejected"
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "moderation_status": row.moderation_status,
        "publication_status": row.publication_status,
        "discussion_post_id": row.discussion_post_id,
        "reviewed_at": _iso(row.reviewed_at),
    }


@router.get("/admin/uploads/{upload_id}/playback", response_model=PlaybackResponse)
def moderation_playback(
    upload_id: str,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    row = db.get(CreatorVideoUpload, upload_id)
    if row is None or row.upload_status != "ready" or not row.provider_uid:
        raise HTTPException(status_code=404, detail="Review video not found")
    try:
        playback = provider.create_playback_token(row.provider_uid, expires_in_seconds=900)
    except CloudflareStreamError as exc:
        raise _provider_http_error(exc) from exc
    base = f"https://{_playback_host()}/{playback.token}"
    return {
        "hls_url": f"{base}/manifest/video.m3u8",
        "dash_url": f"{base}/manifest/video.mpd",
        "iframe_url": f"{base}/iframe",
        "expires_at": _iso(playback.expires_at),
    }


@router.get("/published/{upload_id}/playback", response_model=PlaybackResponse)
def published_playback(
    upload_id: str,
    request: Request,
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    _require_enabled()
    row = db.get(CreatorVideoUpload, upload_id)
    if (
        row is None
        or row.upload_status != "ready"
        or row.moderation_status != "approved"
        or row.publication_status != "published"
        or not row.provider_uid
    ):
        raise HTTPException(status_code=404, detail="Published video not found")
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(
        ip=f"ip:{host}",
        endpoint="creator-videos:playback",
        max_requests=60,
        window_seconds=60,
        db=db,
    )
    if not allowed:
        retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
        raise HTTPException(
            status_code=429,
            detail="Too many playback requests",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        playback = provider.create_playback_token(row.provider_uid, expires_in_seconds=900)
    except CloudflareStreamError as exc:
        raise _provider_http_error(exc) from exc
    customer_host = _playback_host()
    base = f"https://{customer_host}/{playback.token}"
    return {
        "hls_url": f"{base}/manifest/video.m3u8",
        "dash_url": f"{base}/manifest/video.mpd",
        "iframe_url": f"{base}/iframe",
        "expires_at": _iso(playback.expires_at),
    }


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_upload(
    upload_id: str,
    user: User = Depends(require_scope("creator:upload")),
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    _require_enabled()
    row = _owned(upload_id, user, db)
    if row.publication_status == "published":
        raise HTTPException(status_code=409, detail="Use the published-post deletion flow")
    if row.provider_uid and row.upload_status not in {"deleted", "cancelled"}:
        try:
            provider.delete_video(row.provider_uid)
        except CloudflareStreamError as exc:
            raise _provider_http_error(exc) from exc
    row.upload_status = "cancelled"
    row.publication_status = "cancelled"
    row.failure_code = None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/webhooks/cloudflare-stream", status_code=status.HTTP_204_NO_CONTENT)
async def cloudflare_stream_webhook(
    request: Request,
    db: Session = Depends(get_db),
    provider: CloudflareStreamClient = Depends(get_stream_client),
):
    raw_body = await request.body()
    try:
        event = provider.verify_webhook(request.headers, raw_body)
    except CloudflareStreamError as exc:
        raise _provider_http_error(exc) from exc
    row = db.query(CreatorVideoUpload).filter_by(
        provider="cloudflare_stream", provider_uid=event.snapshot.provider_uid
    ).first()
    if row is not None and row.upload_status not in {"cancelled", "deleted"}:
        exceeded_limit = _apply_snapshot(row, event.snapshot)
        if exceeded_limit and row.provider_uid:
            try:
                provider.delete_video(row.provider_uid)
            except CloudflareStreamError:
                pass
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)



