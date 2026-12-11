from datetime import datetime, timezone

import pytest

from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event


def _draft(**overrides):
    values = {
        "event_key": "bill-action:9001",
        "event_type": "bill_introduced",
        "source_type": "bill_action",
        "source_record_id": "9001",
        "source_label": "Congress.gov",
        "source_url": "https://www.congress.gov/bill/999th-congress/house-bill/9001",
        "occurred_at": datetime(2026, 12, 10, tzinfo=timezone.utc),
        "payload": {"headline": "Original headline"},
        "backfill_status": "backfilled",
        "importance": 55,
        "bill_id": "hr9001-999",
    }
    values.update(overrides)
    return SystemEventDraft(**values)


def test_system_event_publisher_is_idempotent_and_preserves_public_key(db_session):
    first = publish_system_event(db_session, _draft())
    db_session.commit()
    first_id = first.id
    first_published_at = first.published_at

    second = publish_system_event(
        db_session,
        _draft(payload={"headline": "Corrected headline"}, backfill_status="live"),
    )
    db_session.commit()

    assert second.id == first_id
    assert second.event_key == "bill-action:9001"
    assert second.payload_json == '{"headline":"Corrected headline"}'
    assert second.backfill_status == "live"
    assert second.published_at == first_published_at
    assert db_session.query(SystemEvent).filter_by(event_key="bill-action:9001").count() == 1

    db_session.delete(second)
    db_session.commit()


def test_suppressed_event_requires_an_auditable_reason(db_session):
    with pytest.raises(ValueError, match="suppression_reason"):
        publish_system_event(db_session, _draft(publish_state="suppressed"))
