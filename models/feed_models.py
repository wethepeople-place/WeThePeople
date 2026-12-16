"""Durable per-user feed impression records.

The feed uses these records to avoid serving the same first page on every
visit.  The browser keeps a small cache for fast startup, while this table is
the cross-device source of truth for signed-in members.
"""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from models.database import Base


class FeedImpression(Base):
    __tablename__ = "feed_impressions"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_feed_impression_user_item"),
        Index("ix_feed_impressions_user_last_seen", "user_id", "last_seen_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_key = Column(String(200), nullable=False)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    view_count = Column(Integer, nullable=False, server_default="1")
    visible_ms = Column(Integer, nullable=False, server_default="0")


