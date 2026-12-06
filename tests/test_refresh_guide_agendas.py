from sqlalchemy.orm import sessionmaker

from jobs.refresh_guide_agendas import refresh_agenda_snapshots
from models.database import Bill
from models.issue_models import AgendaGuideSnapshot, Issue


def test_refresh_indexes_every_live_agenda(engine):
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.query(AgendaGuideSnapshot).filter(
            AgendaGuideSnapshot.issue_slug == "daily-scan-test"
        ).delete()
        db.query(Bill).filter(Bill.bill_id == "s9876-119").delete()
        db.query(Issue).filter(Issue.slug == "daily-scan-test").delete()
        db.add(Issue(
            slug="daily-scan-test",
            title="Daily Scan Test",
            summary="A community agenda used to verify automatic freshness scans.",
        ))
        db.add(Bill(
            bill_id="s9876-119",
            congress=119,
            bill_type="s",
            bill_number=9876,
            title="Daily Scan Test Act",
            latest_action_text="Introduced in the Senate.",
        ))
        db.commit()

        counts = refresh_agenda_snapshots(db)
        snapshot = db.get(AgendaGuideSnapshot, "daily-scan-test")

        assert counts["agendas"] >= 1
        assert snapshot is not None
        assert snapshot.bill_count == 1
        assert "s9876-119" in snapshot.snapshot_json
        assert snapshot.refreshed_at is not None

        db.delete(snapshot)
        db.query(Bill).filter(Bill.bill_id == "s9876-119").delete()
        db.query(Issue).filter(Issue.slug == "daily-scan-test").delete()
        db.commit()


def test_daily_agenda_refresh_is_registered():
    from jobs.scheduler import JOB_MAP

    job = JOB_MAP["refresh_guide_agendas"]
    assert job.interval_hours == 24
    assert job.script == "jobs/refresh_guide_agendas.py"
