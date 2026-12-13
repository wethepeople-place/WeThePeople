from datetime import datetime, timezone

from models.social_models import SystemEvent
from services.controlled_system_event_backfill import _apply_publication_guards
from services.system_events import SystemEventDraft, publish_system_events


def _draft(key: str, event_type: str, importance: int) -> SystemEventDraft:
    return SystemEventDraft(
        event_key=key, event_type=event_type, source_type="test_source",
        source_record_id=key, source_label="Official test source",
        source_url="https://example.gov/source", occurred_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        importance=importance, publish_state="published", backfill_status="backfilled",
        payload={"headline": key, "summary": key, "label": "Test"},
    )


def test_controlled_backfill_caps_only_new_public_events(db_session):
    publish_system_events(db_session, [_draft("existing:1", "state_bill_update", 10)])
    db_session.commit()
    existing_keys = {"existing:1"}
    publish_system_events(db_session, [
        _draft("new:a1", "regulatory_comment", 80),
        _draft("new:a2", "regulatory_comment", 90),
        _draft("new:b1", "state_bill_update", 70),
        _draft("new:b2", "state_bill_update", 95),
    ])

    result = _apply_publication_guards(
        db_session, existing_keys=existing_keys,
        max_public_per_type=1, max_public_total=1,
    )

    assert result["created"] == 4
    assert result["published"] == 1
    assert result["published_event_keys"] == ["new:b2"]
    assert db_session.query(SystemEvent).filter_by(event_key="existing:1").one().publish_state == "published"
    assert db_session.query(SystemEvent).filter_by(event_key="new:a2").one().suppression_reason == "controlled_backfill_total_limit"
    assert db_session.query(SystemEvent).filter_by(event_key="new:a1").one().suppression_reason == "controlled_backfill_type_limit"

