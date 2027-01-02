import sys
from datetime import datetime, timezone

import pytest
from requests.exceptions import ChunkedEncodingError, ReadTimeout

from jobs.sync_congress_legislation import (
    CongressClient,
    HARD_MAX_DETAIL_BILLS,
    TimeBudgetExhausted,
    classify_status,
    configured_congress,
    congress_for_date,
    main,
    run,
)
from models.database import Bill, BillAction, MemberBillGroundTruth


def test_congress_client_retries_interrupted_responses(monkeypatch):
    outcomes = iter((ReadTimeout("first read"), ChunkedEncodingError("second read"), Response({"bills": []})))
    delays = []
    monkeypatch.setattr("jobs.sync_congress_legislation.time.sleep", delays.append)

    class InterruptedHTTP:
        def get(self, url, params, timeout):
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    client = CongressClient("secret", delay=0, session=InterruptedHTTP())
    assert client.get("/bill/119") == {"bills": []}
    assert client.requests_made == 3
    assert delays == [1, 2]


class Response:
    status_code = 200
    text = ""

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class FakeHTTP:
    def __init__(self):
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((url, params))
        path = url.removeprefix("https://api.congress.gov/v3")
        payloads = {
            "/bill/119": {"bills": [{"congress": 119, "type": "S", "number": "3270", "title": "A postal facility bill", "updateDate": "2026-08-06", "latestAction": {"actionDate": "2026-08-06", "text": "Committee on Homeland Security and Governmental Affairs. Ordered to be reported favorably."}}], "pagination": {"count": 1}},
            "/bill/119/s/3270": {"bill": {"congress": 119, "type": "S", "number": "3270", "title": "A postal facility bill", "introducedDate": "2025-11-20", "updateDate": "2026-08-06", "policyArea": {"name": "Government Operations and Politics"}, "sponsors": [{"bioguideId": "V000128", "fullName": "Sen. Van Hollen"}], "latestAction": {"actionDate": "2026-08-06", "text": "Committee on Homeland Security and Governmental Affairs. Ordered to be reported favorably."}}},
            "/bill/119/s/3270/actions": {"actions": [{"actionDate": "2025-11-20", "text": "Read twice and referred to the Committee on Homeland Security and Governmental Affairs.", "actionCode": "IntroReferral"}, {"actionDate": "2026-08-06", "text": "Committee on Homeland Security and Governmental Affairs. Ordered to be reported favorably."}, {"actionDate": "2026-08-06", "text": "Committee on Homeland Security and Governmental Affairs. Ordered to be reported favorably."}], "pagination": {"count": 3}},
            "/bill/119/s/3270/cosponsors": {"cosponsors": [{"bioguideId": "A000055", "fullName": "Sen. Alsobrooks"}], "pagination": {"count": 1}},
            "/bill/119/s/3270/summaries": {"summaries": [{"actionDate": "2025-11-20", "updateDate": "2025-11-21", "text": "<p>Designates a postal facility.</p>"}]},
            "/bill/119/s/3270/subjects": {"subjects": {"legislativeSubjects": [{"name": "Postal facilities"}], "policyArea": {"name": "Government Operations and Politics"}}},
            "/bill/119/s/3270/text": {"textVersions": [{"date": "2025-11-20", "formats": [{"type": "Formatted Text", "url": "https://www.congress.gov/119/bills/s3270/BILLS-119s3270is.htm"}]}]},
        }
        return Response(payloads[path])


class ManyBillsHTTP:
    def __init__(self, count=3):
        self.calls = []
        self.count = count

    def get(self, url, params, timeout):
        self.calls.append((url, params))
        path = url.removeprefix("https://api.congress.gov/v3")
        if path == "/bill/119":
            bills = [
                {
                    "congress": 119,
                    "type": "HR",
                    "number": str(number),
                    "title": f"Bill {number}",
                    "updateDate": "2026-12-01",
                }
                for number in range(1, self.count + 1)
            ]
            return Response({"bills": bills, "pagination": {"count": len(bills)}})

        match = path.split("/")
        number = int(match[4])
        suffix = "/".join(match[5:])
        if not suffix:
            return Response({"bill": {
                "congress": 119,
                "type": "HR",
                "number": str(number),
                "title": f"Bill {number}",
                "introducedDate": "2026-01-01",
                "updateDate": "2026-12-01",
                "sponsors": [],
            }})
        if suffix == "actions":
            return Response({"actions": [], "pagination": {"count": 0}})
        if suffix == "cosponsors":
            return Response({"cosponsors": [], "pagination": {"count": 0}})
        if suffix == "summaries":
            return Response({"summaries": []})
        if suffix == "subjects":
            return Response({"subjects": {"legislativeSubjects": []}})
        if suffix == "text":
            return Response({"textVersions": []})
        raise AssertionError(path)


