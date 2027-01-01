"""Normalized social records for the Discuss product layer.

These tables reuse the canonical user and civic-evidence identities. They do
not contain Firebase identifiers, private messages, ranking, or media storage.
"""

from sqlalchemy import (
    Boolean,
    LargeBinary,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import deferred, relationship
from sqlalchemy.sql import func

from models.database import Base


class DiscussionPost(Base):
    __tablename__ = "discussion_posts"
    __table_args__ = (
        Index("uq_discussion_active_link", "link_key", unique=True,
              sqlite_where=text("moderation_status <> 'removed' AND link_key IS NOT NULL"),
              postgresql_where=text("moderation_status <> 'removed' AND link_key IS NOT NULL")),
        CheckConstraint(
            "moderation_status IN ('published','pending','hidden','removed')",
            name="ck_discussion_post_moderation_status",
        ),
        CheckConstraint("length(body) BETWEEN 1 AND 10000", name="ck_discussion_post_body_length"),
    )

    id = Column(Integer, primary_key=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True)
    link_key = Column(String(128), nullable=True)
    author_label = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    moderation_status = Column(String(20), nullable=False, server_default="published", index=True)
    reply_count = Column(Integer, nullable=False, server_default="0")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    author = relationship("User")
    replies = relationship("DiscussionReply", back_populates="post", cascade="all, delete-orphan")
    attachments = relationship("DiscussionAttachment", back_populates="post", cascade="all, delete-orphan")
    video_link = relationship("DiscussionVideoLink", back_populates="post", cascade="all, delete-orphan", uselist=False)
    image = relationship("DiscussionImage", back_populates="post", cascade="all, delete-orphan", uselist=False)
    creator_video = relationship("CreatorVideoUpload", back_populates="discussion_post", uselist=False)


class DiscussionVideoLink(Base):
    """A normalized external social-media link submitted with a community post."""

    __tablename__ = "discussion_video_links"
    __table_args__ = (
        UniqueConstraint("post_id", name="uq_discussion_video_link_post"),
        CheckConstraint(
            "provider IN ('youtube','tiktok','facebook','instagram')",
            name="ck_discussion_video_link_provider",
        ),
        CheckConstraint(
            "length(provider_video_id) BETWEEN 5 AND 100",
            name="ck_discussion_video_link_id_length",
        ),
    )

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(20), nullable=False)
    provider_video_id = Column(String(100), nullable=False, index=True)
    canonical_url = Column(String(500), nullable=False)
    frame_aspect = Column(String(10), nullable=False, default="landscape", server_default="landscape")
    frame_ratio = Column(Float, nullable=True)
    # Keep binary poster payloads out of feed/list queries; load only on the
    # dedicated poster endpoint or cache warmer.
    poster_data = deferred(Column(LargeBinary, nullable=True))
    poster_content_type = Column(String(50), nullable=True)
    poster_cached_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    post = relationship("DiscussionPost", back_populates="video_link")


