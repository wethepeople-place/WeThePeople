from datetime import datetime, timedelta, timezone

from sqlalchemy import event

from models.auth_models import User
from models.database import Action, Bill, BillAction, MemberVote, SourceDocument, TrackedMember, Vote
from models.feed_models import FeedImpression
from models.issue_models import Issue, IssueBill
from models.social_models import GovernmentFeedBookmark, GovernmentFeedComment, GovernmentFeedReaction, SystemEvent
from routers.government_feed import _feed_bill_summary, _hydrate_published_events, classify_bill_action
from services.government_system_events import (
    _bill_action_event_key,
    _stable_key_from_legacy_payload,
    _member_vote_event_key,
    backfill_government_events,
    migrate_legacy_government_event_ids,
    refresh_vote_system_events,
)
from services.jwt_auth import create_access_token
from services.system_events import SystemEventDraft, publish_system_event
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


def test_duplicate_senate_action_is_listed_once_and_old_links_still_work(client, db_session):
    occurred = datetime(2026, 12, 17, tzinfo=timezone.utc)
    bill_id = "s2440-999"
    summaries = [
        "Passed Senate with an amendment by Unanimous Consent.",
        "Passed/agreed to in Senate: Passed Senate with an amendment by Unanimous Consent.",
        "Passed Senate by recorded vote.",
    ]
    keys = [_bill_action_event_key(BillAction(bill_id=bill_id, action_date=occurred, action_text=summary)) for summary in summaries]
    assert keys[0] == keys[1]
    assert keys[0] != keys[2]

    rows = []
    for number, summary in enumerate(summaries, start=9902440):
        rows.append(publish_system_event(db_session, SystemEventDraft(
            event_key=f"bill-action:{number}", event_type="bill_passed_senate",
            source_type="bill_action", source_record_id=str(number),
            source_label="Congress.gov", source_url="https://www.congress.gov/bill/999th-congress/senate-bill/2440",
            occurred_at=occurred, bill_id=bill_id, issue_slug="duplicate-bill-test",
            payload={"label": "Passed the Senate", "headline": "S. 2440: test bill", "summary": summary},
        )))
    db_session.commit()
    try:
        response = client.get("/feed/government", params={"issue_slug": "duplicate-bill-test", "limit": 24})
        assert response.status_code == 200
        assert {item["id"] for item in response.json()["items"]} == {rows[0].event_key, rows[2].event_key}
        assert client.get(f"/feed/government/{rows[1].event_key}").status_code == 200
    finally:
        for row in rows:
            db_session.delete(row)
        db_session.commit()


