"""Private one-to-one messaging records.

Messaging deliberately reuses the canonical ``users`` table and the existing
Discuss follow/block graph.  There is no second identity or authentication
system.  Message bodies are private and must never be exposed by public feed
or export endpoints.
"""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from models.database import Base


class DirectConversation(Base):
    __tablename__ = "direct_conversations"
    __table_args__ = (
        UniqueConstraint("user_low_id", "user_high_id", name="uq_direct_conversation_pair"),
        CheckConstraint("user_low_id < user_high_id", name="ck_direct_conversation_order"),
        CheckConstraint(
            "status IN ('pending','accepted','declined')",
            name="ck_direct_conversation_status",
        ),
    )

    id = Column(Integer, primary_key=True)
    user_low_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user_high_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    requester_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), nullable=False, server_default="pending", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    declined_at = Column(DateTime(timezone=True), nullable=True)
    last_message_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    low_user = relationship("User", foreign_keys=[user_low_id])
    high_user = relationship("User", foreign_keys=[user_high_id])
    requester = relationship("User", foreign_keys=[requester_id])
    messages = relationship(
        "DirectMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="DirectMessage.id",
    )


class DirectMessage(Base):
    __tablename__ = "direct_messages"
    __table_args__ = (
        UniqueConstraint("sender_id", "client_message_id", name="uq_direct_message_client_id"),
        CheckConstraint("length(body) BETWEEN 1 AND 4000", name="ck_direct_message_body_length"),
    )

    id = Column(Integer, primary_key=True)
    conversation_id = Column(
        Integer,
        ForeignKey("direct_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    client_message_id = Column(String(64), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    conversation = relationship("DirectConversation", back_populates="messages")
    sender = relationship("User")


class DirectMessageReadState(Base):
    __tablename__ = "direct_message_read_states"
    __table_args__ = (
        UniqueConstraint("conversation_id", "user_id", name="uq_direct_message_read_state"),
    )

    id = Column(Integer, primary_key=True)
    conversation_id = Column(
        Integer,
        ForeignKey("direct_conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    last_read_message_id = Column(Integer, nullable=True)
    read_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DirectMessagePreference(Base):
    __tablename__ = "direct_message_preferences"
    __table_args__ = (
        CheckConstraint(
            "policy IN ('everyone','requests','following','nobody')",
            name="ck_direct_message_preference_policy",
        ),
    )

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    policy = Column(String(20), nullable=False, server_default="requests")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class DirectMessageReport(Base):
    """Private immutable report input with a snapshot of the reported text."""

    __tablename__ = "direct_message_reports"
    __table_args__ = (
        UniqueConstraint("reporter_id", "message_id", name="uq_direct_message_report"),
        CheckConstraint(
            "status IN ('open','reviewing','resolved','dismissed')",
            name="ck_direct_message_report_status",
        ),
    )

    id = Column(Integer, primary_key=True)
    reporter_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    reported_user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey("direct_conversations.id", ondelete="RESTRICT"), nullable=False, index=True)
    message_id = Column(Integer, ForeignKey("direct_messages.id", ondelete="RESTRICT"), nullable=False, index=True)
    reason = Column(String(100), nullable=False)
    details = Column(Text, nullable=True)
    message_snapshot = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, server_default="open", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)



