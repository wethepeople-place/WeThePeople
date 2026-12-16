from models.auth_models import User
from models.feed_models import FeedImpression
from services.jwt_auth import create_access_token


def _auth(user: User) -> dict[str, str]:
    token = create_access_token({
        "sub": user.email,
        "role": user.role,
        "user_id": user.id,
    })
    return {"Authorization": f"Bearer {token}"}


def test_feed_impressions_persist_dedupe_and_stay_private(client, db_session):
    user = User(email="feed-seen@example.test", hashed_password="unused", display_name="Feed Seen", role="free")
    other = User(email="feed-other@example.test", hashed_password="unused", display_name="Other", role="free")
    db_session.add_all([user, other])
    db_session.commit()

    try:
        assert client.get("/feed/impressions", headers=_auth(user)).json() == {"items": []}

        created = client.post(
            "/feed/impressions",
            headers=_auth(user),
            json={"items": [
                {"item_key": "post:42", "visible_ms": 1200},
                {"item_key": "post:42", "visible_ms": 900},
                {"item_key": "government:roll-call:7", "visible_ms": 1400},
            ]},
        )
        assert created.status_code == 200
        assert created.json() == {"accepted": 2}

        repeated = client.post(
            "/feed/impressions",
            headers=_auth(user),
            json={"items": [{"item_key": "post:42", "visible_ms": 1500}]},
        )
        assert repeated.status_code == 200

        history = client.get("/feed/impressions", headers=_auth(user))
        assert history.status_code == 200
        by_key = {item["item_key"]: item for item in history.json()["items"]}
        assert set(by_key) == {"post:42", "government:roll-call:7"}
        assert by_key["post:42"]["view_count"] == 2
        assert client.get("/feed/impressions", headers=_auth(other)).json() == {"items": []}
        invalid = client.post(
            "/feed/impressions",
            headers=_auth(user),
            json={"items": [{"item_key": "unknown:1"}]},
        )
        assert invalid.status_code == 422
    finally:
        db_session.query(FeedImpression).filter(FeedImpression.user_id.in_([user.id, other.id])).delete(synchronize_session=False)
        db_session.delete(user)
        db_session.delete(other)
        db_session.commit()


def test_feed_impressions_require_auth(client):
    assert client.get("/feed/impressions").status_code == 401
    response = client.post(
        "/feed/impressions",
        headers={"Authorization": "Bearer invalid"},
        json={"items": [{"item_key": "unknown:1"}]},
    )
    assert response.status_code == 401