def test_classifies_committee_and_bicameral_passage():
    status, reason = classify_status([{"text": "Committee ordered the bill reported favorably."}])
    assert status == "passed_committee"
    assert "reported" in reason
    status, _ = classify_status([{"text": "Passed House without objection."}, {"text": "Passed Senate with an amendment."}])
    assert status == "passed_both"


def test_congress_rollover_uses_january_third(monkeypatch):
    monkeypatch.delenv("WTP_CURRENT_CONGRESS", raising=False)
    assert congress_for_date(datetime(2027, 1, 2, 23, 59, tzinfo=timezone.utc)) == 119
    assert congress_for_date(datetime(2027, 1, 3, 0, 0, tzinfo=timezone.utc)) == 119
    assert congress_for_date(datetime(2027, 1, 3, 17, tzinfo=timezone.utc)) == 120
    assert configured_congress(datetime(2028, 6, 1, tzinfo=timezone.utc)) == 120


def test_congress_override_wins(monkeypatch):
    monkeypatch.setenv("WTP_CURRENT_CONGRESS", "121")
    assert configured_congress(datetime(2027, 1, 3, tzinfo=timezone.utc)) == 121


def test_disabled_production_sync_fails_loudly(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["sync_congress_legislation.py"])
    monkeypatch.setenv("WTP_ENV", "production")
    monkeypatch.delenv("WTP_ENABLE_CONGRESS_LEGISLATION_SYNC", raising=False)
    assert main() == 3


def test_full_sync_is_authoritative_and_idempotent(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'legislation-staging.db'}"
    fake = FakeHTTP()
    first = run(db_url, CongressClient("secret", delay=0, session=fake), congress=119)
    assert first["status"] == "success"
    assert first["created"] == 1

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    with Session(create_engine(db_url)) as db:
        bill = db.get(Bill, "s3270-119")
        assert bill.summary_text == "Designates a postal facility."
        assert bill.status_bucket == "passed_committee"
        assert bill.introduced_date.isoformat().startswith("2025-11-20")
        assert bill.subjects_json == ["Postal facilities"]
        assert bill.metadata_json["congress_sync"]["content_sha256"]
        assert db.query(BillAction).filter_by(bill_id="s3270-119").count() == 2
        assert db.query(MemberBillGroundTruth).filter_by(bill_id="s3270-119").count() == 2

    from sqlalchemy.orm import sessionmaker
    from routers import politics_bills
    monkeypatch.setattr(politics_bills, "SessionLocal", sessionmaker(bind=create_engine(db_url)))
    listing = politics_bills.list_bills(limit=25, offset=0, status=None, chamber=None, q=None)
    assert listing["source"] == "Congress.gov API"
    assert listing["dataset_updated_at"]
    assert listing["bills"][0]["source_retrieved_at"]
    detail = politics_bills.get_bill("s3270-119")
    assert detail["summary_source"] == "crs"
    assert detail["source_content_sha256"]
    assert detail["source_completeness"]["actions"] is True

    second_fake = FakeHTTP()
    second = run(db_url, CongressClient("secret", delay=0, session=second_fake), congress=119)
    assert second["unchanged"] == 1
    assert len(second_fake.calls) == 1


@pytest.mark.parametrize("enforce", [False, True])
def test_refresh_preserves_reviewed_referral(tmp_path, enforce):
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from jobs.sync_congress_legislation import commit_bill
    from models.committee_models import Committee
    from models.database import SourceDocument
    from models.issue_models import BillCommitteeReferral

    url = f"sqlite:///{tmp_path / 'referral.db'}"
    client = CongressClient("secret", delay=0, session=FakeHTTP())
    run(url, client, congress=119)
    with Session(create_engine(url)) as db:
        db.execute(text(f"PRAGMA foreign_keys={int(enforce)}"))
        original = db.query(BillAction).filter_by(action_code="IntroReferral").one()
        original_id = original.id
        # The reviewed fixture loader uses a different deduplication key.
        original.dedupe_hash = "reviewed-fixture"
        db.add(BillCommitteeReferral(
            bill_id=original.bill_id, referred_at=original.action_date.date(),
            committee=Committee(thomas_id="demo", name="Example", chamber="senate"),
            source=SourceDocument(url="https://example.org/source"), bill_action=original,
        ))
        db.commit()
        item = dict(congress=119, type="S", number=3270)
        for _ in range(2):
            commit_bill(db, client, item, True)
            referral = db.query(BillCommitteeReferral).one()
            assert referral.bill_action_id == original_id
            assert referral.bill_action.dedupe_hash == "reviewed-fixture"
            assert referral.bill_action.action_code == "IntroReferral"
            assert db.query(BillAction).count() == 2
            assert not db.execute(text("PRAGMA foreign_key_check(bill_committee_referrals)")).all()


