"""Add secure remote imports for creator publishing tools.

Revision ID: canonical_creator_video_imports_025
Revises: canonical_system_source_controls_024
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_creator_video_imports_025"
down_revision = "canonical_system_source_controls_024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Production currently uses SQLite, so use Alembic batch mode to rebuild
    # the table safely while adding the check constraint.
    with op.batch_alter_table("creator_video_uploads") as batch_op:
        batch_op.add_column(sa.Column(
            "ingest_method",
            sa.String(length=20),
            nullable=False,
            server_default="direct_upload",
        ))
        batch_op.add_column(sa.Column("source_host", sa.String(length=253), nullable=True))
        batch_op.add_column(sa.Column("source_url_hash", sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            "ck_creator_video_ingest_method",
            "ingest_method IN ('direct_upload','remote_import')",
        )


def downgrade() -> None:
    with op.batch_alter_table("creator_video_uploads") as batch_op:
        batch_op.drop_constraint("ck_creator_video_ingest_method", type_="check")
        batch_op.drop_column("source_url_hash")
        batch_op.drop_column("source_host")
        batch_op.drop_column("ingest_method")
