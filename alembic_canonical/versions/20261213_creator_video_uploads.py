"""Add private creator-video upload lifecycle records.

Revision ID: canonical_creator_video_uploads_022
Revises: canonical_government_directory_021
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_creator_video_uploads_022"
down_revision = "canonical_government_directory_021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "creator_video_uploads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_upload_id", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="cloudflare_stream"),
        sa.Column("provider_uid", sa.String(length=128), nullable=True),
        sa.Column("upload_status", sa.String(length=20), nullable=False, server_default="authorizing"),
        sa.Column("publication_status", sa.String(length=20), nullable=False, server_default="draft"),
        sa.Column("moderation_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("processing_progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_code", sa.String(length=100), nullable=True),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("issue_slug", sa.String(length=100), sa.ForeignKey("issues.slug", ondelete="RESTRICT"), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("max_duration_seconds", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("rights_confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reviewed_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("moderation_reason", sa.String(length=500), nullable=True),
        sa.Column(
            "discussion_post_id",
            sa.Integer(),
            sa.ForeignKey("discussion_posts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("upload_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "client_upload_id", name="uq_creator_video_client_upload"),
        sa.UniqueConstraint("provider", "provider_uid", name="uq_creator_video_provider_uid"),
        sa.UniqueConstraint("discussion_post_id", name="uq_creator_video_discussion_post"),
        sa.CheckConstraint(
            "upload_status IN ('authorizing','authorized','uploading','processing','ready','failed','cancelled','deleted')",
            name="ck_creator_video_upload_status",
        ),
        sa.CheckConstraint(
            "publication_status IN ('draft','pending_review','scheduled','published','rejected','cancelled')",
            name="ck_creator_video_publication_status",
        ),
        sa.CheckConstraint(
            "moderation_status IN ('pending','reviewing','approved','rejected')",
            name="ck_creator_video_moderation_status",
        ),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 2147483648", name="ck_creator_video_size"),
        sa.CheckConstraint("max_duration_seconds BETWEEN 1 AND 180", name="ck_creator_video_duration_limit"),
        sa.CheckConstraint("processing_progress BETWEEN 0 AND 100", name="ck_creator_video_progress"),
    )
    for column in (
        "user_id",
        "provider_uid",
        "upload_status",
        "publication_status",
        "moderation_status",
        "issue_slug",
        "scheduled_for",
        "reviewed_by_user_id",
        "discussion_post_id",
        "created_at",
    ):
        op.create_index(f"ix_creator_video_uploads_{column}", "creator_video_uploads", [column])


def downgrade() -> None:
    op.drop_table("creator_video_uploads")

