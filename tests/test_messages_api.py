"""End-to-end contracts for private one-to-one messaging."""

import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

from jobs.migrate_direct_messaging import upgrade as upgrade_direct_messaging
from models.auth_models import User
from models.messaging_models import DirectMessageReport
from models.social_models import DiscussionBlock, DiscussionFollow
from services.jwt_auth import create_access_token
from services.privacy import export_user_data


@pytest.fixture(scope="module")
def messaging_users(db_session):
    suffix = uuid.uuid4().hex[:8]
    users = []
    for label in ("Sender", "Recipient", "Private", "Open"):
        user = User(
            email=f"messages-{label.lower()}-{suffix}@example.com",
            hashed_password="not-used",
            display_name=f"Message {label}",
            username=f"message_{label.lower()}_{suffix}",
            role="free",
        )
        db_session.add(user)
        users.append(user)
    db_session.commit()
    return users


def _headers(user: User) -> dict[str, str]:
    token = create_access_token({
        "sub": user.email,
        "user_id": user.id,
        "role": user.role,
        "session_version": user.session_version,
    })
    return {"Authorization": f"Bearer {token}"}


def test_message_request_acceptance_delivery_read_and_report(client, db_session, messaging_users):
    sender, recipient, _, _ = messaging_users
    sender_headers = _headers(sender)
    recipient_headers = _headers(recipient)

    created = client.post("/messages", headers=sender_headers, json={
        "recipient_id": recipient.id,
        "body": "Could we compare notes on this proposal?",
        "client_message_id": "sender-first-message",
    })
    assert created.status_code == 201, created.text
    conversation = created.json()
    conversation_id = conversation["id"]
    assert conversation["status"] == "pending"
    assert conversation["request_direction"] == "outgoing"
    assert conversation["other_user"]["username"] == recipient.username
    assert conversation["can_send"] is False

    # A pending request is deliberately limited to one message to prevent
    # strangers from using requests as a spam channel.
    second_before_accept = client.post(
        f"/messages/{conversation_id}/messages",
        headers=sender_headers,
        json={"body": "One more thing", "client_message_id": "sender-second-pending"},
    )
    assert second_before_accept.status_code == 409

    requests = client.get("/messages?view=requests", headers=recipient_headers)
    assert requests.status_code == 200
    assert requests.json()["items"][0]["request_direction"] == "incoming"
    assert requests.json()["items"][0]["unread_count"] == 1
    request_summary = client.get("/messages/summary", headers=recipient_headers)
    assert request_summary.json() == {"unread_count": 0, "request_count": 1, "total_count": 1}

    accepted = client.post(f"/messages/{conversation_id}/accept", headers=recipient_headers)
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"

    sent = client.post(
        f"/messages/{conversation_id}/messages",
        headers=recipient_headers,
        json={"body": "Yes, send me the source.", "client_message_id": "recipient-reply-0001"},
    )
    assert sent.status_code == 201, sent.text
    message_id = sent.json()["id"]

    # Client-generated ids make retries idempotent.
    replay = client.post(
        f"/messages/{conversation_id}/messages",
        headers=recipient_headers,
        json={"body": "Yes, send me the source.", "client_message_id": "recipient-reply-0001"},
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == message_id

    # Starting from a profile or feed button must still deliver the typed body
    # when this pair already has a conversation.
    sent_from_profile = client.post("/messages", headers=sender_headers, json={
        "recipient_id": recipient.id,
        "body": "Here is the source link.",
        "client_message_id": "sender-existing-conversation-0001",
    })
    assert sent_from_profile.status_code == 201, sent_from_profile.text
    assert sent_from_profile.json()["id"] == conversation_id

    detail = client.get(f"/messages/{conversation_id}", headers=sender_headers)
    assert detail.status_code == 200
    assert [message["body"] for message in detail.json()["messages"]] == [
        "Could we compare notes on this proposal?",
        "Yes, send me the source.",
        "Here is the source link.",
    ]
    # Sending from the profile flow advances the sender's read cursor through
    # the conversation, matching the regular composer behavior.
    assert detail.json()["conversation"]["unread_count"] == 0

    marked = client.post(
        f"/messages/{conversation_id}/read",
        headers=sender_headers,
        json={"last_read_message_id": message_id},
    )
    assert marked.status_code == 200
    inbox = client.get("/messages", headers=sender_headers)
    assert inbox.json()["unread_count"] == 0
    assert client.get("/messages/summary", headers=sender_headers).json()["total_count"] == 0

    report = client.post(
        f"/messages/{conversation_id}/reports",
        headers=sender_headers,
        json={"message_id": message_id, "reason": "harassment", "details": "Private moderator context"},
    )
    assert report.status_code == 201
    stored = db_session.query(DirectMessageReport).filter_by(message_id=message_id).one()
    assert stored.message_snapshot == "Yes, send me the source."
    assert stored.details == "Private moderator context"

    recipient_export = export_user_data(db_session, recipient.id)
    assert [item["body"] for item in recipient_export["classified_records"]["direct_messages"]] == [
        "Could we compare notes on this proposal?",
        "Yes, send me the source.",
        "Here is the source link.",
    ]
    # Being reported does not reveal who filed the confidential safety report.
    assert recipient_export["classified_records"]["direct_message_reports"] == []


def test_preferences_follow_gate_search_and_block_enforcement(client, db_session, messaging_users):
    sender, _, private_user, open_user = messaging_users
    sender_headers = _headers(sender)
    private_headers = _headers(private_user)
    open_headers = _headers(open_user)

    open_preference = client.put(
        "/messages/preferences",
        headers=open_headers,
        json={"policy": "everyone"},
    )
    assert open_preference.status_code == 200
    open_profile = client.get(f"/messages/users/{open_user.id}", headers=sender_headers)
    assert open_profile.status_code == 200
    assert open_profile.json()["message_delivery"] == "direct"
    assert open_profile.json()["can_message"] is True
    direct = client.post(
        "/messages",
        headers=sender_headers,
        json={"recipient_id": open_user.id, "body": "Direct hello", "client_message_id": "open-direct-01"},
    )
    assert direct.status_code == 201
    assert direct.json()["status"] == "accepted"

    preference = client.put(
        "/messages/preferences",
        headers=private_headers,
        json={"policy": "following"},
    )
    assert preference.status_code == 200

    rejected = client.post(
        "/messages",
        headers=sender_headers,
        json={"recipient_id": private_user.id, "body": "Hello", "client_message_id": "private-rejected-01"},
    )
    assert rejected.status_code == 403

    db_session.add(DiscussionFollow(follower_id=private_user.id, followed_id=sender.id))
    db_session.commit()
    accepted = client.post(
        "/messages",
        headers=sender_headers,
        json={"recipient_id": private_user.id, "body": "Hello", "client_message_id": "private-accepted-01"},
    )
    assert accepted.status_code == 201
    assert accepted.json()["status"] == "accepted"

    search = client.get(f"/messages/users?q={private_user.username[1:10]}", headers=sender_headers)
    assert search.status_code == 200
    match = next(item for item in search.json()["items"] if item["id"] == private_user.id)
    assert match["username"] == private_user.username
    assert match["message_delivery"] == "direct"
    assert match["can_message"] is True

    search_by_name = client.get("/messages/users?q=Message+Private", headers=sender_headers)
    assert search_by_name.status_code == 200
    assert any(item["id"] == private_user.id for item in search_by_name.json()["items"])

    db_session.add(DiscussionBlock(blocker_id=private_user.id, blocked_id=sender.id))
    db_session.commit()
    blocked_send = client.post(
        f"/messages/{accepted.json()['id']}/messages",
        headers=sender_headers,
        json={"body": "Should not deliver", "client_message_id": "blocked-message-01"},
    )
    assert blocked_send.status_code == 403
    hidden_search = client.get(f"/messages/users?q={private_user.username[1:10]}", headers=sender_headers)
    assert all(item["id"] != private_user.id for item in hidden_search.json()["items"])


def test_sqlite_production_migration_adds_everyone_policy_without_losing_preferences():
    database = create_engine("sqlite://")
    with database.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO users (id) VALUES (1)"))
        connection.execute(text("""
            CREATE TABLE direct_message_preferences (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                policy VARCHAR(20) NOT NULL DEFAULT 'requests',
                updated_at DATETIME NOT NULL,
                CONSTRAINT ck_direct_message_preference_policy
                    CHECK (policy IN ('requests','following','nobody'))
            )
        """))
        connection.execute(text("""
            INSERT INTO direct_message_preferences (user_id, policy, updated_at)
            VALUES (1, 'following', '2026-12-15 00:00:00')
        """))

        upgrade_direct_messaging(connection)
        checks = inspect(connection).get_check_constraints("direct_message_preferences")
        assert any("everyone" in str(item.get("sqltext") or "") for item in checks)
        assert connection.execute(text(
            "SELECT policy FROM direct_message_preferences WHERE user_id = 1"
        )).scalar_one() == "following"
        connection.execute(text(
            "UPDATE direct_message_preferences SET policy = 'everyone' WHERE user_id = 1"
        ))

        # A second deploy is a no-op and keeps the newly supported value.
        upgrade_direct_messaging(connection)
        assert connection.execute(text(
            "SELECT policy FROM direct_message_preferences WHERE user_id = 1"
        )).scalar_one() == "everyone"