class DiscussionVideoSummary(Base):
    """Short AI-produced main points for a community video; transcripts are not stored."""

    __tablename__ = "discussion_video_summaries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','processing','ready','unavailable')",
            name="ck_discussion_video_summary_status",
        ),
    )

    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), primary_key=True)
    points = Column(JSON, nullable=False, default=list)
    status = Column(String(20), nullable=False, default="pending", server_default="pending", index=True)
    error = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class DiscussionImage(Base):
    """A small, sanitized image attached to exactly one post or comment."""

    __tablename__ = "discussion_images"
    __table_args__ = (
        UniqueConstraint("post_id", name="uq_discussion_image_post"),
        UniqueConstraint("reply_id", name="uq_discussion_image_reply"),
        UniqueConstraint("public_id", name="uq_discussion_image_public_id"),
        CheckConstraint(
            "(CASE WHEN post_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN reply_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_discussion_image_one_owner",
        ),
        CheckConstraint("content_type = 'image/webp'", name="ck_discussion_image_content_type"),
        CheckConstraint("size_bytes BETWEEN 1 AND 5242880", name="ck_discussion_image_size"),
        CheckConstraint("width BETWEEN 1 AND 4096", name="ck_discussion_image_width"),
        CheckConstraint("height BETWEEN 1 AND 4096", name="ck_discussion_image_height"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(String(36), nullable=False, index=True)
    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=True, index=True)
    reply_id = Column(Integer, ForeignKey("discussion_replies.id", ondelete="CASCADE"), nullable=True, index=True)
    content_type = Column(String(50), nullable=False, server_default="image/webp")
    image_data = Column(LargeBinary, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    alt_text = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    post = relationship("DiscussionPost", back_populates="image")
    reply = relationship("DiscussionReply", back_populates="image")


class DiscussionReply(Base):
    __tablename__ = "discussion_replies"
    __table_args__ = (
        CheckConstraint(
            "moderation_status IN ('published','pending','hidden','removed')",
            name="ck_discussion_reply_moderation_status",
        ),
        CheckConstraint("length(body) BETWEEN 1 AND 10000", name="ck_discussion_reply_body_length"),
        Index(
            "ix_discussion_replies_post_status_created",
            "post_id",
            "moderation_status",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_reply_id = Column(Integer, ForeignKey("discussion_replies.id", ondelete="CASCADE"), nullable=True, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    body = Column(Text, nullable=False)
    moderation_status = Column(String(20), nullable=False, server_default="published", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    post = relationship("DiscussionPost", back_populates="replies")
    author = relationship("User")
    parent_reply = relationship("DiscussionReply", remote_side=[id], backref="child_replies")
    image = relationship("DiscussionImage", back_populates="reply", cascade="all, delete-orphan", uselist=False)


class DiscussionAttachment(Base):
    __tablename__ = "discussion_attachments"
    __table_args__ = (
        UniqueConstraint("post_id", "video_id", name="uq_discussion_attachment_video"),
        UniqueConstraint("post_id", "issue_slug", name="uq_discussion_attachment_issue"),
        UniqueConstraint("post_id", "bill_id", name="uq_discussion_attachment_bill"),
        UniqueConstraint("post_id", "politician_id", name="uq_discussion_attachment_politician"),
        UniqueConstraint("post_id", "solution_id", name="uq_discussion_attachment_solution"),
        UniqueConstraint("post_id", "source_id", name="uq_discussion_attachment_source"),
        CheckConstraint(
            "attachment_type IN ('video','issue','bill','politician','solution','source')",
            name="ck_discussion_attachment_type",
        ),
        CheckConstraint(
            "(CASE WHEN video_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN issue_slug IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN bill_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN politician_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN solution_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN source_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_discussion_attachment_one_target",
        ),
    )

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    attachment_type = Column(String(20), nullable=False, index=True)
    video_id = Column(String(100), ForeignKey("videos.video_id", ondelete="RESTRICT"), nullable=True, index=True)
    issue_slug = Column(String(100), ForeignKey("issues.slug", ondelete="RESTRICT"), nullable=True, index=True)
    bill_id = Column(String, ForeignKey("bills.bill_id", ondelete="RESTRICT"), nullable=True, index=True)
    politician_id = Column(String(100), ForeignKey("tracked_members.person_id", ondelete="RESTRICT"), nullable=True, index=True)
    solution_id = Column(Integer, ForeignKey("proposals.id", ondelete="RESTRICT"), nullable=True, index=True)
    label = Column(String(500), nullable=True)
    source_id = Column(Integer, ForeignKey("source_documents.id", ondelete="RESTRICT"), nullable=True)

    post = relationship("DiscussionPost", back_populates="attachments")
    source = relationship("SourceDocument")


class DiscussionReaction(Base):
    __tablename__ = "discussion_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id", "reaction", name="uq_discussion_reaction"),
        CheckConstraint("target_type IN ('post','reply')", name="ck_discussion_reaction_target"),
        CheckConstraint("reaction IN ('like','insightful','disagree')", name="ck_discussion_reaction_value"),
        Index(
            "ix_discussion_reactions_target_reaction",
            "target_type",
            "target_id",
            "reaction",
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_type = Column(String(10), nullable=False, index=True)
    target_id = Column(Integer, nullable=False, index=True)
    reaction = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DiscussionFollow(Base):
    __tablename__ = "discussion_follows"
    __table_args__ = (
        UniqueConstraint("follower_id", "followed_id", name="uq_discussion_follow"),
        CheckConstraint("follower_id <> followed_id", name="ck_discussion_follow_not_self"),
    )

    id = Column(Integer, primary_key=True)
    follower_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    followed_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DiscussionBookmark(Base):
    __tablename__ = "discussion_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "post_id", name="uq_discussion_bookmark"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    post_id = Column(Integer, ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DiscussionReplyBookmark(Base):
    __tablename__ = "discussion_reply_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "reply_id", name="uq_discussion_reply_bookmark"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reply_id = Column(Integer, ForeignKey("discussion_replies.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GovernmentFeedReaction(Base):
    __tablename__ = "government_feed_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "event_id", "reaction", name="uq_government_feed_reaction"),
        CheckConstraint("reaction IN ('like','disagree')", name="ck_government_feed_reaction_value"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(String(100), nullable=False, index=True)
    reaction = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GovernmentFeedBookmark(Base):
    __tablename__ = "government_feed_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "event_id", name="uq_government_feed_bookmark"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(String(100), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GovernmentFeedComment(Base):
    __tablename__ = "government_feed_comments"
    __table_args__ = (
        CheckConstraint("length(body) BETWEEN 1 AND 10000", name="ck_government_feed_comment_body_length"),
    )

    id = Column(Integer, primary_key=True)
    event_id = Column(String(100), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    author = relationship("User")


class GovernmentFeedCommentReaction(Base):
    __tablename__ = "government_feed_comment_reactions"
    __table_args__ = (
        UniqueConstraint("user_id", "comment_id", "reaction", name="uq_government_feed_comment_reaction"),
        CheckConstraint("reaction IN ('like','disagree')", name="ck_government_feed_comment_reaction_value"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    comment_id = Column(Integer, ForeignKey("government_feed_comments.id", ondelete="CASCADE"), nullable=False, index=True)
    reaction = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GovernmentFeedCommentBookmark(Base):
    __tablename__ = "government_feed_comment_bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "comment_id", name="uq_government_feed_comment_bookmark"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    comment_id = Column(Integer, ForeignKey("government_feed_comments.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SystemEvent(Base):
    """Durable, source-backed event ledger for system-generated feed posts.

    ``event_key`` is also the public feed ID.  Keeping that identity stable is
    what lets reactions, comments, bookmarks, and shared links survive a move
    from a live projection to durable publication.
    """

    __tablename__ = "system_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_system_event_key"),
        CheckConstraint(
            "publish_state IN ('pending','published','suppressed')",
            name="ck_system_event_publish_state",
        ),
        CheckConstraint(
            "backfill_status IN ('live','backfilled','pending','failed')",
            name="ck_system_event_backfill_status",
        ),
        Index("ix_system_events_public_feed", "publish_state", "event_type", "occurred_at"),
        Index("ix_system_events_source_identity", "source_type", "source_record_id"),
    )

    id = Column(Integer, primary_key=True)
    event_key = Column(String(100), nullable=False, index=True)
    event_type = Column(String(80), nullable=False, index=True)
    source_type = Column(String(80), nullable=False, index=True)
    source_record_id = Column(String(120), nullable=False, index=True)
    source_label = Column(String(160), nullable=False)
    source_url = Column(Text, nullable=False)
    publish_state = Column(String(20), nullable=False, server_default="published", index=True)
    suppression_reason = Column(String(255), nullable=True)
    backfill_status = Column(String(20), nullable=False, server_default="live", index=True)
    payload_json = Column(Text, nullable=False)
    payload_version = Column(Integer, nullable=False, server_default="1")
    importance = Column(Integer, nullable=False, server_default="0", index=True)
    issue_slug = Column(String(100), nullable=True, index=True)
    bill_id = Column(String(100), nullable=True, index=True)
    person_id = Column(String(100), nullable=True, index=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False, index=True)
    published_at = Column(DateTime(timezone=True), nullable=True, index=True)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserFeedPreference(Base):
    """Persistent controls for what a member sees in the main feed."""

    __tablename__ = "user_feed_preferences"
    __table_args__ = (
        CheckConstraint(
            "community_scope IN ('everyone','following')",
            name="ck_user_feed_preference_community_scope",
        ),
    )

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    hidden_types_json = Column(Text, nullable=False, server_default="[]")
    community_scope = Column(String(20), nullable=False, server_default="everyone")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user = relationship("User")


class SystemEventSourceControl(Base):
    """Administrator-owned publishing guardrails for one durable event source."""

    __tablename__ = "system_event_source_controls"
    __table_args__ = (
        CheckConstraint(
            "daily_publish_cap IS NULL OR daily_publish_cap BETWEEN 1 AND 1000",
            name="ck_system_event_source_daily_cap",
        ),
    )

    source_type = Column(String(80), primary_key=True)
    source_label = Column(String(160), nullable=False)
    is_paused = Column(Boolean, nullable=False, server_default=false(), index=True)
    daily_publish_cap = Column(Integer, nullable=True)
    last_reconciled_at = Column(DateTime(timezone=True), nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    updated_by = relationship("User")


class DiscussionEdit(Base):
    __tablename__ = "discussion_edits"
    __table_args__ = (CheckConstraint("target_type IN ('post','reply')", name="ck_discussion_edit_target"),)

    id = Column(Integer, primary_key=True)
    target_type = Column(String(10), nullable=False, index=True)
    target_id = Column(Integer, nullable=False, index=True)
    editor_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    previous_body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DiscussionReport(Base):
    """Private moderation input; this table must never be exposed publicly."""

    __tablename__ = "discussion_reports"
    __table_args__ = (
        UniqueConstraint("reporter_id", "target_type", "target_id", name="uq_discussion_report"),
        CheckConstraint("target_type IN ('post','reply','user')", name="ck_discussion_report_target"),
        CheckConstraint("status IN ('open','reviewing','resolved','dismissed')", name="ck_discussion_report_status"),
    )

    id = Column(Integer, primary_key=True)
    reporter_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    target_type = Column(String(10), nullable=False, index=True)
    target_id = Column(Integer, nullable=False, index=True)
    reason = Column(String(100), nullable=False)
    details = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, server_default="open", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class DiscussionBlock(Base):
    """Private user safety preference; block relationships are never public."""

    __tablename__ = "discussion_blocks"
    __table_args__ = (
        UniqueConstraint("blocker_id", "blocked_id", name="uq_discussion_block"),
        CheckConstraint("blocker_id <> blocked_id", name="ck_discussion_block_not_self"),
    )

    id = Column(Integer, primary_key=True)
    blocker_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    blocked_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# Standalone deployment and maintenance jobs often import only social models.
# Register the reverse creator-video mapper so those jobs can configure the ORM.
from models.creator_video_models import CreatorVideoUpload as CreatorVideoUpload  # noqa: E402,F401

