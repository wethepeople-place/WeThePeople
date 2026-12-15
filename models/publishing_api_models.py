"""Private persistence foundation for the PoliticsGram Publishing API.

The public routes remain disabled until a later, separately reviewed slice.
Raw partner secrets, OAuth tokens, idempotency keys, webhook signing secrets,
and webhook payloads are deliberately not stored by these models.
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


class PublishingPartner(Base):
    __tablename__ = "publishing_partners"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_publishing_partners_slug"),
        CheckConstraint(
            "status IN ('pending','approved','suspended','revoked')",
            name="ck_publishing_partner_status",
        ),
    )

    id = Column(String(36), primary_key=True)
    slug = Column(String(64), nullable=False, index=True)
    display_name = Column(String(160), nullable=False)
    status = Column(String(20), nullable=False, server_default="pending", index=True)
    approved_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    approver = relationship("User", foreign_keys=[approved_by_user_id])
    oauth_clients = relationship(
        "PublishingOAuthClient", back_populates="partner", cascade="all, delete-orphan"
    )
    idempotency_records = relationship(
        "PublishingIdempotencyRecord", back_populates="partner", cascade="all, delete-orphan"
    )
    webhook_subscriptions = relationship(
        "PublishingWebhookSubscription", back_populates="partner", cascade="all, delete-orphan"
    )


class PublishingOAuthClient(Base):
    __tablename__ = "publishing_oauth_clients"
    __table_args__ = (
        UniqueConstraint(
            "client_id", name="uq_publishing_oauth_clients_client_id"
        ),
        CheckConstraint(
            "status IN ('disabled','active','revoked')",
            name="ck_publishing_oauth_client_status",
        ),
        CheckConstraint(
            "client_secret_hash <> ''",
            name="ck_publishing_oauth_client_secret_hash",
        ),
    )

    id = Column(String(36), primary_key=True)
    partner_id = Column(
        String(36),
        ForeignKey("publishing_partners.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    client_id = Column(String(128), nullable=False, index=True)
    client_secret_hash = Column(String(255), nullable=False)
    redirect_uris = Column(Text, nullable=False, server_default="[]")
    allowed_scopes = Column(Text, nullable=False)
    grant_types = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, server_default="disabled", index=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    partner = relationship("PublishingPartner", back_populates="oauth_clients")


class PublishingIdempotencyRecord(Base):
    __tablename__ = "publishing_idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "partner_id",
            "operation",
            "key_hash",
            name="uq_publishing_idempotency_partner_operation_key",
        ),
        CheckConstraint(
            "status IN ('processing','completed','failed')",
            name="ck_publishing_idempotency_status",
        ),
        CheckConstraint(
            "response_status IS NULL OR response_status BETWEEN 100 AND 599",
            name="ck_publishing_idempotency_response_status",
        ),
    )

    id = Column(String(36), primary_key=True)
    partner_id = Column(
        String(36),
        ForeignKey("publishing_partners.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    operation = Column(String(100), nullable=False)
    key_hash = Column(String(64), nullable=False)
    request_hash = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, server_default="processing", index=True)
    response_status = Column(Integer, nullable=True)
    response_body = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    partner = relationship("PublishingPartner", back_populates="idempotency_records")


class PublishingWebhookSubscription(Base):
    __tablename__ = "publishing_webhook_subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "partner_id", "target_url", name="uq_publishing_webhook_partner_url"
        ),
        CheckConstraint(
            "status IN ('disabled','active','revoked')",
            name="ck_publishing_webhook_subscription_status",
        ),
        CheckConstraint(
            "signing_key_version BETWEEN 1 AND 1000000",
            name="ck_publishing_webhook_signing_key_version",
        ),
    )

    id = Column(String(36), primary_key=True)
    partner_id = Column(
        String(36),
        ForeignKey("publishing_partners.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_url = Column(String(2048), nullable=False)
    event_types = Column(Text, nullable=False)
    signing_key_version = Column(Integer, nullable=False, server_default="1")
    status = Column(String(20), nullable=False, server_default="disabled", index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    partner = relationship("PublishingPartner", back_populates="webhook_subscriptions")
    deliveries = relationship(
        "PublishingWebhookDelivery",
        back_populates="subscription",
        cascade="all, delete-orphan",
    )


class PublishingWebhookDelivery(Base):
    __tablename__ = "publishing_webhook_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "subscription_id", "event_id", name="uq_publishing_webhook_delivery_event"
        ),
        CheckConstraint(
            "status IN ('pending','delivering','retrying','delivered','dead')",
            name="ck_publishing_webhook_delivery_status",
        ),
        CheckConstraint(
            "attempt_count BETWEEN 0 AND 20",
            name="ck_publishing_webhook_delivery_attempts",
        ),
        CheckConstraint(
            "response_status IS NULL OR response_status BETWEEN 100 AND 599",
            name="ck_publishing_webhook_delivery_response_status",
        ),
    )

    id = Column(String(36), primary_key=True)
    subscription_id = Column(
        String(36),
        ForeignKey("publishing_webhook_subscriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id = Column(String(36), nullable=False)
    event_type = Column(String(80), nullable=False, index=True)
    payload_hash = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, server_default="pending", index=True)
    attempt_count = Column(Integer, nullable=False, server_default="0")
    response_status = Column(Integer, nullable=True)
    failure_code = Column(String(100), nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=True, index=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    subscription = relationship(
        "PublishingWebhookSubscription", back_populates="deliveries"
    )
