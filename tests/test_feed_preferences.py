from datetime import datetime, timezone

from models.auth_models import User
from models.social_models import UserFeedPreference
from services.jwt_auth import create_access_token
from services.system_events import SystemEventDraft, publish_system_event


def test_feed_preferences_persist_and_filter_only_the_main_feed(client, db_session):
    user = User(
        email="feed-preferences@example.test",
        hashed_password="not-used",
        display_name="Feed Preferences",
        role="free",
    )
    db_session.add(user)
    db_session.flush()
    token = create_access_token({
        "sub": user.email,
        "role": user.role,
        "user_id": user.id,
    })
    headers = {"Authorization": f"Bearer {token}"}
    occurred_at = datetime(2026, 12, 15, tzinfo=timezone.utc)
    promise = publish_system_event(db_session, SystemEventDraft(
        event_key="promise:feed-preference-test",
        event_type="promise_created",
        source_type="promise",
        source_record_id="feed-preference-test",
        source_label="Promise Tracker",
        source_url="https://wethepeople.place/promises",
        occurred_at=occurred_at,
        payload={
            "label": "Promise added",
            "headline": "Feed preference promise",
            "summary": "A promise used to verify feed controls.",
            "issue": {"slug": "economy", "title": "Economy"},
            "person": None,
        },
    ))
    vote = publish_system_event(db_session, SystemEventDraft(
        event_key="roll-call:feed-preference-test",
        event_type="roll_call_vote",
        source_type="roll_call",
        source_record_id="feed-preference-test",
        source_label="House Clerk",
        source_url="https://clerk.house.gov/Votes/",
        occurred_at=occurred_at,
        payload={
            "label": "House vote",
            "headline": "Feed preference vote",
            "summary": "A vote used to verify feed controls.",
            "issue": {"slug": "legislation", "title": "Legislation"},
            "person": None,
        },
    ))
    db_session.commit()

    try:
        defaults = client.get("/feed/government/preferences", headers=headers)
        assert defaults.status_code == 200
        assert defaults.json() == {
            "hidden_types": [],
            "community_scope": "everyone",
        }

        saved = client.put(
            "/feed/government/preferences",
            headers=headers,
            json={
                "hidden_types": ["promises", "money.donations"],
                "community_scope": "following",
            },
        )
        assert saved.status_code == 200
        assert saved.json() == {
            "hidden_types": ["money.donations", "promises"],
            "community_scope": "following",
        }

        main_feed = client.get(
            "/feed/government",
            headers=headers,
            params={"limit": 24},
        )
        assert main_feed.status_code == 200
        main_ids = {item["id"] for item in main_feed.json()["items"]}
        assert vote.event_key in main_ids
        assert promise.event_key not in main_ids

        explicit_promises = client.get(
            "/feed/government",
            headers=headers,
            params={"feed_type": "promises", "limit": 24},
        )
        assert explicit_promises.status_code == 200
        assert promise.event_key in {
            item["id"] for item in explicit_promises.json()["items"]
        }

        guest_feed = client.get(
            "/feed/government",
            params={"hidden_types": "votes", "limit": 24},
        )
        assert guest_feed.status_code == 200
        assert vote.event_key not in {
            item["id"] for item in guest_feed.json()["items"]
        }
    finally:
        db_session.query(UserFeedPreference).filter_by(user_id=user.id).delete()
        db_session.delete(promise)
        db_session.delete(vote)
        db_session.delete(user)
        db_session.commit()


def test_feed_preferences_reject_unknown_types(client, db_session):
    user = User(
        email="bad-feed-preferences@example.test",
        hashed_password="not-used",
        display_name="Bad Feed Preferences",
        role="free",
    )
    db_session.add(user)
    db_session.commit()
    token = create_access_token({
        "sub": user.email,
        "role": user.role,
        "user_id": user.id,
    })

    try:
        response = client.put(
            "/feed/government/preferences",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "hidden_types": ["made-up-feed"],
                "community_scope": "everyone",
            },
        )
        assert response.status_code == 422
    finally:
        db_session.delete(user)
        db_session.commit()
