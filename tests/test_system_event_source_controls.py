from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect

from models.auth_models import User
from models.social_models import SystemEvent, SystemEventSourceControl
from jobs.migrate_system_event_source_controls import seed_default_controls, upgrade
from services.jwt_auth import create_access_token
from routers.government_feed import _admin_source_health
from services.system_events import (
    DEFAULT_SOURCE_DAILY_PUBLISH_CAP,
    SystemEventDraft,
    mark_sources_reconciled,
    publish_system_event,
    publish_system_events,
)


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

        assert mark_sources_reconciled(db_session, [SOURCE_TYPE]) == 1
        db_session.commit()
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
        assert source["suppression_reasons"] == {"daily_source_cap": 1}
        assert source["last_reconciled_at"] is not None
        assert source["last_event_seen_at"] is not None
        assert source["monitoring_mode"] == "scheduled"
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


def test_runtime_migration_adds_reconciliation_heartbeat_to_legacy_table():
    database = create_engine("sqlite://")
    with database.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE system_event_source_controls ("
            "source_type VARCHAR(80) PRIMARY KEY, "
            "source_label VARCHAR(160) NOT NULL, "
            "is_paused BOOLEAN NOT NULL DEFAULT 0, "
            "daily_publish_cap INTEGER)"
        )
        assert upgrade(connection) is True
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("system_event_source_controls")
        }
        assert "last_reconciled_at" in columns
        assert upgrade(connection) is False


def test_event_driven_sources_are_not_reported_as_stale(db_session):
    source_type = "community_petition"
    publish_system_event(
        db_session,
        _draft(
            "petition-launched:test-event-driven",
            "test-event-driven",
            event_type="petition_launched",
            source_type=source_type,
            source_label="WeThePeople community petition",
        ),
    )
    db_session.commit()
    try:
        source = next(
            item for item in _admin_source_health(db_session)
            if item["source_type"] == source_type
        )
        assert source["health"] == "event_driven"
        assert source["monitoring_mode"] == "event_driven"
        assert source["last_reconciled_at"] is None
        assert source["last_event_seen_at"] is not None
    finally:
        db_session.query(SystemEvent).filter_by(source_type=source_type).delete()
        db_session.query(SystemEventSourceControl).filter_by(source_type=source_type).delete()
        db_session.commit()


def test_new_sources_receive_a_safe_default_cap(db_session):
    source_type = "phase8_auto_control_test"
    drafts = [
        SystemEventDraft(
            event_key=f"phase8-auto-control:{index}",
            event_type="phase8_control_test",
            source_type=source_type,
            source_record_id=str(index),
            source_label="Phase 8 Auto-Control Test",
            source_url=f"https://example.test/auto-control/{index}",
            occurred_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
            payload={
                "label": "Phase 8 auto-control test",
                "headline": f"Auto-control test {index}",
                "summary": "Verifies safe defaults for newly discovered sources.",
            },
        )
        for index in range(DEFAULT_SOURCE_DAILY_PUBLISH_CAP + 1)
    ]

    try:
        rows = publish_system_events(db_session, drafts)
        db_session.commit()

        assert sum(row.publish_state == "published" for row in rows) == DEFAULT_SOURCE_DAILY_PUBLISH_CAP
        capped = [row for row in rows if row.publish_state == "suppressed"]
        assert len(capped) == 1
        assert capped[0].suppression_reason == "daily_source_cap"

        control = db_session.get(SystemEventSourceControl, source_type)
        assert control is not None
        assert control.is_paused is False
        assert control.daily_publish_cap == DEFAULT_SOURCE_DAILY_PUBLISH_CAP

        # An explicit unlimited administrator setting remains authoritative.
        control.daily_publish_cap = None
        unlimited = publish_system_event(
            db_session,
            SystemEventDraft(
                event_key="phase8-auto-control:unlimited",
                event_type="phase8_control_test",
                source_type=source_type,
                source_record_id="unlimited",
                source_label="Phase 8 Auto-Control Test",
                source_url="https://example.test/auto-control/unlimited",
                occurred_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
                payload={
                    "label": "Phase 8 auto-control test",
                    "headline": "Explicit unlimited control",
                    "summary": "Administrator overrides remain authoritative.",
                },
            ),
        )
        db_session.commit()
        assert unlimited.publish_state == "published"
    finally:
        db_session.query(SystemEvent).filter_by(source_type=source_type).delete()
        db_session.query(SystemEventSourceControl).filter_by(source_type=source_type).delete()
        db_session.commit()


def test_runtime_migration_seeds_existing_sources_without_overwriting_controls():
    database = create_engine("sqlite://")
    SystemEvent.__table__.create(bind=database)

    with database.begin() as connection:
        assert upgrade(connection) is True
        connection.execute(
            SystemEvent.__table__.insert().values(
                event_key="phase8-existing-source:first",
                event_type="phase8_control_test",
                source_type="phase8_existing_source",
                source_record_id="first",
                source_label="Existing Phase 8 Source",
                source_url="https://example.test/existing-source/first",
                publish_state="published",
                backfill_status="live",
                payload_json="{}",
                occurred_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
            )
        )

        assert seed_default_controls(connection) == 1
        assert seed_default_controls(connection) == 0
        control_table = SystemEventSourceControl.__table__
        cap = connection.execute(
            control_table.select().where(
                control_table.c.source_type == "phase8_existing_source"
            )
        ).mappings().one()["daily_publish_cap"]
        assert cap == DEFAULT_SOURCE_DAILY_PUBLISH_CAP

        connection.execute(
            control_table.update()
            .where(control_table.c.source_type == "phase8_existing_source")
            .values(daily_publish_cap=None)
        )
        assert seed_default_controls(connection) == 0
        preserved_cap = connection.execute(
            control_table.select().where(
                control_table.c.source_type == "phase8_existing_source"
            )
        ).mappings().one()["daily_publish_cap"]
        assert preserved_cap is None
