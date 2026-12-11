from datetime import datetime, timezone

from models.database import Action, Bill, BillAction, SourceDocument, TrackedMember, Vote
from models.issue_models import Issue, IssueBill
from routers.government_feed import _feed_bill_summary, classify_bill_action
from utils.bill_lifecycle import bill_lifecycle_context
from utils.vote_legislation import vote_bill_reference


def test_bill_action_classifier_keeps_milestones_and_drops_clerical_updates():
    bill = Bill(
        bill_id="hr9001-999",
        congress=999,
        bill_type="hr",
        bill_number=9001,
        status_bucket="passed_house",
    )
    introduced = BillAction(
        bill_id=bill.bill_id,
        action_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        action_text="Introduced in House",
        action_code="Intro-H",
    )
    clerical = BillAction(
        bill_id=bill.bill_id,
        action_date=datetime(2026, 12, 2, tzinfo=timezone.utc),
        action_text="Text of measure as introduced",
        action_code="",
    )

    assert classify_bill_action(introduced, bill) == ("bill_introduced", "Bill introduced", 55)
    assert classify_bill_action(clerical, bill) is None


def test_bill_lifecycle_context_handles_concurrent_resolution_after_house_vote():
    status, next_step = bill_lifecycle_context("passed_house", "hconres")

    assert status == "Passed the House"
    assert "Senate must consider" in next_step
    assert "do not go to the President" in next_step


def test_feed_bill_summary_uses_cached_grounded_points_when_crs_is_missing():
    bill = Bill(
        bill_id="hr9002-999",
        congress=999,
        bill_type="hr",
        bill_number=9002,
        metadata_json={
            "ai_summary_points": [
                "Creates a pilot grant program for qualifying local governments.",
                "Requires annual public reports on awarded grants.",
            ],
        },
    )

    assert _feed_bill_summary(bill) == (
        "Creates a pilot grant program for qualifying local governments.\n"
        "Requires annual public reports on awarded grants."
    )


def test_vote_bill_reference_recovers_legacy_vote_metadata():
    vote = Vote(
        congress=119,
        chamber="house",
        vote_session=2,
        roll_number=341,
        metadata_json={
            "legislationType": "HRES",
            "legislationNumber": "938",
            "legislationUrl": "https://api.congress.gov/v3/bill/119/hres/938",
        },
    )

    assert vote_bill_reference(vote) == (119, "HRES", 938)


def test_vote_bill_reference_recovers_congress_page_url():
    vote = Vote(
        congress=119,
        chamber="house",
        vote_session=2,
        roll_number=342,
        metadata_json={
            "legislationUrl": "https://www.congress.gov/bill/119th-congress/house-resolution/939",
        },
    )

    assert vote_bill_reference(vote) == (119, "HRES", 939)


def test_official_feed_projects_bill_and_member_records_once(client, db_session):
    source = SourceDocument(
        url="https://www.congress.gov/bill/999th-congress/house-bill/9001",
        publisher="Congress.gov",
        retrieved_at=datetime.now(timezone.utc),
    )
    issue = Issue(slug="official-feed-test", title="Official Feed Test")
    bill = Bill(
        bill_id="hr9001-999",
        congress=999,
        bill_type="hr",
        bill_number=9001,
        title="Official Feed Test Act",
        summary_text=(
            "Creates grants for cities that approve more affordable housing. "
            "Requires public reporting on how grant money is spent."
        ),
        status_bucket="introduced",
        latest_action_text="Introduced in House",
        latest_action_date=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )
    member = TrackedMember(
        person_id="official_feed_member",
        bioguide_id="Z999999",
        display_name="Test Representative",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
    )
    db_session.add_all([source, issue, bill, member])
    db_session.flush()
    link = IssueBill(issue_slug=issue.slug, bill_id=bill.bill_id, phase="current", source_id=source.id)
    milestone = BillAction(
        bill_id=bill.bill_id,
        action_date=datetime(2026, 12, 10, tzinfo=timezone.utc),
        action_text="Introduced in House",
        action_code="Intro-H",
        dedupe_hash="official-feed-test-intro",
    )
    sponsor = Action(
        person_id=member.person_id,
        source_id=source.id,
        title=bill.title,
        summary="Sponsored bill: HR 9001",
        date=datetime(2026, 12, 10, tzinfo=timezone.utc),
        action_type="Sponsored",
        bill_congress=999,
        bill_type="HR",
        bill_number=9001,
    )
    db_session.add_all([link, milestone, sponsor])
    db_session.commit()

    try:
        response = client.get("/feed/government", params={"issue_slug": issue.slug, "limit": 10})
        assert response.status_code == 200
        payload = response.json()
        ids = [item["id"] for item in payload["items"]]
        assert len(ids) == len(set(ids))
        assert {item["event_type"] for item in payload["items"]} >= {"bill_introduced", "member_sponsored"}
        assert all(item["issue"] == {"slug": issue.slug, "title": issue.title} for item in payload["items"])
        assert all(item["bill_summary"] == bill.summary_text for item in payload["items"])
        assert all(item["source_url"].startswith("https://") for item in payload["items"])

        db_session.delete(link)
        db_session.commit()
        response = client.get("/feed/government", params={"issue_slug": "legislation", "limit": 24})
        assert response.status_code == 200
        related = [item for item in response.json()["items"] if item["bill_id"] == bill.bill_id]
        assert related
        assert all(item["issue"] == {"slug": "legislation", "title": "Legislation"} for item in related)
    finally:
        db_session.query(Action).filter(Action.person_id == member.person_id).delete(synchronize_session=False)
        db_session.query(BillAction).filter(BillAction.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.query(IssueBill).filter(IssueBill.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.delete(member)
        db_session.delete(bill)
        db_session.delete(issue)
        db_session.delete(source)
        db_session.commit()