def test_promise_feed_reactions_accept_published_event_keys(client, db_session):
    user = User(
        email="promise-reaction@example.test",
        hashed_password="not-used",
        display_name="Promise Reaction Tester",
        role="free",
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token({"sub": user.email, "role": user.role, "user_id": user.id})
    headers = {"Authorization": f"Bearer {token}"}
    event_ids = (
        "promise-batch:0123456789abcdef01234567:20261217",
        "promise-evidence:0123456789abcdef01234567:89abcdef0123456789abcdef",
        "promise-status:0123456789abcdef01234567:89abcdef0123",
    )

    try:
        for event_id in event_ids:
            endpoint = f"/feed/government/{event_id}/reaction"
            liked = client.put(f"{endpoint}/like", json={"active": True}, headers=headers)
            assert liked.status_code == 200
            assert liked.json() == {
                "like_count": 1,
                "dislike_count": 0,
                "comment_count": 0,
                "liked": True,
                "disliked": False,
                "saved": False,
            }

            disliked = client.put(f"{endpoint}/disagree", json={"active": True}, headers=headers)
            assert disliked.status_code == 200
            assert disliked.json()["like_count"] == 0
            assert disliked.json()["dislike_count"] == 1
            assert disliked.json()["liked"] is False
            assert disliked.json()["disliked"] is True

            removed = client.put(f"{endpoint}/disagree", json={"active": False}, headers=headers)
            assert removed.status_code == 200
            assert removed.json()["dislike_count"] == 0
            assert removed.json()["disliked"] is False
    finally:
        db_session.query(GovernmentFeedReaction).filter(
            GovernmentFeedReaction.user_id == user.id,
            GovernmentFeedReaction.event_id.in_(event_ids),
        ).delete(synchronize_session=False)
        db_session.delete(user)
        db_session.commit()


def test_legacy_bill_event_identity_moves_engagement_to_stable_source_key(db_session):
    user = User(
        email="stable-event-migration@example.test", hashed_password="not-used",
        display_name="Stable Event Migration",
    )
    bill = Bill(
        bill_id="hr9876-999", congress=999, bill_type="hr", bill_number=9876,
        title="Stable Identity Test Act", status_bucket="introduced",
    )
    action = BillAction(
        bill_id=bill.bill_id, action_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        action_text="Introduced in House", action_code="Intro-H", dedupe_hash="stable-identity-action",
    )
    db_session.add_all([user, bill, action])
    db_session.flush()
    old_key = f"bill-action:{action.id}"
    publish_system_event(db_session, SystemEventDraft(
        event_key=old_key, event_type="bill_introduced", source_type="bill_action",
        source_record_id=str(action.id), source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/999th-congress/house-bill/9876",
        occurred_at=action.action_date,
        payload={
            "id": old_key, "event_type": "bill_introduced", "label": "Bill introduced",
            "headline": "H.R. 9876: Stable Identity Test Act", "summary": action.action_text,
            "occurred_at": action.action_date.isoformat(), "bill_id": bill.bill_id,
            "issue": {"slug": "legislation", "title": "Legislation"},
        },
    ))
    db_session.add_all([
        GovernmentFeedReaction(user_id=user.id, event_id=old_key, reaction="like"),
        GovernmentFeedBookmark(user_id=user.id, event_id=old_key),
        GovernmentFeedComment(event_id=old_key, author_id=user.id, body="Keep this on the same bill."),
    ])
    db_session.commit()

    try:
        stable_key = _bill_action_event_key(action)
        backfill_government_events(db_session, candidate_limit=50)
        assert db_session.query(SystemEvent).filter_by(event_key=old_key).count() == 0
        assert db_session.query(SystemEvent).filter_by(event_key=stable_key).count() == 1
        assert db_session.query(GovernmentFeedReaction).filter_by(event_id=stable_key).count() == 1
        assert db_session.query(GovernmentFeedBookmark).filter_by(event_id=stable_key).count() == 1
        assert db_session.query(GovernmentFeedComment).filter_by(event_id=stable_key).count() == 1
    finally:
        db_session.query(GovernmentFeedComment).filter_by(author_id=user.id).delete()
        db_session.query(GovernmentFeedBookmark).filter_by(user_id=user.id).delete()
        db_session.query(GovernmentFeedReaction).filter_by(user_id=user.id).delete()
        db_session.query(SystemEvent).filter(SystemEvent.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.delete(action)
        db_session.delete(bill)
        db_session.delete(user)
        db_session.commit()


def test_duplicate_legacy_events_consolidate_before_stable_key_flush(db_session):
    user = User(
        email="duplicate-stable-event@example.test", hashed_password="not-used",
        display_name="Duplicate Stable Event",
    )
    db_session.add(user)
    db_session.flush()
    occurred_at = datetime(2026, 12, 2, tzinfo=timezone.utc)
    payload = {
        "id": "legacy-duplicate", "event_type": "bill_introduced", "label": "Bill introduced",
        "headline": "H.R. 9877: Duplicate Stable Identity Test Act",
        "summary": "Introduced in House", "occurred_at": occurred_at.isoformat(),
        "bill_id": "hr9877-999", "issue": {"slug": "legislation", "title": "Legislation"},
    }
    rows = [
        publish_system_event(db_session, SystemEventDraft(
            event_key=f"bill-action:{legacy_id}", event_type="bill_introduced",
            source_type="bill_action", source_record_id=str(legacy_id), source_label="Congress.gov",
            source_url="https://www.congress.gov/bill/999th-congress/house-bill/9877",
            occurred_at=occurred_at, payload=payload,
        ))
        for legacy_id in (700001, 700002)
    ]
    db_session.add_all([
        GovernmentFeedReaction(user_id=user.id, event_id=row.event_key, reaction="like")
        for row in rows
    ])
    db_session.add_all([
        GovernmentFeedComment(event_id=row.event_key, author_id=user.id, body=f"Comment {index}")
        for index, row in enumerate(rows, start=1)
    ])
    db_session.commit()

    stable_key = _stable_key_from_legacy_payload(rows[0])
    try:
        assert stable_key is not None
        assert migrate_legacy_government_event_ids(db_session) == 2
        db_session.commit()
        assert db_session.query(SystemEvent).filter_by(event_key=stable_key).count() == 1
        assert db_session.query(GovernmentFeedReaction).filter_by(event_id=stable_key).count() == 1
        assert db_session.query(GovernmentFeedComment).filter_by(event_id=stable_key).count() == 2
    finally:
        db_session.query(GovernmentFeedComment).filter_by(author_id=user.id).delete()
        db_session.query(GovernmentFeedReaction).filter_by(user_id=user.id).delete()
        db_session.query(SystemEvent).filter(SystemEvent.event_key.in_([
            stable_key, "bill-action:700001", "bill-action:700002",
        ])).delete(synchronize_session=False)
        db_session.delete(user)
        db_session.commit()


def test_legacy_migration_reuses_global_stable_key_with_drifted_event_type(db_session):
    occurred_at = datetime(2026, 12, 3, tzinfo=timezone.utc)
    payload = {
        "id": "legacy-drifted-type",
        "event_type": "bill_introduced",
        "label": "Bill introduced",
        "headline": "H.R. 9878: Drifted Type Test Act",
        "summary": "Introduced in House",
        "occurred_at": occurred_at.isoformat(),
        "bill_id": "hr9878-999",
        "issue": {"slug": "legislation", "title": "Legislation"},
    }
    legacy = publish_system_event(db_session, SystemEventDraft(
        event_key="bill-action:700003",
        event_type="bill_introduced",
        source_type="bill_action",
        source_record_id="700003",
        source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/999th-congress/house-bill/9878",
        occurred_at=occurred_at,
        payload=payload,
    ))
    stable_key = _stable_key_from_legacy_payload(legacy)
    assert stable_key is not None
    stable = publish_system_event(db_session, SystemEventDraft(
        event_key=stable_key,
        event_type="external_record",
        source_type="bill_action",
        source_record_id=stable_key.partition(":")[2],
        source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/999th-congress/house-bill/9878",
        occurred_at=occurred_at,
        payload=payload,
    ))
    db_session.commit()

    try:
        assert migrate_legacy_government_event_ids(db_session) == 1
        db_session.commit()
        assert db_session.query(SystemEvent).filter_by(event_key="bill-action:700003").count() == 0
        assert db_session.query(SystemEvent).filter_by(event_key=stable_key).one().id == stable.id
    finally:
        db_session.query(SystemEvent).filter(
            SystemEvent.event_key.in_([stable_key, "bill-action:700003"])
        ).delete(synchronize_session=False)
        db_session.commit()

def test_phase4_feed_filters_keep_forecasts_and_promises_separate(client, db_session):
    occurred_at = datetime(2031, 1, 1, tzinfo=timezone.utc)
    rows = [
        SystemEventDraft(
            event_key="forecast-opened:phase4-filter-test",
            event_type="forecast_opened",
            source_type="forecast_market",
            source_record_id="phase4-filter-forecast",
            source_label="Official forecast source",
            source_url="https://example.gov/forecast",
            occurred_at=occurred_at,
            payload={"label": "Forecast opened", "headline": "Forecast filter test", "summary": "Open forecast."},
        ),
        SystemEventDraft(
            event_key="promise-evidence:phase4-filter-test",
            event_type="promise_evidence_added",
            source_type="promise_milestone",
            source_record_id="phase4-filter-promise",
            source_label="Official promise source",
            source_url="https://example.gov/promise",
            occurred_at=occurred_at,
            payload={
                "label": "Promise evidence added",
                "headline": "Promise filter test",
                "summary": "New promise evidence.",
                "promise_action_record": {
                    "verdict": "kept",
                    "label": "Kept by actions",
                    "supporting_actions": 1,
                    "contradicting_actions": 0,
                    "related_actions": 0,
                },
            },
        ),
    ]
    for draft in rows:
        publish_system_event(db_session, draft)
    db_session.commit()

    try:
        forecasts = client.get("/feed/government", params={"feed_type": "forecasts", "limit": 24})
        promises = client.get("/feed/government", params={"feed_type": "promises", "limit": 24})
        legislation = client.get("/feed/government", params={"feed_type": "legislation", "limit": 24})
        assert forecasts.status_code == promises.status_code == legislation.status_code == 200
        forecast_items = forecasts.json()["items"]
        promise_items = promises.json()["items"]
        assert "forecast-opened:phase4-filter-test" in {item["id"] for item in forecast_items}
        assert "promise-evidence:phase4-filter-test" in {item["id"] for item in promise_items}
        promise_item = next(item for item in promise_items if item["id"] == "promise-evidence:phase4-filter-test")
        assert promise_item["promise_action_record"]["verdict"] == "kept"
        assert all(item["event_type"].startswith("forecast_") for item in forecast_items)
        assert all(item["event_type"].startswith("promise_") for item in promise_items)
        legislation_ids = {item["id"] for item in legislation.json()["items"]}
        assert "forecast-opened:phase4-filter-test" not in legislation_ids
        assert "promise-evidence:phase4-filter-test" not in legislation_ids
    finally:
        db_session.query(SystemEvent).filter(SystemEvent.event_key.in_([draft.event_key for draft in rows])).delete(
            synchronize_session=False
        )
        db_session.commit()


def test_person_id_alone_hydrates_representative_actions_contract(db_session):
    member = TrackedMember(
        person_id="future_phase_representative",
        bioguide_id="F999998",
        display_name="Future Phase Representative",
        chamber="house",
        state="MD",
        party="I",
    )
    db_session.add(member)
    db_session.flush()
    row = publish_system_event(db_session, SystemEventDraft(
        event_key="future-phase:representative-actions-test",
        event_type="promise_evidence_added",
        source_type="future_phase_test",
        source_record_id="representative-actions-test",
        source_label="Official source",
        source_url="https://example.gov/future-phase",
        occurred_at=datetime(2031, 1, 2, tzinfo=timezone.utc),
        person_id=member.person_id,
        payload={
            "label": "Representative update",
            "headline": "Future phase representative update",
            "summary": "Official source-backed update.",
        },
    ))

    try:
        hydrated = _hydrate_published_events(db_session, [row], None)[0]
        assert hydrated["person"] == {
            "person_id": member.person_id,
            "display_name": member.display_name,
            "party": member.party,
            "state": member.state,
            "chamber": member.chamber,
            "photo_url": member.photo_url,
        }
    finally:
        db_session.delete(row)
        db_session.delete(member)
        db_session.commit()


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


def test_vote_system_event_exposes_official_roll_call_context(db_session):
    member = TrackedMember(
        person_id="vote_system_card_member",
        bioguide_id="V999999",
        display_name="Vote System Card Member",
        chamber="house",
        state="MD",
        party="D",
        is_active=1,
    )
    vote = Vote(
        congress=999,
        chamber="house",
        vote_session=2,
        roll_number=355,
        question="On Passage",
        vote_date=datetime(2026, 12, 11, tzinfo=timezone.utc).date(),
        result="Passed",
        yea_count=376,
        nay_count=43,
        present_count=0,
        not_voting_count=12,
        source_url="https://clerk.house.gov/Votes/2026355",
    )
    db_session.add_all([member, vote])
    db_session.flush()
    member_vote = MemberVote(
        vote_id=vote.id,
        person_id=member.person_id,
        bioguide_id=member.bioguide_id,
        position="Yea",
        member_name=member.display_name,
        party=member.party,
        state=member.state,
    )
    db_session.add(member_vote)
    db_session.commit()

    try:
        result = backfill_government_events(db_session, candidate_limit=100)
        child_key = _member_vote_event_key(member_vote, vote, {"person_id": member.person_id})
        child = db_session.query(SystemEvent).filter_by(event_key=child_key).one()
        event = db_session.query(SystemEvent).filter_by(event_key="roll-call:999:2:house:355").one()
        hydrated = _hydrate_published_events(db_session, [event], None)[0]
        assert result.published >= 1
        assert child.publish_state == "suppressed"
        assert child.suppression_reason == "grouped_roll_call"
        assert event.publish_state == "published"
        assert hydrated["event_type"] == "roll_call_vote"
        assert hydrated["vote_question"] == "On Passage"
        assert hydrated["vote_result"] == "Passed"
        assert hydrated["vote_chamber"] == "house"
        assert hydrated["vote_roll_number"] == 355
        assert hydrated["vote_yea_count"] == 376
        assert hydrated["vote_nay_count"] == 43
        assert hydrated["vote_present_count"] == 0
        assert hydrated["vote_not_voting_count"] == 12
        assert hydrated["vote_members"] == [{
            "person_id": member.person_id,
            "display_name": member.display_name,
            "party": member.party,
            "state": member.state,
            "chamber": member.chamber,
            "photo_url": member.photo_url,
            "position": "Yea",
        }]
    finally:
        db_session.query(SystemEvent).filter_by(event_key=child_key).delete()
        db_session.query(SystemEvent).filter_by(event_key="roll-call:999:2:house:355").delete()
        db_session.delete(member_vote)
        db_session.delete(vote)
        db_session.delete(member)
        db_session.commit()


def test_targeted_vote_refresh_republishes_bill_context_and_topic(db_session):
    source = SourceDocument(
        url="https://www.congress.gov/bill/999th-congress/house-bill/11270",
        publisher="Congress.gov",
        retrieved_at=datetime.now(timezone.utc),
    )
    issue = Issue(slug="food-costs-security", title="Food Costs & Security")
    competing_issue = Issue(
        slug="poverty-hunger-homelessness",
        title="Poverty, Hunger & Homelessness",
    )
    bill = Bill(
        bill_id="hr11270-999",
        congress=999,
        bill_type="hr",
        bill_number=11270,
        title="Farm, Food, and National Security Act of 2026",
        summary_text="Updates federal agriculture and nutrition assistance programs.",
        policy_area="Agriculture and Food",
        status_bucket="passed_house",
    )
    member = TrackedMember(
        person_id="targeted_vote_refresh_member",
        bioguide_id="T999999",
        display_name="Targeted Vote Refresh Member",
        chamber="house",
        state="MD",
        party="D",
        is_active=1,
    )
    vote = Vote(
        congress=999,
        chamber="house",
        vote_session=2,
        roll_number=355,
        question="On Passage",
        vote_date=datetime(2026, 12, 11, tzinfo=timezone.utc).date(),
        result="Passed",
        related_bill_congress=999,
        related_bill_type="HR",
        related_bill_number=11270,
        source_url="https://clerk.house.gov/Votes/2026355",
    )
    db_session.add_all([source, issue, competing_issue, bill, member, vote])
    db_session.flush()
    issue_link = IssueBill(
        issue_slug=issue.slug,
        bill_id=bill.bill_id,
        phase="current",
        source_id=source.id,
    )
    member_vote = MemberVote(
        vote_id=vote.id,
        person_id=member.person_id,
        bioguide_id=member.bioguide_id,
        position="Yea",
        member_name=member.display_name,
        party=member.party,
        state=member.state,
    )
    db_session.add_all([issue_link, member_vote])
    db_session.commit()

    try:
        result = refresh_vote_system_events(db_session, {vote.id})
        child_key = _member_vote_event_key(member_vote, vote, {"person_id": member.person_id})
        child = db_session.query(SystemEvent).filter_by(event_key=child_key).one()
        event = db_session.query(SystemEvent).filter_by(event_key="roll-call:999:2:house:355").one()
        hydrated = _hydrate_published_events(db_session, [event], None)[0]

        assert result.published == 1
        assert child.publish_state == "suppressed"
        assert child.suppression_reason == "grouped_roll_call"
        assert event.bill_id == bill.bill_id
        assert event.issue_slug == issue.slug
        assert hydrated["headline"] == "House roll call on H.R. 11270: Passed"
        assert hydrated["bill_title"] == bill.title
        assert hydrated["bill_summary"] == bill.summary_text
        assert hydrated["issue"] == {"slug": issue.slug, "title": issue.title}
    finally:
        db_session.query(SystemEvent).filter_by(event_key=child_key).delete()
        db_session.query(SystemEvent).filter_by(event_key="roll-call:999:2:house:355").delete()
        db_session.delete(member_vote)
        db_session.delete(vote)
        db_session.delete(member)
        db_session.delete(issue_link)
        db_session.delete(bill)
        db_session.delete(source)
        db_session.delete(competing_issue)
        db_session.delete(issue)
        db_session.commit()


def test_roll_call_hydration_recovers_legacy_resolution_summary(db_session):
    bill = Bill(
        bill_id="hres1201-998",
        congress=998,
        bill_type="hres",
        bill_number=1201,
        title="Rule providing for consideration of the Civic Access Act",
        summary_text="Provides the terms for House consideration of the Civic Access Act.",
        status_bucket="passed_house",
    )
    vote = Vote(
        congress=998,
        chamber="house",
        vote_session=2,
        roll_number=361,
        question="On Agreeing to the Resolution",
        vote_date=datetime(2026, 12, 16, tzinfo=timezone.utc).date(),
        result="Passed",
        yea_count=213,
        nay_count=211,
        not_voting_count=8,
        source_url="https://clerk.house.gov/Votes/2026361",
        metadata_json={
            "legislationType": "HRES",
            "legislationNumber": "1201",
            "legislationUrl": "https://api.congress.gov/v3/bill/998/hres/1201",
        },
    )
    db_session.add_all([bill, vote])
    db_session.flush()
    row = publish_system_event(db_session, SystemEventDraft(
        event_key="roll-call:998:2:house:361",
        event_type="roll_call_vote",
        source_type="roll_call_vote",
        source_record_id="998:2:house:361",
        source_label="Official roll call",
        source_url=vote.source_url,
        occurred_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        payload={
            "label": "House roll call",
            "headline": "House roll call on On Agreeing to the Resolution: Passed",
            "summary": "On Agreeing to the Resolution. Result: Passed.",
            "issue": {"slug": "legislation", "title": "Legislation"},
        },
        publish_state="published",
    ))
    db_session.commit()

    try:
        hydrated = _hydrate_published_events(db_session, [row], None)[0]
        assert hydrated["bill_id"] == bill.bill_id
        assert hydrated["bill_display"] == "H.Res. 1201"
        assert hydrated["bill_title"] == bill.title
        assert hydrated["bill_summary"] == bill.summary_text
        assert hydrated["headline"] == "House roll call on H.Res. 1201: Passed"
    finally:
        db_session.delete(row)
        db_session.delete(vote)
        db_session.delete(bill)
        db_session.commit()


def test_topic_classifier_does_not_treat_every_armed_forces_bill_as_war(db_session):
    issue = Issue(slug="wars", title="Wars")
    bill = Bill(
        bill_id="hr5362-999",
        congress=999,
        bill_type="hr",
        bill_number=5362,
        title="To name a Department of Veterans Affairs multispecialty clinic",
        policy_area="Armed Forces and National Security",
        status_bucket="introduced",
    )
    action = BillAction(
        bill_id=bill.bill_id,
        action_date=datetime(2026, 12, 10, tzinfo=timezone.utc),
        action_text="Introduced in House",
        action_code="Intro-H",
        dedupe_hash="armed-forces-is-not-always-war",
    )
    db_session.add_all([issue, bill, action])
    db_session.commit()

    try:
        backfill_government_events(db_session, candidate_limit=100)
        event_key = _bill_action_event_key(action)
        event = db_session.query(SystemEvent).filter_by(event_key=event_key).one()
        assert event.issue_slug == "legislation"
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_key).delete()
        db_session.delete(action)
        db_session.delete(bill)
        db_session.delete(issue)
        db_session.commit()


def test_official_feed_publishes_durable_bill_and_member_records_once(client, db_session):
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
    user = User(
        email="system-event-reader@example.test",
        hashed_password="not-used",
        display_name="System Event Reader",
        role="free",
    )
    db_session.add_all([source, issue, bill, member, user])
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
        backfill_government_events(db_session, candidate_limit=100)
        response = client.get("/feed/government", params={"issue_slug": issue.slug, "limit": 10})
        assert response.status_code == 200
        payload = response.json()
        ids = [item["id"] for item in payload["items"]]
        assert len(ids) == len(set(ids))
        assert {item["event_type"] for item in payload["items"]} >= {"bill_introduced", "member_sponsored"}
        assert all(item["issue"] == {"slug": issue.slug, "title": issue.title} for item in payload["items"])
        assert all(item["bill_summary"] == bill.summary_text for item in payload["items"])
        assert all(item["source_url"].startswith("https://") for item in payload["items"])
        event_id = _bill_action_event_key(milestone)
        assert db_session.query(SystemEvent).filter_by(event_key=event_id).count() == 1

        db_session.add_all([
            GovernmentFeedReaction(user_id=user.id, event_id=event_id, reaction="like"),
            GovernmentFeedBookmark(user_id=user.id, event_id=event_id),
            GovernmentFeedComment(event_id=event_id, author_id=user.id, body="Keep this engagement."),
        ])
        db_session.commit()

        db_session.delete(link)
        db_session.commit()
        backfill_government_events(db_session, candidate_limit=100)
        response = client.get("/feed/government", params={"issue_slug": "legislation", "limit": 24})
        assert response.status_code == 200
        related = [item for item in response.json()["items"] if item["bill_id"] == bill.bill_id]
        assert related
        assert all(item["issue"] == {"slug": "legislation", "title": "Legislation"} for item in related)
        durable = next(item for item in related if item["id"] == event_id)
        assert durable["like_count"] == 1
        assert durable["comment_count"] == 1
    finally:
        db_session.query(GovernmentFeedComment).filter(GovernmentFeedComment.event_id.like("%-action:%")).filter(GovernmentFeedComment.author_id == user.id).delete(synchronize_session=False)
        db_session.query(GovernmentFeedBookmark).filter_by(user_id=user.id).delete(synchronize_session=False)
        db_session.query(GovernmentFeedReaction).filter_by(user_id=user.id).delete(synchronize_session=False)
        db_session.query(SystemEvent).filter(SystemEvent.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.query(Action).filter(Action.person_id == member.person_id).delete(synchronize_session=False)
        db_session.query(BillAction).filter(BillAction.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.query(IssueBill).filter(IssueBill.bill_id == bill.bill_id).delete(synchronize_session=False)
        db_session.delete(member)
        db_session.delete(user)
        db_session.delete(bill)
        db_session.delete(issue)
        db_session.delete(source)
        db_session.commit()


def test_promise_feed_actions_and_comments_accept_stable_event_ids(client, db_session):
    user = User(
        email="promise-engagement@example.test",
        hashed_password="not-used",
        display_name="Promise Reader",
    )
    db_session.add(user)
    db_session.flush()
    event_key = f"promise-batch:{'a' * 64}:20261216"
    row = publish_system_event(db_session, SystemEventDraft(
        event_key=event_key,
        event_type="promise_created",
        source_type="representative_promise_batch",
        source_record_id=f"{'a' * 64}:20261216",
        source_label="Promise source",
        source_url="https://example.gov/promises",
        occurred_at=datetime(2026, 12, 16, tzinfo=timezone.utc),
        payload={
            "label": "New representative promises",
            "headline": "A representative added documented promises",
            "summary": "Source-backed public commitments.",
            "issue": {"slug": "legislation", "title": "Legislation"},
        },
        publish_state="published",
    ))
    db_session.commit()
    token = create_access_token({"sub": user.email, "role": user.role, "user_id": user.id})
    headers = {"Authorization": f"Bearer {token}"}

    try:
        liked = client.put(
            f"/feed/government/{event_key}/reaction/like",
            json={"active": True},
            headers=headers,
        )
        assert liked.status_code == 200
        assert liked.json()["liked"] is True
        assert liked.json()["like_count"] == 1

        saved = client.put(
            f"/feed/government/{event_key}/bookmark",
            json={"active": True},
            headers=headers,
        )
        assert saved.status_code == 200
        assert saved.json()["saved"] is True

        created = client.post(
            f"/feed/government/{event_key}/comments",
            json={"body": "Please keep tracking this promise."},
            headers=headers,
        )
        assert created.status_code == 201
        listed = client.get(f"/feed/government/{event_key}/comments", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["body"] == "Please keep tracking this promise."
    finally:
        db_session.query(GovernmentFeedComment).filter_by(event_id=event_key).delete()
        db_session.query(GovernmentFeedBookmark).filter_by(user_id=user.id, event_id=event_key).delete()
        db_session.query(GovernmentFeedReaction).filter_by(user_id=user.id, event_id=event_key).delete()
        db_session.delete(row)
        db_session.delete(user)
        db_session.commit()


def test_admin_system_event_ledger_exposes_source_state_and_suppression(client, db_session):
    admin = User(
        email="system-event-admin@example.test",
        hashed_password="not-used",
        display_name="System Event Admin",
        role="admin",
    )
    db_session.add(admin)
    db_session.flush()
    row = publish_system_event(db_session, SystemEventDraft(
        event_key="bill-action:8888",
        event_type="bill_action",
        source_type="bill_action",
        source_record_id="8888",
        source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/999th-congress/house-bill/8888",
        occurred_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
        payload={
            "label": "Suppressed bill action",
            "headline": "H.R. 8888: Audit Test",
            "summary": "Text of measure as introduced.",
            "issue": {"slug": "legislation", "title": "Legislation"},
            "person": None,
        },
        publish_state="suppressed",
        suppression_reason="clerical_bill_action",
        backfill_status="backfilled",
    ))
    db_session.commit()
    token = create_access_token({"sub": admin.email, "role": admin.role, "user_id": admin.id})

    try:
        unauthorized = client.get("/feed/government/admin/posts")
        assert unauthorized.status_code == 401
        response = client.get(
            "/feed/government/admin/posts",
            params={"publish_state": "suppressed", "q": "bill-action:8888"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 1
        item = payload["items"][0]
        assert item["id"] == "bill-action:8888"
        assert item["event_type"] == "bill_action"
        assert item["source_type"] == "bill_action"
        assert item["source_record_id"] == "8888"
        assert item["publish_state"] == "suppressed"
        assert item["suppression_reason"] == "clerical_bill_action"
        assert item["backfill_status"] == "backfilled"
        assert payload["backfill"]["total"] >= 1
    finally:
        db_session.delete(row)
        db_session.delete(admin)
        db_session.commit()


def test_public_feed_is_read_only_and_does_not_reconcile(client, db_session, monkeypatch):
    row = publish_system_event(db_session, SystemEventDraft(
        event_key="bill-action:8899",
        event_type="bill_introduced",
        source_type="bill_action",
        source_record_id="8899",
        source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/999th-congress/house-bill/8899",
        occurred_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
        payload={
            "label": "Bill introduced",
            "headline": "H.R. 8899: Durable Read Test",
            "summary": "Introduced in House.",
            "issue": {"slug": "legislation", "title": "Legislation"},
            "person": None,
        },
        backfill_status="backfilled",
    ))
    db_session.commit()

    def forbidden(_db):
        raise AssertionError("public GET must not reconcile or write")

    monkeypatch.setattr("services.government_system_events.ensure_recent_government_events", forbidden)
    try:
        response = client.get("/feed/government", params={"limit": 24})
        assert response.status_code == 200
        assert any(item["id"] == row.event_key for item in response.json()["items"])
    finally:
        db_session.delete(row)
        db_session.commit()


def test_authenticated_feed_ranks_unseen_by_publication_time_with_stable_pagination(client, db_session):
    user = User(
        email="government-unseen-order@example.test",
        hashed_password="not-used",
        display_name="Government Unseen Order",
        role="free",
    )
    db_session.add(user)
    db_session.flush()
    token = create_access_token({"sub": user.email, "role": user.role, "user_id": user.id})
    headers = {"Authorization": f"Bearer {token}"}
    base = datetime(2026, 12, 20, tzinfo=timezone.utc)

    def event(number: int, occurred_at: datetime, published_at: datetime):
        row = publish_system_event(db_session, SystemEventDraft(
            event_key=f"bill-action:{number}",
            event_type="bill_introduced",
            source_type="bill_action",
            source_record_id=str(number),
            source_label="Congress.gov",
            source_url=f"https://www.congress.gov/bill/999th-congress/house-bill/{number}",
            occurred_at=occurred_at,
            payload={
                "label": "Bill introduced",
                "headline": f"H.R. {number}: Feed ordering test",
                "summary": "A durable event used to verify unseen ordering.",
                "issue": {"slug": "feed-order-test", "title": "Feed Order Test"},
                "person": None,
            },
        ))
        row.issue_slug = "feed-order-test"
        row.published_at = published_at
        return row

    seen_newest = event(991001, base - timedelta(days=1), base + timedelta(hours=3))
    unseen_newer = event(991002, base - timedelta(days=3), base + timedelta(hours=2))
    unseen_older = event(991003, base, base + timedelta(hours=1))
    db_session.add(FeedImpression(
        user_id=user.id,
        item_key=f"government:{seen_newest.event_key}",
        first_seen_at=base,
        last_seen_at=base,
        visible_ms=1200,
    ))
    db_session.commit()

    try:
        guest = client.get(
            "/feed/government",
            params={"issue_slug": "feed-order-test", "limit": 3},
        )
        assert guest.status_code == 200
        assert [item["id"] for item in guest.json()["items"]] == [
            seen_newest.event_key,
            unseen_newer.event_key,
            unseen_older.event_key,
        ]
        assert guest.json()["ranking_token"] is None

        first = client.get(
            "/feed/government",
            headers=headers,
            params={"issue_slug": "feed-order-test", "limit": 1},
        )
        assert first.status_code == 200
        first_page = first.json()
        assert [item["id"] for item in first_page["items"]] == [unseen_newer.event_key]
        assert datetime.fromisoformat(first_page["items"][0]["published_at"]) == base + timedelta(hours=2)
        assert first_page["ranking_token"]

        cutoff = datetime.fromisoformat(first_page["ranking_token"])
        db_session.add(FeedImpression(
            user_id=user.id,
            item_key=f"government:{unseen_newer.event_key}",
            first_seen_at=cutoff + timedelta(seconds=1),
            last_seen_at=cutoff + timedelta(seconds=1),
            visible_ms=1200,
        ))
        db_session.commit()

        second = client.get(
            "/feed/government",
            headers=headers,
            params={
                "issue_slug": "feed-order-test",
                "limit": 1,
                "offset": first_page["next_offset"],
                "ranking_token": first_page["ranking_token"],
            },
        )
        assert second.status_code == 200
        assert [item["id"] for item in second.json()["items"]] == [unseen_older.event_key]

        final = client.get(
            "/feed/government",
            headers=headers,
            params={
                "issue_slug": "feed-order-test",
                "limit": 1,
                "offset": second.json()["next_offset"],
                "ranking_token": first_page["ranking_token"],
            },
        )
        assert [item["id"] for item in final.json()["items"]] == [seen_newest.event_key]
    finally:
        db_session.query(FeedImpression).filter_by(user_id=user.id).delete()
        for row in (seen_newest, unseen_newer, unseen_older):
            db_session.delete(row)
        db_session.delete(user)
        db_session.commit()


def test_government_engagement_hydration_query_count_is_page_bounded(db_session):
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)

    def rows(count):
        return [
            SystemEvent(
                event_key=f"bill-action:{990000 + index}",
                event_type="bill_introduced",
                source_type="test",
                source_record_id=str(index),
                source_label="Test source",
                source_url="https://example.gov/event",
                occurred_at=now - timedelta(minutes=index),
                importance=1,
                payload_json='{"label":"Test","headline":"Test","summary":"Test"}',
            )
            for index in range(count)
        ]

    engine = db_session.get_bind()

    def query_count_for(page):
        count = 0

        def counted(*_args):
            nonlocal count
            count += 1

        event.listen(engine, "before_cursor_execute", counted)
        try:
            hydrated = _hydrate_published_events(db_session, page, None)
        finally:
            event.remove(engine, "before_cursor_execute", counted)
        assert len(hydrated) == len(page)
        return count

    assert query_count_for(rows(12)) == query_count_for(rows(1))


