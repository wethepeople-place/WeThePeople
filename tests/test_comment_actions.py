from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.auth_models import User
from models.database import Base, get_db
from models.social_models import DiscussionPost, DiscussionReply, GovernmentFeedComment
from routers.discussions import router as discussions_router
from routers.government_feed import router as government_feed_router
from services.jwt_auth import get_current_user, get_optional_user


def _environment():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(discussions_router)
    app.include_router(government_feed_router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with Session() as session:
        user = User(email="comment-actions@example.test", hashed_password="test", display_name="Comment Reader")
        post = DiscussionPost(author_label="Comment Reader", body="Parent post", moderation_status="published")
        session.add_all((user, post))
        session.flush()
        reply = DiscussionReply(post_id=post.id, author_id=user.id, body="Rent is through the roof", moderation_status="published")
        official = GovernmentFeedComment(event_id="bill-action:900000", author_id=user.id, body="Read the whole bill.")
        session.add_all((reply, official))
        session.commit()
        ids = user.id, post.id, reply.id, official.id

    def current_user():
        with Session() as session:
            return session.get(User, ids[0])

    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_optional_user] = current_user
    return TestClient(app), ids


def test_reply_comment_actions_persist_and_keep_love_dislike_exclusive():
    client, (_, post_id, reply_id, _) = _environment()
    assert client.put(f"/discussions/replies/{reply_id}/reactions/like").json()["reactions"]["like"] == 1
    disliked = client.put(f"/discussions/replies/{reply_id}/reactions/disagree")
    assert disliked.status_code == 200
    assert disliked.json()["reactions"] == {"like": 0, "insightful": 0, "disagree": 1}
    assert client.put(f"/discussions/replies/{reply_id}/bookmark").json() == {"bookmarked": True}

    reply = client.get(f"/discussions/{post_id}").json()["replies"][0]
    assert reply["viewer_reactions"] == ["disagree"]
    assert reply["viewer_bookmarked"] is True


def test_official_comment_actions_persist_for_the_signed_in_viewer():
    client, (_, _, _, comment_id) = _environment()
    assert client.put(
        f"/feed/government/comments/{comment_id}/reaction/like", json={"active": True}
    ).json()["reactions"] == {"like": 1, "disagree": 0}
    disliked = client.put(
        f"/feed/government/comments/{comment_id}/reaction/disagree", json={"active": True}
    ).json()
    assert disliked["reactions"] == {"like": 0, "disagree": 1}
    assert client.put(
        f"/feed/government/comments/{comment_id}/bookmark", json={"active": True}
    ).json()["viewer_bookmarked"] is True

    listed = client.get("/feed/government/bill-action:900000/comments").json()[0]
    assert listed["viewer_reactions"] == ["disagree"]
    assert listed["viewer_bookmarked"] is True

