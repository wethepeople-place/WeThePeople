from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect

from models.auth_models import User
from models.social_models import SystemEvent, SystemEventSourceControl
from jobs.migrate_system_event_source_controls import upgrade
from services.jwt_auth import create_access_token
from services.system_events import SystemEventDraft, publish_system_event


SOURCE_TYPE = "phase8_control_test"


def _draft(event_key: str, record_id: str, **overrides) -> SystemEventDraft:
    values = {
        "event_key": event_key,
        "event_type": "phase8_control_test",
        "source_type": SOURCE_TYPE,
        "source_record_id": record_id,
        "source_label": "Phase 8 Test Source",
        "source_url": f"https://example.test/events/{record_id}",
        "occurred_at": datetime(2026, 12, 13, tzinfo=timezone.utc),
        "payload": {
            "label": "Phase 8 control test",
            "headline": f"Control test {record_id}",
            "summary": "Verifies publication guardrails.",
        },
    }
    values.update(overrides)
    return SystemEventDraft(**values)


def test_admin_source_controls_pause_cap_and_republish_eligible_events(client, db_session):
    admin = User(
        email="phase8-controls-admin@example.test",
        hashed_password="not-used",
        display_name="Phase 8 Controls Admin",
        role="admin",
    )
    db_session.add(admin)
    seed = publish_system_event(
        db_session,
        _draft(
            "phase8-control:first",
            "first",
            publish_state="suppressed",
            suppression_reason="test_seed",
        ),
    )
    db_session.commit()
    token = create_access_token({"sub": admin.email, "role": admin.role, "user_id": admin.id})
    headers = {"Authorization": f"Bearer {token}"}

    try:
        paused = client.put(
            f"/feed/government/admin/sources/{SOURCE_TYPE}",
            json={"is_paused": True, "daily_publish_cap": 5},
            headers=headers,
        )
        assert paused.status_code == 200
        assert paused.json()["health"] == "paused"
        assert paused.json()["daily_publish_cap"] == 5

        publish_system_event(db_session, _draft("phase8-control:first", "first"))
        db_session.commit()
        db_session.refresh(seed)
        assert seed.publish_state == "suppressed"
        assert seed.suppression_reason == "source_paused"

        resumed = client.put(
            f"/feed/government/admin/sources/{SOURCE_TYPE}",
            json={"is_paused": False, "daily_publish_cap": 1},
            headers=headers,
        )
        assert resumed.status_code == 200

        publish_system_event(db_session, _draft("phase8-control:first", "first"))
        second = publish_system_event(db_session, _draft("phase8-control:second", "second"))
        db_session.commit()
        db_session.refresh(seed)
        db_session.refresh(second)
        assert seed.publish_state == "published"
        assert seed.suppression_reason is None
        assert second.publish_state == "suppressed"
        assert second.suppression_reason == "daily_source_cap"

        client.put(
            f"/feed/government/admin/sources/{SOURCE_TYPE}",
            json={"is_paused": True, "daily_publish_cap": 1},
            headers=headers,
        )
        publish_system_event(db_session, _draft("phase8-control:first", "first"))
        db_session.commit()
        db_session.refresh(seed)
        assert seed.publish_state == "published"

        ledger = client.get(
            "/feed/government/admin/posts",
            params={"source_type": SOURCE_TYPE},
            headers=headers,
        )
        assert ledger.status_code == 200
        source = next(item for item in ledger.json()["sources"] if item["source_type"] == SOURCE_TYPE)
        assert source["is_paused"] is True
        assert source["daily_publish_cap"] == 1
        assert source["published"] == 1
        assert source["suppressed"] == 1
        assert "first_seen_at" in ledger.json()["items"][0]
    finally:
        db_session.query(SystemEvent).filter_by(source_type=SOURCE_TYPE).delete()
        db_session.query(SystemEventSourceControl).filter_by(source_type=SOURCE_TYPE).delete()
        db_session.delete(admin)
        db_session.commit()


def test_runtime_migration_is_idempotent_for_existing_databases():
    database = create_engine("sqlite://")
    with database.begin() as connection:
        assert upgrade(connection) is True
        assert upgrade(connection) is False
        assert "system_event_source_controls" in inspect(connection).get_table_names()
