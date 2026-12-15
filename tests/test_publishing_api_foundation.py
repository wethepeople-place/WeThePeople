import hashlib
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models.auth_models  # noqa: F401 -- register user foreign keys
from models.database import Base
from models.publishing_api_models import (
    PublishingIdempotencyRecord,
    PublishingOAuthClient,
    PublishingPartner,
    PublishingWebhookDelivery,
    PublishingWebhookSubscription,
)


NOW = datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc)


@pytest.fixture()
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        yield db


def _partner(session):
    partner = PublishingPartner(
        id=str(uuid4()),
        slug=f"partner-{uuid4().hex[:10]}",
        display_name="Private test partner",
    )
    session.add(partner)
    session.commit()
    session.refresh(partner)
    return partner


def test_foundation_tables_exist_and_persist_no_raw_credentials(session):
    tables = set(inspect(session.bind).get_table_names())
    assert {
        "publishing_partners",
        "publishing_oauth_clients",
        "publishing_idempotency_records",
        "publishing_webhook_subscriptions",
        "publishing_webhook_deliveries",
    } <= tables

    client_columns = {column.name for column in PublishingOAuthClient.__table__.columns}
    assert "client_secret" not in client_columns
    assert "client_secret_hash" in client_columns
    subscription_columns = {
        column.name for column in PublishingWebhookSubscription.__table__.columns
    }
    assert "signing_secret" not in subscription_columns
    assert "signing_key_version" in subscription_columns
    delivery_columns = {
        column.name for column in PublishingWebhookDelivery.__table__.columns
    }
    assert "payload" not in delivery_columns
    assert "payload_hash" in delivery_columns


def test_clients_and_subscriptions_fail_closed_until_separately_activated(session):
    partner = _partner(session)
    client = PublishingOAuthClient(
        id=str(uuid4()),
        partner_id=partner.id,
        client_id="postiz-private-staging",
        client_secret_hash="$2b$12$hash-only-not-a-credential",
        redirect_uris=json.dumps(["https://staging.invalid/oauth/callback"]),
        allowed_scopes=json.dumps(["publishing:read"]),
        grant_types=json.dumps(["authorization_code"]),
    )
    subscription = PublishingWebhookSubscription(
        id=str(uuid4()),
        partner_id=partner.id,
        target_url="https://staging.invalid/webhooks/politicsgram",
        event_types=json.dumps(["post.published"]),
    )
    session.add_all((client, subscription))
    session.commit()
    session.refresh(client)
    session.refresh(subscription)

    assert partner.status == "pending"
    assert client.status == "disabled"
    assert subscription.status == "disabled"


def test_idempotency_uses_hashes_and_is_unique_per_partner_operation(session):
    partner = _partner(session)
    raw_key = "private-idempotency-key-never-store"
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    values = dict(
        partner_id=partner.id,
        operation="createPost",
        key_hash=key_hash,
        request_hash=hashlib.sha256(b"request-body").hexdigest(),
        expires_at=NOW + timedelta(hours=24),
    )
    session.add(PublishingIdempotencyRecord(id=str(uuid4()), **values))
    session.commit()

    stored = session.query(PublishingIdempotencyRecord).one()
    assert stored.key_hash == key_hash
    assert raw_key not in repr(stored.__dict__)

    session.add(PublishingIdempotencyRecord(id=str(uuid4()), **values))
    with pytest.raises(IntegrityError):
        session.commit()


def test_webhook_delivery_deduplicates_events_and_bounds_retries(session):
    partner = _partner(session)
    subscription = PublishingWebhookSubscription(
        id=str(uuid4()),
        partner_id=partner.id,
        target_url="https://staging.invalid/webhooks/politicsgram",
        event_types=json.dumps(["upload.ready"]),
    )
    session.add(subscription)
    session.commit()

    event_id = str(uuid4())
    values = dict(
        subscription_id=subscription.id,
        event_id=event_id,
        event_type="upload.ready",
        payload_hash=hashlib.sha256(b"canonical-event-envelope").hexdigest(),
    )
    session.add(PublishingWebhookDelivery(id=str(uuid4()), **values))
    session.commit()

    session.add(PublishingWebhookDelivery(id=str(uuid4()), **values))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    invalid = PublishingWebhookDelivery(
        id=str(uuid4()),
        subscription_id=subscription.id,
        event_id=str(uuid4()),
        event_type="upload.failed",
        payload_hash=hashlib.sha256(b"failure-event").hexdigest(),
        attempt_count=21,
    )
    session.add(invalid)
    with pytest.raises(IntegrityError):
        session.commit()
