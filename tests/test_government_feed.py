from datetime import datetime, timezone

from models.auth_models import User
from models.database import Action, Bill, BillAction, SourceDocument, TrackedMember
from models.issue_models import Issue, IssueBill
from routers.government_feed import classify_bill_action
from services.jwt_auth import create_access_token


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
        assert related == []
    finally:
        db_session.query(Action).filter(Action.person_id == member.person_id).delete(synchronize_session=False)
        db_session.query(BillAction).filter(BillAction.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.query(IssueBill).filter(IssueBill.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.delete(member)
        db_session.delete(bill)
        db_session.delete(issue)
        db_session.delete(source)
        db_session.commit()

def test_connected_vehicle_post_requires_ai_safety_and_is_visible_in_admin_feed(client, db_session):
    source = SourceDocument(
        url="https://www.congress.gov/bill/999th-congress/house-bill/8730",
        publisher="Congress.gov",
        retrieved_at=datetime.now(timezone.utc),
    )
    issue = db_session.get(Issue, "ai-safety")
    created_issue = issue is None
    if issue is None:
        issue = Issue(
            slug="ai-safety",
            title="AI Safety",
            summary="Artificial intelligence, automated systems, cybersecurity, and related technology safety.",
        )
    bill = Bill(
        bill_id="hr8730-999",
        congress=999,
        bill_type="hr",
        bill_number=8730,
        title="Connected Vehicle Security Act of 2026",
        summary_text="Prohibits unsafe connected vehicle systems and strengthens cybersecurity requirements.",
        policy_area="Computers and Information Technology",
        status_bucket="passed_house",
        latest_action_text="Passed House",
        latest_action_date=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )
    milestone = BillAction(
        bill_id=bill.bill_id,
        action_date=datetime(2026, 12, 9, tzinfo=timezone.utc),
        action_text="Passed House without objection.",
        action_code="H8D",
        dedupe_hash="connected-vehicle-security-passed-house",
    )
    admin = User(
        email="system-posts-admin@example.test",
        hashed_password="test",
        display_name="System Posts Admin",
        role="admin",
    )
    db_session.add_all([source, issue, bill, milestone, admin])
    db_session.commit()

    try:
        public = client.get("/feed/government", params={"issue_slug": "ai-safety", "limit": 24})
        assert public.status_code == 200
        post = next(item for item in public.json()["items"] if item["bill_id"] == bill.bill_id)
        assert post["headline"] == "H.R. 8730: Connected Vehicle Security Act of 2026"
        assert post["issue"] == {"slug": "ai-safety", "title": "AI Safety"}
        assert all(item["issue"]["slug"] != "legislation" for item in public.json()["items"])

        assert client.get("/feed/government/admin/posts").status_code == 401
        token = create_access_token({"sub": admin.email, "role": "admin", "user_id": admin.id})
        admin_feed = client.get(
            "/feed/government/admin/posts",
            params={"q": "Connected Vehicle", "issue_slug": "ai-safety"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert admin_feed.status_code == 200
        payload = admin_feed.json()
        assert payload["total"] == 1
        assert payload["items"][0]["id"] == f"bill-action:{milestone.id}"
        assert payload["items"][0]["issue"]["title"] == "AI Safety"
    finally:
        db_session.query(BillAction).filter(BillAction.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.query(IssueBill).filter(IssueBill.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.delete(admin)
        db_session.delete(bill)
        db_session.delete(source)
        if created_issue:
            db_session.delete(issue)
        db_session.commit()

