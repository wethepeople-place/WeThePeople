from models.auth_models import User
from models.social_models import DiscussionFollow, DiscussionPost
from services.jwt_auth import create_access_token


def test_following_feed_returns_only_posts_from_followed_members(client, db_session):
    alice = User(
        email="feed-following-alice@example.test",
        hashed_password="not-used",
        display_name="Alice",
        role="free",
    )
    bob = User(
        email="feed-following-bob@example.test",
        hashed_password="not-used",
        display_name="Bob",
        role="free",
    )
    charlie = User(
        email="feed-following-charlie@example.test",
        hashed_password="not-used",
        display_name="Charlie",
        role="free",
    )
    db_session.add_all((alice, bob, charlie))
    db_session.flush()
    db_session.add_all((
        DiscussionFollow(follower_id=alice.id, followed_id=bob.id),
        DiscussionPost(
            author_id=bob.id,
            author_label="Bob",
            body="A post from Bob.",
            moderation_status="published",
        ),
        DiscussionPost(
            author_id=charlie.id,
            author_label="Charlie",
            body="A post from Charlie.",
            moderation_status="published",
        ),
    ))
    db_session.commit()
    token = create_access_token({
        "sub": alice.email,
        "role": alice.role,
        "user_id": alice.id,
    })

    response = client.get(
        "/discussions",
        params={"content": "discussions", "following": True},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert [item["author"]["display_name"] for item in response.json()["items"]] == ["Bob"]


def test_author_feed_returns_only_posts_from_selected_member(client, db_session):
    bob = User(
        email="author-feed-bob@example.test",
        hashed_password="not-used",
        display_name="Bob",
        role="free",
    )
    charlie = User(
        email="author-feed-charlie@example.test",
        hashed_password="not-used",
        display_name="Charlie",
        role="free",
    )
    db_session.add_all((bob, charlie))
    db_session.flush()
    db_session.add_all((
        DiscussionPost(
            author_id=bob.id,
            author_label="Bob",
            body="A public post from Bob.",
            moderation_status="published",
        ),
        DiscussionPost(
            author_id=charlie.id,
            author_label="Charlie",
            body="A public post from Charlie.",
            moderation_status="published",
        ),
    ))
    db_session.commit()

    response = client.get("/discussions", params={"author_id": bob.id})

    assert response.status_code == 200
    assert [item["author"]["display_name"] for item in response.json()["items"]] == ["Bob"]
