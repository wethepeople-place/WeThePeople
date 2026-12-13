"""Audit models for controlled Phase 6 historical releases."""

from sqlalchemy import Column, DateTime, Index, Integer, String, UniqueConstraint, func

from models.database import Base


class SystemEventBackfillRelease(Base):
    """One immutable audit row for each event released by Phase 6."""

    __tablename__ = "system_event_backfill_releases"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_system_event_backfill_release_key"),
        Index("ix_system_event_backfill_release_time", "released_at", "event_type"),
    )

    id = Column(Integer, primary_key=True)
    event_key = Column(String(100), nullable=False, index=True)
    event_type = Column(String(80), nullable=False, index=True)
    run_id = Column(String(64), nullable=False, index=True)
    prior_suppression_reason = Column(String(255), nullable=False)
    released_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