@pytest.mark.parametrize("enforce", [False, True])
def test_reviewed_referrals_survive_feed_changes(enforce):
    import json
    import re
    from datetime import date
    from pathlib import Path
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from jobs.sync_congress_legislation import sync_bill
    from models.committee_models import Committee
    from models.database import Base, SourceDocument
    from models.issue_models import BillCommitteeReferral

    class Feed:
        def get(self, path):
            return {"bill": {"congress": 119, "title": "Test bill"}}

        def paged(self, path, key):
            return self.actions if key == "actions" else []

    feed = Feed()
    fixture = Path(__file__).resolve().parents[1] / "data/housing_rent_reviewed_evidence.json"
    bills = [b for b in json.loads(fixture.read_text(encoding="utf8"))["bills"]
             if b["committee_referrals"]]
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.execute(text(f"PRAGMA foreign_keys={int(enforce)}"))
        committees = {}
        cases = []
        for bill in bills:
            kind, number, congress = re.fullmatch(r"([a-z]+)(\d+)-(\d+)", bill["bill_id"]).groups()
            item = dict(type=kind, number=number, congress=congress)
            refs = bill["committee_referrals"]
            feed.actions = [dict(actionDate=r["action_date"][:10], text=r["action_text"],
                                 actionCode=r.get("action_code")) for r in refs]
            sync_bill(db, feed, item, refresh_all=True)
            action = db.query(BillAction).filter_by(bill_id=bill["bill_id"]).one()
            source = SourceDocument(url=refs[0]["source_url"])
            for ref in refs:
                key = ref["thomas_id"]
                if key not in committees:
                    committees[key] = Committee(thomas_id=key, name=ref["name"], chamber=ref["chamber"])
                db.add(BillCommitteeReferral(
                    committee=committees[key], source=source, bill_id=bill["bill_id"],
                    referred_at=date.fromisoformat(ref["referred_at"]), bill_action=action))
            cases.append((item, feed.actions))
        db.commit()

        def links():
            return sorted((r.id, r.bill_id, r.committee_thomas_id, r.source_id,
                           r.bill_action_id, r.bill_action.action_text)
                          for r in db.query(BillCommitteeReferral))

        expected = links()
        assert len(expected) == 7 and len(cases) == 6
        for mode in ("repeat", "omitted", "formatting", "repeat"):
            for item, actions in cases:
                feed.actions = actions
                if mode == "omitted":
                    feed.actions = []
                elif mode == "formatting":
                    feed.actions = [dict(a, text=a["text"].rstrip(".").upper()) for a in actions]
                sync_bill(db, feed, item, refresh_all=True)
            db.commit()
            assert links() == expected
            assert db.query(BillAction).count() == 6
            assert not db.execute(text("PRAGMA foreign_key_check")).all()


def test_detail_budget_checkpoints_and_next_run_resumes(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'legislation-staging.db'}"

    first = run(
        db_url,
        CongressClient("secret", delay=0, session=ManyBillsHTTP()),
        congress=119,
        max_detail_bills=2,
    )
    assert first["status"] == "checkpoint"
    assert first["indexed"] == 3
    assert first["detail_attempted"] == 2
    assert first["created"] == 2
    assert "bill detail budget 2 exhausted" in first["failures"][0]["error"]

    second = run(
        db_url,
        CongressClient("secret", delay=0, session=ManyBillsHTTP()),
        congress=119,
        max_detail_bills=2,
    )
    assert second["status"] == "success"
    assert second["unchanged"] == 2
    assert second["detail_attempted"] == 1
    assert second["created"] == 1


def test_wall_clock_budget_stops_before_another_request(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("jobs.sync_congress_legislation.time.monotonic", lambda: now[0])
    fake = ManyBillsHTTP(count=1)
    client = CongressClient("secret", delay=0, session=fake)
    client.start_time_budget(60)
    now[0] = 161.0

    with pytest.raises(TimeBudgetExhausted):
        client.get("/bill/119")
    assert fake.calls == []


def test_run_rejects_more_than_hard_bill_ceiling(tmp_path):
    with pytest.raises(ValueError, match="max_detail_bills"):
        run(
            f"sqlite:///{tmp_path / 'legislation-staging.db'}",
            CongressClient("secret", delay=0, session=ManyBillsHTTP(count=1)),
            congress=119,
            max_detail_bills=HARD_MAX_DETAIL_BILLS + 1,
        )

