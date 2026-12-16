"""Idempotent publication helpers for moderated creator videos."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from models.creator_video_models import CreatorVideoUpload
from models.issue_models import Issue
from models.social_models import DiscussionAttachment, DiscussionPost
from services.agenda_proposals import create_agenda_proposal_record


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def publish_creator_video(row: CreatorVideoUpload, db: Session) -> DiscussionPost:
    """Create exactly one feed post for an approved video."""
    post = None
    if row.discussion_post_id:
        post = db.get(DiscussionPost, row.discussion_post_id)
    if post is None:
        issue = db.get(Issue, row.issue_slug)
        if issue is None:
            raise ValueError("creator_video_issue_missing")
        post = DiscussionPost(
            author_id=row.user_id,
            author_label=row.user.display_name or "Community member",
            body=row.caption or "Shared a video.",
            moderation_status="published",
        )
        post.attachments.append(
            DiscussionAttachment(attachment_type="issue", issue_slug=issue.slug, label=issue.title)
        )
        db.add(post)
        db.flush()
        row.discussion_post_id = post.id
    if row.proposed_agenda_title and row.proposed_agenda_summary:
        create_agenda_proposal_record(
            db,
            author_id=row.user_id,
            source_post_id=post.id,
            title=row.proposed_agenda_title,
            summary=row.proposed_agenda_summary,
        )
    row.publication_status = "published"
    row.published_at = datetime.now(timezone.utc)
    return post


def publish_due_creator_videos(
    db: Session, *, observed_at: datetime | None = None, limit: int = 100
) -> int:
    """Publish reviewed videos whose scheduled time has arrived."""
    now = as_utc(observed_at or datetime.now(timezone.utc))
    rows = (
        db.query(CreatorVideoUpload)
        .filter(
            CreatorVideoUpload.upload_status == "ready",
            CreatorVideoUpload.moderation_status == "approved",
            CreatorVideoUpload.publication_status == "scheduled",
            CreatorVideoUpload.scheduled_for.isnot(None),
            CreatorVideoUpload.scheduled_for <= now,
        )
        .order_by(CreatorVideoUpload.scheduled_for.asc(), CreatorVideoUpload.id.asc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    for row in rows:
        publish_creator_video(row, db)
    db.commit()
    return len(rows)


