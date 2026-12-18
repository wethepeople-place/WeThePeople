"""Private creator-video upload records.

The database stores lifecycle metadata only.  Upload capability URLs are
short-lived bearer credentials and are deliberately never persisted.
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from models.database import Base


class CreatorVideoUpload(Base):
    __tablename__ = "creator_video_uploads"
    __table_args__ = (
        UniqueConstraint("user_id", "client_upload_id", name="uq_creator_video_client_upload"),
        UniqueConstraint("provider", "provider_uid", name="uq_creator_video_provider_uid"),
        UniqueConstraint("discussion_post_id", name="uq_creator_video_discussion_post"),
        CheckConstraint(
            "upload_status IN ('authorizing','authorized','uploading','processing','ready','failed','cancelled','deleted')",
            name="ck_creator_video_upload_status",
        ),
        CheckConstraint(
            "publication_status IN ('draft','pending_review','scheduled','published','rejected','cancelled')",
            name="ck_creator_video_publication_status",
        ),
        CheckConstraint(
            "moderation_status IN ('pending','reviewing','approved','rejected')",
            name="ck_creator_video_moderation_status",
        ),
        CheckConstraint(
            "ingest_method IN ('direct_upload','remote_import')",
            name="ck_creator_video_ingest_method",
        ),
        CheckConstraint("size_bytes BETWEEN 1 AND 2147483648", name="ck_creator_video_size"),
        CheckConstraint("max_duration_seconds BETWEEN 1 AND 180", name="ck_creator_video_duration_limit"),
        CheckConstraint("processing_progress BETWEEN 0 AND 100", name="ck_creator_video_progress"),
    )

    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    client_upload_id = Column(String(64), nullable=False)
    provider = Column(String(32), nullable=False, server_default="cloudflare_stream")
    provider_uid = Column(String(128), nullable=True, index=True)
    ingest_method = Column(String(20), nullable=False, server_default="direct_upload")
    source_host = Column(String(253), nullable=True)
    source_url_hash = Column(String(64), nullable=True)

    upload_status = Column(String(20), nullable=False, server_default="authorizing", index=True)
    publication_status = Column(String(20), nullable=False, server_default="draft", index=True)
    moderation_status = Column(String(20), nullable=False, server_default="pending", index=True)
    processing_progress = Column(Integer, nullable=False, server_default="0")
    failure_code = Column(String(100), nullable=True)

    caption = Column(Text, nullable=False)
    issue_slug = Column(String(100), ForeignKey("issues.slug", ondelete="RESTRICT"), nullable=False, index=True)
    proposed_agenda_title = Column(String(160), nullable=True)
    proposed_agenda_summary = Column(String(1000), nullable=True)
    mime_type = Column(String(100), nullable=False)
    size_bytes = Column(BigInteger, nullable=False)
    max_duration_seconds = Column(Integer, nullable=False, server_default="180")
    rights_confirmed_at = Column(DateTime(timezone=True), nullable=False)

    duration_seconds = Column(Float, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    scheduled_for = Column(DateTime(timezone=True), nullable=True, index=True)
    reviewed_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    moderation_reason = Column(String(500), nullable=True)
    discussion_post_id = Column(
        Integer, ForeignKey("discussion_posts.id", ondelete="SET NULL"), nullable=True, index=True
    )

    upload_expires_at = Column(DateTime(timezone=True), nullable=True)
    ready_at = Column(DateTime(timezone=True), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user = relationship("User", foreign_keys=[user_id])
    reviewer = relationship("User", foreign_keys=[reviewed_by_user_id])
    issue = relationship("Issue")
    discussion_post = relationship("DiscussionPost", back_populates="creator_video")



