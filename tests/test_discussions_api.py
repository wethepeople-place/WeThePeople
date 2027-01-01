from copy import deepcopy
from datetime import datetime, timezone
import base64
from io import BytesIO

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobs.load_discuss_fixture import DiscussFixtureValidationError, load_fixture as load_discuss
from jobs.load_housing_rent_slice import load_fixture as load_housing
from jobs.load_watch_fixture import load_fixture as load_watch
from jobs.migrate_facebook_share_video_links import upgrade as migrate_facebook_share_video_links
from models.auth_models import User
from models.creator_video_models import CreatorVideoUpload
from models.database import Base, get_db
from models.social_models import (
    DiscussionAttachment,
    DiscussionBookmark,
    DiscussionBlock,
    DiscussionFollow,
    DiscussionImage,
    DiscussionPost,
    DiscussionReaction,
    DiscussionReply,
    DiscussionReport,
    DiscussionVideoLink,
)
from models.issue_models import Issue
from routers.discussions import router
from routers.videos import router as videos_router
from services.jwt_auth import get_current_user, get_optional_user
from services.social_link_classifier import rank_agenda_issues
from tests.test_housing_rent_loader import _fixture as housing_fixture
from tests.test_watch_slice import _watch_fixture


@pytest.fixture(autouse=True)
def isolate_description_providers(monkeypatch):
    # Redirect tests mock requests.get and must not contact external caption or AI endpoints.
    monkeypatch.setattr("services.link_descriptions.fetch_social_metadata", lambda *_: "")
    monkeypatch.setattr("services.link_descriptions.get_secret", lambda _: "")


def _discuss_fixture():
    return {
        "threads": [{
            "author_label": "WeThePeople.place",
            "body": "What should Congress prioritize first to make rent more affordable? Start with the evidence, then explain the tradeoff behind your answer.",
            "video_id": "housing-rent-why-rents-move",
            "issue_slug": "housing-rent",
            "bill_id": "hr1-119",
            "source_url": "https://www.congress.gov/bill/119th-congress/house-bill/1",
        }]
    }


def _environment():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)
    app.include_router(videos_router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return app, TestClient(app), Session


def _seed(Session):
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_watch(_watch_fixture(), session)
        first = load_discuss(_discuss_fixture(), session)
        second = load_discuss(_discuss_fixture(), session)
        assert first == second == {"threads": 1, "attachments": 4}
        alice = User(email="alice@example.test", hashed_password="test", display_name="Alice")
        bob = User(email="bob@example.test", hashed_password="test", display_name="Bob")
        session.add_all((alice, bob))
        session.commit()
        return alice.id, bob.id


def _as_user(app, Session, user_id):
    def current_user():
        with Session() as session:
            return session.get(User, user_id)

    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_optional_user] = current_user


def test_admin_community_feed_includes_member_posts_and_submitted_uploads_only():
    app, client, Session = _environment()
    alice, bob = _seed(Session)
    with Session() as session:
        session.get(User, bob).role = "admin"
        demo = User(email="demo.discussion.fixture@example.test", hashed_password="test")
        session.add(demo)
        session.flush()
        first = DiscussionPost(
            author_id=alice, author_label="Alice", body="A hidden housing image", moderation_status="hidden",
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        )
        first.image = DiscussionImage(public_id="admin-image", image_data=b"webp", size_bytes=4, width=1, height=1)
        first.attachments.append(DiscussionAttachment(attachment_type="issue", issue_slug="housing-rent"))
        published = DiscussionPost(
            author_id=alice, author_label="Alice", body="A published upload",
            created_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
        )
        session.add_all((first, published, DiscussionPost(author_id=demo.id, author_label="Demo", body="Demo post")))
        session.flush()
        hidden_id, published_id = first.id, published.id
        for upload_id, publication_status, discussion_post_id in (
            ("draft", "draft", None),
            ("pending", "pending_review", None),
            ("public", "published", published_id),
        ):
            session.add(CreatorVideoUpload(
                id=upload_id, user_id=alice, client_upload_id=upload_id, caption=upload_id,
                issue_slug="housing-rent", publication_status=publication_status, discussion_post_id=discussion_post_id,
                mime_type="video/mp4", size_bytes=1, rights_confirmed_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
                created_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
            ))
        session.commit()

    path = "/discussions/admin/posts"
    image_path = f"{path}/{hidden_id}/image"
    assert client.get(path).status_code == 401
    _as_user(app, Session, alice)
    assert client.get(path).status_code == 403
    assert client.get(image_path).status_code == 403
    assert client.get("/discussions/images/admin-image").status_code == 404

    _as_user(app, Session, bob)
    response = client.get(path, params={"limit": 2})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["total"] == 3
    assert [(item["post_id"], item["upload_id"], item["kind"]) for item in response.json()["items"]] == [
        (None, "pending", "uploaded_video"),
        (published_id, "public", "uploaded_video"),
    ]
    filtered = client.get(path, params={"status": "hidden", "kind": "image", "q": "HOUSING"}).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["post_id"] == hidden_id
    assert filtered["items"][0]["has_image"] is True
    assert client.get(path, params={"offset": 2}).json()["items"] == filtered["items"]
    assert client.get(path, params={"q": "%"}).json()["total"] == 0
    image = client.get(image_path)
    assert image.content == b"webp"
    assert image.headers["Cache-Control"] == "private, no-store"


def test_curated_thread_is_idempotent_paginated_and_source_backed():
    _, client, Session = _environment()
    _seed(Session)
    response = client.get("/discussions?limit=1&offset=0")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == payload["limit"] == 1
    item = payload["items"][0]
    assert item["moderation_status"] == "published"
    assert [attachment["type"] for attachment in item["attachments"]] == ["bill", "issue", "source", "video"]
    source = next(value for value in item["attachments"] if value["type"] == "source")["source"]
    assert source["url"].startswith("https://") and source["publisher"] == "Congress.gov"
    assert client.get("/discussions", params={"issue_slug": "housing-rent"}).json()["total"] == 1
    assert client.get("/discussions", params={"issue_slug": "not-reviewed"}).json()["total"] == 0
    detail = client.get(f"/discussions/{item['id']}?reply_limit=1").json()
    assert detail["reply_total"] == 0 and detail["replies"] == []
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"DiscussionFeedResponse", "DiscussionDetailResponse", "ReplyCreatedResponse"} <= set(schemas)


def test_discussion_feed_uses_keyset_cursor_without_exact_count_query():
    _, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        session.add_all([
            DiscussionPost(author_label=f"Member {index}", body=f"Cursor post {index}", moderation_status="published")
            for index in range(4)
        ])
        session.commit()

    statements = []
    engine = Session.kw["bind"]

    def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", capture)
    try:
        first = client.get("/discussions", params={"limit": 2}).json()
        second = client.get("/discussions", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    assert first["has_more"] is True and first["total_is_estimate"] is True
    assert first["next_cursor"]
    assert {item["id"] for item in first["items"]}.isdisjoint(item["id"] for item in second["items"])
    assert not any("count(*)" in statement and "discussion_posts" in statement for statement in statements)
    assert client.get("/discussions", params={"limit": 2, "offset": 1, "cursor": first["next_cursor"]}).status_code == 422


def test_community_feed_filters_structured_proposals_and_videos_without_duplicate_stores():
    _, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        proposal = DiscussionPost(author_label="Alice", body="Build more homes near transit", moderation_status="published")
        proposal.attachments.extend([
            DiscussionAttachment(attachment_type="issue", issue_slug="housing-rent", label="Housing & Rent"),
            DiscussionAttachment(attachment_type="solution", solution_id=42, label="Build near transit"),
        ])
        session.add(proposal)
        session.commit()
    proposals = client.get("/discussions", params={"issue_slug": "housing-rent", "content": "proposals"}).json()
    videos = client.get("/discussions", params={"issue_slug": "housing-rent", "content": "videos"}).json()
    discussions = client.get("/discussions", params={"issue_slug": "housing-rent", "content": "discussions"}).json()
    assert proposals["total"] == 1 and proposals["items"][0]["body"] == "Build more homes near transit"
    assert videos["total"] == 0
    assert discussions["total"] == 0
    assert all(not any(attachment["type"] in {"solution", "video"} for attachment in item["attachments"]) for item in discussions["items"])


def test_discuss_continuation_reuses_reviewed_records_without_duplicating_community_posts():
    _, client, Session = _environment()
    _seed(Session)
    response = client.get("/discussions/continuation")
    assert response.status_code == 200
    payload = response.json()
    assert payload["reviewed_videos"]
    assert all(item["content_origin"] == "reviewed" for item in payload["reviewed_videos"])
    assert len({item["video_id"] for item in payload["reviewed_videos"]}) == len(payload["reviewed_videos"])
    assert payload["agenda"][0]["slug"] == "housing-rent"
    assert payload["bills"] and payload["bills"][0]["bill_id"]


def test_video_comments_endpoint_uses_the_shared_published_conversation():
    _, client, Session = _environment()
    _seed(Session)

    response = client.get("/discussions/videos/housing-rent-why-rents-move")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["body"].startswith("What should Congress prioritize")
    assert client.get("/discussions/videos/not-a-video").status_code == 404


def test_community_video_comments_use_the_canonical_post_without_a_second_page():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        post = DiscussionPost(author_id=alice_id, author_label="Alice", body="A community video", moderation_status="published")
        post.video_link = DiscussionVideoLink(
            provider="youtube", provider_video_id="abcdefghijk",
            canonical_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        session.add(post)
        session.commit()
        post_id = post.id

    response = client.get(f"/discussions/videos/community-{post_id}")
    assert response.status_code == 200
    assert response.json()["items"][0]["id"] == post_id

    _as_user(app, Session, alice_id)
    created = client.post(f"/discussions/videos/community-{post_id}/comments", json={"body": "Keep this with the video."})
    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"
    with Session() as session:
        reply = session.get(DiscussionReply, created.json()["id"])
        assert reply.post_id == post_id
        assert reply.body == "Keep this with the video."
        assert reply.moderation_status == "published"
    assert client.get(f"/discussions/videos/community-{post_id}").json()["items"][0]["reply_count"] == 1


def test_discussion_detail_batches_reply_engagement_queries():
    app, client, Session = _environment()
    alice_id, bob_id = _seed(Session)
    with Session() as session:
        post = DiscussionPost(
            author_id=alice_id,
            author_label="Alice",
            body="A busy community video",
            moderation_status="published",
        )
        post.video_link = DiscussionVideoLink(
            provider="youtube",
            provider_video_id="abcdefghijk",
            canonical_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        session.add(post)
        session.flush()
        for index in range(20):
            reply = DiscussionReply(
                post_id=post.id,
                author_id=bob_id,
                body=f"Reply {index}",
                moderation_status="published",
            )
            session.add(reply)
            session.flush()
            session.add(DiscussionReaction(
                user_id=alice_id,
                target_type="reply",
                target_id=reply.id,
                reaction="like",
            ))
        session.commit()
        post_id = post.id

    _as_user(app, Session, alice_id)
    assert client.get(f"/discussions/{post_id}").status_code == 200

    selects = []
    engine = Session.kw["bind"]

    def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        response = client.get(f"/discussions/{post_id}")
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    assert response.status_code == 200
    assert len(response.json()["replies"]) == 20
    assert all(reply["viewer_reactions"] == ["like"] for reply in response.json()["replies"])
    assert len(selects) <= 15


def test_comments_stay_available_before_creator_video_schema_is_installed():
    _, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        post = DiscussionPost(
            author_label="Alice",
            body="A community video",
            moderation_status="published",
        )
        post.video_link = DiscussionVideoLink(
            provider="youtube",
            provider_video_id="abcdefghijk",
            canonical_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        session.add(post)
        session.commit()
        post_id = post.id

    CreatorVideoUpload.__table__.drop(bind=Session.kw["bind"])

    response = client.get(f"/discussions/videos/community-{post_id}")
    assert response.status_code == 200
    assert response.json()["items"][0]["native_video"] is None


def test_video_comment_requires_auth_and_is_published_before_moderation():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    endpoint = "/discussions/videos/housing-rent-why-rents-move/comments"

    assert client.post(endpoint, json={"body": "Housing evidence matters."}).status_code == 401
    _as_user(app, Session, alice_id)
    created = client.post(endpoint, json={"body": "  Housing evidence matters.  "})
    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"

    with Session() as session:
        post = session.get(DiscussionPost, created.json()["id"])
        assert post.body == "Housing evidence matters."
        assert post.moderation_status == "published"
        attachments = session.query(DiscussionAttachment).filter_by(post_id=post.id).all()
        assert {
            (item.attachment_type, item.video_id or item.issue_slug)
            for item in attachments
        } == {
            ("issue", "housing-rent"),
            ("video", "housing-rent-why-rents-move"),
        }

    assert client.get("/discussions/videos/housing-rent-why-rents-move").json()["total"] == 2
    assert client.post("/discussions/videos/not-a-video/comments", json={"body": "No target"}).status_code == 404


def test_hidden_content_is_not_public_and_invalid_fixture_writes_nothing():
    _, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        session.add(DiscussionPost(author_label="Hidden", body="private moderation state", moderation_status="hidden"))
        session.commit()
    assert client.get("/discussions").json()["total"] == 1

    payload = deepcopy(_discuss_fixture())
    payload["threads"].append(deepcopy(payload["threads"][0]))
    with Session() as session:
        try:
            load_discuss(payload, session)
            assert False, "invalid fixture should fail"
        except DiscussFixtureValidationError:
            pass
        assert session.query(DiscussionPost).count() == 2


def test_reply_requires_auth_is_rate_limited_and_validates_parent(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    post_id = client.get("/discussions").json()["items"][0]["id"]
    assert client.post(f"/discussions/{post_id}/replies", json={"body": "hello"}).status_code == 401

    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.REPLY_LIMIT", 1)
    created = client.post(f"/discussions/{post_id}/replies", json={"body": "Evidence should lead the discussion."})
    assert created.status_code == 201
    assert client.post(f"/discussions/{post_id}/replies", json={"body": "Second"}).status_code == 429
    assert client.post(f"/discussions/{post_id}/replies", json={"body": "   "}).status_code in {422, 429}


def test_reports_are_private_and_blocks_filter_the_authenticated_feed():
    app, client, Session = _environment()
    alice_id, bob_id = _seed(Session)
    with Session() as session:
        bob_post = DiscussionPost(author_id=bob_id, author_label="Bob", body="Bob's published view")
        session.add(bob_post)
        session.commit()
        bob_post_id = bob_post.id

    _as_user(app, Session, alice_id)
    report = client.post("/discussions/reports", json={"target_type": "post", "target_id": bob_post_id, "reason": "other", "details": "Private context"})
    assert report.status_code == 201 and report.json() == {"status": "received"}
    assert "Private context" not in str(client.get("/discussions").json())
    assert client.post("/discussions/reports", json={"target_type": "post", "target_id": bob_post_id, "reason": "other"}).status_code == 409

    blocked = client.post(f"/discussions/blocks/{bob_id}")
    assert blocked.status_code == 201
    feed = client.get("/discussions").json()
    assert all(item["author"]["id"] != bob_id for item in feed["items"])
    with Session() as session:
        assert session.query(DiscussionReport).count() == 1
        assert session.query(DiscussionBlock).count() == 1


def test_post_reactions_are_public_and_bookmarks_remain_private_and_idempotent():
    app, client, Session = _environment()
    alice_id, bob_id = _seed(Session)
    post_id = client.get("/discussions").json()["items"][0]["id"]

    assert client.put(f"/discussions/{post_id}/reactions/like").status_code == 401
    assert client.put(f"/discussions/{post_id}/bookmark").status_code == 401
    _as_user(app, Session, alice_id)
    first = client.put(f"/discussions/{post_id}/reactions/like")
    second = client.put(f"/discussions/{post_id}/reactions/like")
    assert first.json()["reactions"]["like"] == second.json()["reactions"]["like"] == 1
    assert client.put(f"/discussions/{post_id}/bookmark").json() == {"bookmarked": True}
    assert client.put(f"/discussions/{post_id}/bookmark").json() == {"bookmarked": True}

    viewer_feed = client.get("/discussions").json()["items"][0]
    assert viewer_feed["viewer_reactions"] == ["like"]
    assert viewer_feed["viewer_bookmarked"] is True
    assert viewer_feed["reactions"] == {"like": 1, "insightful": 0, "disagree": 0}

    _as_user(app, Session, bob_id)
    public_feed = client.get("/discussions").json()["items"][0]
    assert public_feed["reactions"]["like"] == 1
    assert public_feed["viewer_reactions"] == []
    assert public_feed["viewer_bookmarked"] is False

    _as_user(app, Session, alice_id)
    assert client.delete(f"/discussions/{post_id}/reactions/like").json()["reactions"]["like"] == 0
    assert client.delete(f"/discussions/{post_id}/bookmark").json() == {"bookmarked": False}


def test_users_can_follow_and_unfollow_discussion_authors():
    app, client, Session = _environment()
    alice_id, bob_id = _seed(Session)
    _as_user(app, Session, alice_id)
    assert client.get(f"/discussions/users/{bob_id}/follow").json() == {"following": False}
    assert client.put(f"/discussions/users/{bob_id}/follow").json() == {"following": True}
    assert client.put(f"/discussions/users/{bob_id}/follow").json() == {"following": True}
    with Session() as session:
        assert session.query(DiscussionFollow).filter_by(follower_id=alice_id, followed_id=bob_id).count() == 1
    assert client.delete(f"/discussions/users/{bob_id}/follow").json() == {"following": False}
    with Session() as session:
        assert session.query(DiscussionReaction).count() == 0
        assert session.query(DiscussionBookmark).count() == 0


def test_social_post_is_normalized_connected_to_an_agenda_and_published_immediately():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    assert client.post("/discussions", json={"body": "Worth discussing", "video_url": "https://youtu.be/maODCSHgPww"}).status_code == 401

    _as_user(app, Session, alice_id)
    created = client.post("/discussions", json={
        "body": "  What policy tradeoff does this highlight?  ",
        "video_url": "https://www.youtube.com/watch?v=maODCSHgPww&utm_source=test",
        "issue_slug": "housing-rent",
    })
    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"
    with Session() as session:
        post = session.get(DiscussionPost, created.json()["id"])
        assert post.body == "What policy tradeoff does this highlight?"
        assert post.moderation_status == "published"
        assert post.video_link.canonical_url == "https://www.youtube.com/watch?v=maODCSHgPww"

    public = client.get(f"/discussions/{created.json()['id']}")
    assert public.status_code == 200
    assert public.json()["video_link"] == {
        "provider": "youtube",
        "provider_video_id": "maODCSHgPww",
        "canonical_url": "https://www.youtube.com/watch?v=maODCSHgPww",
        "frame_aspect": "landscape",
        "frame_ratio": None,
    }

    cases = (
        ("https://www.tiktok.com/@civic.creator/video/7512345678901234567?lang=en", "tiktok", "7512345678901234567", "https://www.tiktok.com/@civic.creator/video/7512345678901234567"),
        ("https://www.facebook.com/civic.page/videos/123456789012345/?tracking=1", "facebook", "123456789012345", "https://www.facebook.com/civic.page/videos/123456789012345"),
        ("https://www.instagram.com/reel/ABC_def-123/?utm_source=share", "instagram", "ABC_def-123", "https://www.instagram.com/reel/ABC_def-123/"),
    )
    for url, provider, provider_id, canonical_url in cases:
        response = client.post("/discussions", json={
            "body": f"Review this {provider} source",
            "video_url": url,
            "issue_slug": "housing-rent",
        })
        assert response.status_code == 201
        assert response.json()["moderation_status"] == "published"
        with Session() as session:
            link = session.get(DiscussionPost, response.json()["id"]).video_link
            assert (link.provider, link.provider_video_id, link.canonical_url) == (provider, provider_id, canonical_url)



def test_tiktok_mobile_share_link_is_resolved_before_publish(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    def resolve(url, *, allow_redirects, **kwargs):
        assert allow_redirects is False
        if url.startswith("https://www.tiktok.com/t/"):
            return _facebook_response(
                url,
                status=302,
                location="https://www.tiktok.com/@civic.creator/video/7512345678901234567?lang=en",
            )
        return _facebook_response(url)

    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={
        "body": "",
        "video_url": "https://www.tiktok.com/t/ZPNCsyELV/",
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "tiktok",
        "provider_video_id": "7512345678901234567",
        "canonical_url": "https://www.tiktok.com/@civic.creator/video/7512345678901234567",
        "frame_aspect": "portrait",
        "frame_ratio": None,
    }


def test_instagram_share_link_is_resolved_before_publish(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    share_url = "https://www.instagram.com/share/E8lLacCGM"

    def resolve(url, **kwargs):
        assert url == share_url
        assert kwargs["allow_redirects"] is False
        return _facebook_response(
            url,
            status=302,
            location="https://www.instagram.com/reel/DhBY4UhBYpr/?dmpr=test",
        )

    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={
        "video_url": share_url,
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "instagram",
        "provider_video_id": "DhBY4UhBYpr",
        "canonical_url": "https://www.instagram.com/reel/DhBY4UhBYpr/",
        "frame_aspect": "landscape",
        "frame_ratio": None,
    }


def test_instagram_share_link_rejects_redirect_outside_instagram(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    share_url = "https://www.instagram.com/share/UnsafeToken"

    monkeypatch.setattr(
        "routers.discussions.requests.get",
        lambda url, **kwargs: _facebook_response(
            url,
            status=302,
            location="https://evil.example/reel/DhBY4UhBYpr/",
        ),
    )
    created = client.post("/discussions", json={
        "video_url": share_url,
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 422
    assert created.json()["detail"] == "Instagram share link redirected outside Instagram"


def test_tiktok_photo_share_link_is_published_as_a_post(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    def resolve(url, *, allow_redirects, **kwargs):
        assert allow_redirects is False
        if url == "https://www.tiktok.com/t/ZPFRAeKku/":
            return _facebook_response(
                url,
                status=302,
                location="https://www.tiktok.com/@al_pachinohimselff/photo/7717984928373165333?_r=1",
            )
        return _facebook_response(url)

    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={
        "body": "Are u scared? 😱",
        "video_url": "https://www.tiktok.com/t/ZPFRAeKku/",
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["body"] == "Are u scared? 😱"
    assert detail["video_link"] == {
        "provider": "tiktok",
        "provider_video_id": "7717984928373165333",
        "canonical_url": "https://www.tiktok.com/@al_pachinohimselff/photo/7717984928373165333",
        "frame_aspect": "portrait",
        "frame_ratio": None,
    }
    assert created.json()["content_kind"] == "post"
    assert client.get("/discussions", params={"content": "discussions"}).json()["total"] == 1
    assert client.get("/discussions", params={"content": "videos"}).json()["total"] == 0

    source = BytesIO()
    Image.new("RGB", (360, 640), "red").save(source, format="JPEG")
    calls = []

    def download(url, **kwargs):
        calls.append(url)
        if url == "https://www.tiktok.com/oembed":
            assert kwargs["params"]["url"] == "https://www.tiktok.com/@al_pachinohimselff/video/7717984928373165333"
            return b'{"thumbnail_url":"https://p16-sign.tiktokcdn.com/cover.jpg"}', "application/json"
        assert url == "https://p16-sign.tiktokcdn.com/cover.jpg"
        return source.getvalue(), "image/jpeg"

    monkeypatch.setattr("routers.videos.download_media", download)
    path = f"/videos/community/{detail['id']}/share.jpg"
    preview = client.get(path)
    assert Image.open(BytesIO(preview.content)).getpixel((600, 315))[0] > 240
    assert client.get(path).content == preview.content
    assert len(calls) == 2
    with Session() as session:
        link = session.get(DiscussionPost, detail["id"]).video_link
        assert link.canonical_url == detail["video_link"]["canonical_url"]
        assert Image.open(BytesIO(link.poster_data)).size == (360, 640)


def test_tiktok_short_link_rejects_non_tiktok_redirect_before_following(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    requested = []

    def resolve(url, *, allow_redirects, **kwargs):
        requested.append(url)
        assert allow_redirects is False
        return _facebook_response(url, status=302, location="http://127.0.0.1/admin")

    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    response = client.post("/discussions", json={
        "body": "",
        "video_url": "https://vm.tiktok.com/ZPNCsyELV/",
        "issue_slug": "housing-rent",
    })

    assert response.status_code == 422
    assert response.json()["detail"] == "TikTok share link redirected outside TikTok"
    assert requested == ["https://vm.tiktok.com/ZPNCsyELV/"]


def _facebook_response(url, *, status=200, location=None, text=""):
    response = requests.Response()
    response.url = url
    response.status_code = status
    response.encoding = "utf-8"
    response._content = text.encode("utf-8")
    response._content_consumed = True
    if location:
        response.headers["Location"] = location
    return response


def test_copied_facebook_reel_link_is_published_from_its_redirect(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    share_url = "https://www.facebook.com/share/r/18efU5j88S/?mibextid=wwXIfr"

    def resolve(url, *, allow_redirects, proxies, **kwargs):
        assert url == share_url
        assert allow_redirects is False
        assert proxies is None
        return _facebook_response(
            url, status=302, location="/reel/1046758867679303/?fs=e&mibextid=wwXIfr",
        )

    monkeypatch.setattr("routers.discussions._webshare_proxy_url", lambda: "http://proxy.example")
    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={"video_url": share_url, "issue_slug": "housing-rent"})

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "facebook",
        "provider_video_id": "1046758867679303",
        "canonical_url": "https://www.facebook.com/reel/1046758867679303",
        "frame_aspect": "portrait",
        "frame_ratio": None,
    }


def test_facebook_video_share_link_is_resolved_before_publish(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    calls = []

    def resolve(url, **kwargs):
        calls.append((url, kwargs))
        if kwargs["proxies"] is None:
            return _facebook_response(url, status=403)
        return _facebook_response(url, status=302, location="/reel/9988776655443322/?fs=e")

    monkeypatch.setattr(
        "routers.discussions._webshare_proxy_url",
        lambda: "http://proxy-user:proxy-password@p.webshare.io:80",
    )
    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={
        "body": "",
        "video_url": "https://www.facebook.com/share/v/1ProxyFallbackToken/",
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    assert calls[0][0] == "https://www.facebook.com/share/v/1ProxyFallbackToken/"
    assert calls[-1][1]["allow_redirects"] is False
    assert calls[-1][1]["proxies"] == {
        "http": "http://proxy-user:proxy-password@p.webshare.io:80",
        "https": "http://proxy-user:proxy-password@p.webshare.io:80",
    }
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "facebook",
        "provider_video_id": "9988776655443322",
        "canonical_url": "https://www.facebook.com/watch/?v=9988776655443322",
        "frame_aspect": "portrait",
        "frame_ratio": None,
    }
    feed_video = next(
        item for item in client.get("/videos", params={"limit": 100}).json()["videos"]
        if item["video_id"] == f"community-{created.json()['id']}"
    )
    assert feed_video["delivery"]["frame_aspect"] == "portrait"


def test_facebook_video_share_resolves_mobile_story_redirect(monkeypatch):
    from routers.discussions import _resolve_facebook_video_share

    def redirect(url, **kwargs):
        assert "/share/v/" in url
        return _facebook_response(url, status=302, location=(
            "https://www.facebook.com/story.php?story_fbid=1729816401824095&id=61552402799781"
        ))

    monkeypatch.setattr("routers.discussions.requests.get", redirect)
    assert _resolve_facebook_video_share("https://www.facebook.com/share/v/OtherToken/") == (
        "facebook", "1729816401824095", "https://www.facebook.com/watch/?v=1729816401824095",
    )


@pytest.mark.parametrize("share,video_id,canonical", [
    ("r/1JZJM1kpfQ", "1381393410775584", "https://www.facebook.com/reel/1381393410775584"),
    ("v/1HGnBXSUdL", "1729816401824095", "https://www.facebook.com/watch/?v=1729816401824095"),
])
def test_known_facebook_share_posts_without_a_network_redirect(monkeypatch, share, video_id, canonical):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr(
        "routers.discussions.requests.get",
        lambda *args, **kwargs: pytest.fail("verified share token should not use the network"),
    )

    created = client.post("/discussions", json={
        "video_url": f"https://www.facebook.com/share/{share}/?mibextid=wwXIfr",
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "facebook",
        "provider_video_id": video_id,
        "canonical_url": canonical,
        "frame_aspect": "portrait",
        "frame_ratio": None,
    }


def test_facebook_share_reel_can_be_found_in_interstitial_html(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    monkeypatch.setattr("routers.discussions._webshare_proxy_url", lambda: None)
    monkeypatch.setattr(
        "routers.discussions.requests.get",
        lambda url, **kwargs: _facebook_response(
            url, text=r'<script>window.location="https:\/\/www.facebook.com\/reel\/8877665544332211"</script>',
        ),
    )
    created = client.post("/discussions", json={
        "video_url": "https://www.facebook.com/share/r/1HtmlFallbackToken/",
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"]["provider_video_id"] == "8877665544332211"
    assert detail["video_link"]["canonical_url"] == "https://www.facebook.com/reel/8877665544332211"


def test_facebook_video_share_link_rejects_a_redirect_outside_facebook(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    share_url = "https://www.facebook.com/share/r/1UnsafeRedirectToken/"

    def resolve(url, **kwargs):
        assert url == share_url
        return _facebook_response(url, status=302, location="https://evil.example/reel/4568169360103777")

    monkeypatch.setattr("routers.discussions.requests.get", resolve)
    created = client.post("/discussions", json={
        "video_url": share_url,
        "issue_slug": "housing-rent",
    })

    assert created.status_code == 422
    assert created.json()["detail"] == "Facebook video share link did not resolve to a public Facebook video"


def test_legacy_facebook_share_video_rows_are_backfilled(monkeypatch):
    app, _, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        legacy_post = DiscussionPost(
            author_id=alice_id,
            author_label="Alice",
            body="Shared a Facebook video.",
            moderation_status="published",
        )
        legacy_post.video_link = DiscussionVideoLink(
            provider="facebook",
            provider_video_id="1F74VrrQ7k",
            canonical_url="https://www.facebook.com/share/v/1F74VrrQ7k/",
        )
        redirected_post = DiscussionPost(
            author_id=alice_id,
            author_label="Alice",
            body="Shared a Facebook video.",
            moderation_status="published",
        )
        redirected_post.video_link = DiscussionVideoLink(
            provider="facebook",
            provider_video_id="4568169360103777",
            canonical_url="https://www.facebook.com/reel/4568169360103777",
        )
        session.add_all((legacy_post, redirected_post))
        session.commit()
        post_ids = (legacy_post.id, redirected_post.id)

    monkeypatch.setattr(
        "routers.discussions.requests.get",
        lambda *args, **kwargs: pytest.fail("verified share token should not use the network"),
    )
    with Session() as session:
        updated, failures = migrate_facebook_share_video_links(session)
        rows = (
            session.query(DiscussionVideoLink)
            .filter(DiscussionVideoLink.post_id.in_(post_ids))
            .order_by(DiscussionVideoLink.post_id.asc())
            .all()
        )
        assert updated == 2
        assert failures == []
        assert [row.provider_video_id for row in rows] == [
            "4568169360103777",
            "4568169360103777",
        ]
        assert {row.canonical_url for row in rows} == {
            "https://www.facebook.com/watch/?v=4568169360103777",
        }

    with Session() as session:
        updated, failures = migrate_facebook_share_video_links(session)
        assert updated == 0
        assert failures == []


def test_facebook_share_migration_adds_legacy_frame_aspect_column():
    _, _, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        post = DiscussionPost(
            author_id=alice_id,
            author_label="Alice",
            body="Shared before frame metadata was stored.",
            moderation_status="published",
        )
        post.video_link = DiscussionVideoLink(
            provider="facebook",
            provider_video_id="1197674469801264",
            canonical_url="https://www.facebook.com/watch/?v=1197674469801264",
        )
        wide_post = DiscussionPost(
            author_id=alice_id,
            author_label="Alice",
            body="A wide video shared as a Reel.",
            moderation_status="published",
            video_link=DiscussionVideoLink(
                provider="facebook",
                provider_video_id="1114315878292327",
                canonical_url="https://www.facebook.com/reel/1114315878292327",
                frame_aspect="portrait",
            ),
        )
        session.add_all([post, wide_post])
        session.commit()
        video_link_id = post.video_link.id
        wide_link_id = wide_post.video_link.id
        session.execute(text("ALTER TABLE discussion_video_links DROP COLUMN frame_aspect"))
        session.execute(text("ALTER TABLE discussion_video_links DROP COLUMN frame_ratio"))
        session.commit()

    with Session() as session:
        updated, failures = migrate_facebook_share_video_links(session)
        assert updated == 1
        assert failures == []
        assert {"frame_aspect", "frame_ratio"} <= {
            str(column["name"])
            for column in inspect(session.connection()).get_columns("discussion_video_links")
        }
        assert session.get(DiscussionVideoLink, video_link_id).frame_aspect == "portrait"
        assert session.get(DiscussionVideoLink, wide_link_id).frame_ratio == pytest.approx(16 / 9)



def test_text_only_post_is_allowed_and_published_for_an_authenticated_user():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    created = client.post("/discussions", json={"body": "  What evidence should we examine next?  "})
    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"
    with Session() as session:
        post = session.get(DiscussionPost, created.json()["id"])
        assert post.body == "What evidence should we examine next?"
        assert post.moderation_status == "published"
        assert post.video_link is None


def test_facebook_share_post_is_published_as_a_discussion_link_card_without_an_agenda_match(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.fetch_social_metadata", lambda provider, url: "")
    monkeypatch.setattr("routers.discussions.moderate_discussion_record", lambda *args: None)
    monkeypatch.setattr("routers.discussions.summarize_discussion_video", lambda *args: None)

    created = client.post("/discussions", json={
        "video_url": "https://www.facebook.com/share/1Dkn9QoujF/?mibextid=wwXIfr",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["body"] == "Shared a Facebook post."
    assert detail["attachments"] == []
    assert detail["video_link"] == {
        "provider": "facebook",
        "provider_video_id": "1Dkn9QoujF",
        "canonical_url": "https://www.facebook.com/share/1Dkn9QoujF/",
        "frame_aspect": "landscape",
        "frame_ratio": None,
    }
    discussions = client.get("/discussions", params={"content": "discussions"}).json()["items"]
    videos = client.get("/discussions", params={"content": "videos"}).json()["items"]
    assert [item["id"] for item in discussions] == [created.json()["id"]]
    assert videos == []


def test_instagram_photo_post_is_a_discussion_link_card_not_a_video(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.fetch_social_metadata", lambda provider, url: "")
    monkeypatch.setattr("routers.discussions.moderate_discussion_record", lambda *args: None)
    monkeypatch.setattr("routers.discussions.summarize_discussion_video", lambda *args: None)

    created = client.post("/discussions", json={
        "video_url": "https://www.instagram.com/p/ABC_def-123/?igsh=test",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["body"] == "Shared an Instagram post."
    assert detail["video_link"]["canonical_url"] == "https://www.instagram.com/p/ABC_def-123/"
    discussions = client.get("/discussions", params={"content": "discussions"}).json()["items"]
    videos = client.get("/discussions", params={"content": "videos"}).json()["items"]
    assert [item["id"] for item in discussions] == [created.json()["id"]]
    assert videos == []


@pytest.mark.parametrize("url", [
    "https://www.reddit.com/r/AskFoodHistorians/s/VN3HxogZCy",
    "https://www.reddit.com/r/redscarepod/s/3oYoCewi8H",
])
def test_reddit_share_without_video_or_commentary(monkeypatch, url):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.moderate_discussion_record", lambda *args: None)
    created = client.post("/discussions", json={"link_url": url + "?utm_source=share"})
    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["body"] == url
    assert detail["video_link"] is None
    monkeypatch.setattr("routers.discussions.reddit_preview", lambda source: {"title": "Example"} if source == url else None)
    assert client.get(f"/discussions/{detail['id']}/reddit-preview").json() == {"title": "Example"}
    assert client.post("/discussions/check-link", json={"video_url": url}).json()["duplicate"]
    for invalid in ["https://reddit.com/r/news/", url.replace("reddit.com", "reddit.com.example.org")]:
        assert client.post("/discussions", json={"link_url": invalid}).status_code == 422


def test_x_status_link_is_normalized_and_published_as_a_discussion_card(monkeypatch):
    monkeypatch.setattr("routers.discussions.link_description", lambda *args: None)
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.moderate_discussion_record", lambda *args: None)

    created = client.post("/discussions", json={
        "link_url": "https://x.com/eventsukraine/status/2129487151561925068?a=NjbehJawp7QLntfdqPs&s=46",
    })

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["body"] == "https://x.com/eventsukraine/status/2129487151561925068"
    assert detail["video_link"] is None
    discussions = client.get("/discussions", params={"content": "discussions"}).json()["items"]
    assert [item["id"] for item in discussions] == [created.json()["id"]]


def test_only_the_author_can_edit_or_delete_a_post_without_replacing_its_media():
    app, client, Session = _environment()
    alice_id, bob_id = _seed(Session)
    with Session() as session:
        session.add(Issue(slug="immigration", title="Immigration"))
        session.commit()

    _as_user(app, Session, alice_id)
    created = client.post("/discussions", json={
        "body": "Original take",
        "video_url": "https://www.youtube.com/watch?v=maODCSHgPww",
        "issue_slug": "housing-rent",
    })
    assert created.status_code == 201
    post_id = created.json()["id"]
    owner_view = client.get(f"/discussions/{post_id}").json()
    assert owner_view["viewer_is_author"] is True

    _as_user(app, Session, bob_id)
    assert client.patch(f"/discussions/{post_id}", json={"body": "Hijacked"}).status_code == 403
    assert client.delete(f"/discussions/{post_id}").status_code == 403
    assert client.get(f"/discussions/{post_id}").json()["viewer_is_author"] is False

    _as_user(app, Session, alice_id)
    updated = client.patch(f"/discussions/{post_id}", json={
        "body": "Updated take",
        "issue_slug": "immigration",
    })
    assert updated.status_code == 200
    assert updated.json()["body"] == "Updated take"
    assert updated.json()["viewer_is_author"] is True
    assert updated.json()["attachments"][0]["reference_id"] == "immigration"
    assert updated.json()["video_link"]["canonical_url"] == "https://www.youtube.com/watch?v=maODCSHgPww"

    deleted = client.delete(f"/discussions/{post_id}")
    assert deleted.status_code == 200 and deleted.json() == {"status": "deleted"}
    assert client.get(f"/discussions/{post_id}").status_code == 404
    with Session() as session:
        post = session.get(DiscussionPost, post_id)
        assert post.moderation_status == "removed"
        assert post.video_link.canonical_url == "https://www.youtube.com/watch?v=maODCSHgPww"


@pytest.mark.parametrize("avatar", ["", "https://pbs.twimg.com/profile_images/123/avatar.jpg"])
def test_x_text_card_uses_full_source_and_matched_author(monkeypatch, avatar):
    from routers import videos

    markup = f"""<meta property="og:url" content="https://x.com/Example/status/123458">
    <meta property="og:title" content="Sample &amp; Co (@Example)">
    <meta property="og:description" content="First sentence. The complete ending.">
    <meta property="og:image" content="{avatar}">"""
    monkeypatch.setattr(videos, "download_media", lambda *a, **kw: (markup.encode(), "text/html"))
    videos._x_cover.cache_clear()
    from services import x_share_card
    monkeypatch.setattr(x_share_card, "_details", lambda *_: {})
    original = videos.render_x_card
    calls = []

    def render(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(videos, "render_x_card", render)
    card = Image.open(BytesIO(videos._x_cover("123458")))
    assert card.size == (1200, 630)
    assert calls == [("Sample & Co", "Example", "First sentence. The complete ending.", "123458")]
    videos._x_cover.cache_clear()
    markup = markup.replace("@Example", "@SomebodyElse")
    with pytest.raises(ValueError):
        videos._x_cover("123458")


@pytest.mark.parametrize("provider,kind", [("x", "media"), ("x", "amplify_video_thumb"), ("instagram", "p"), ("instagram", "reel")])
def test_social_share_cover_preserves_portrait_and_checks_visibility(monkeypatch, provider, kind):
    from routers import videos

    videos._x_cover.cache_clear()
    _, client, Session = _environment()
    _seed(Session)
    with Session() as db:
        post = DiscussionPost(author_label="Alice", body="My post", moderation_status="published")
        if provider == "instagram":
            post.video_link = DiscussionVideoLink(provider="instagram", provider_video_id="AbC_123",
                canonical_url=f"https://www.instagram.com/{kind}/AbC_123/")
            if kind == "reel":
                post.attachments.append(DiscussionAttachment(attachment_type="issue", issue_slug="housing-rent"))
            page = "https://www.instagram.com/p/AbC_123/embed/"
            image = "https://scontent.cdninstagram.com/cover.jpg?a=1&b=2"
            markup = '<img src="https://scontent.cdninstagram.com/avatar.jpg"><img class="EmbeddedMediaImage" src="https://scontent.cdninstagram.com/cover.jpg?a=1&amp;b=2">'
        else:
            post.body += "\nhttps://x.com/example/status/12345678"
            page = "https://fxtwitter.com/i/status/12345678"
            image = f"https://pbs.twimg.com/{kind}/123/photo.jpg"
            markup = f'<meta property="og:url" content="https://x.com/example/status/12345678"><meta content="{image}" property="og:image">'
        db.add(post)
        db.commit()
        path = f"/videos/community/{post.id}/share.jpg"
        source = BytesIO()
        Image.new("RGB", (300, 600), "red").save(source, format="JPEG")
        calls = []

        def download(url, **kwargs):
            calls.append(url)
            if url == page:
                assert kwargs["max_redirects"] == 0
                return markup.encode(), "text/html"
            assert url == image
            with pytest.raises(ValueError):
                kwargs["validate_url"]("https://pbs.twimg.com.evil.test/media/photo.jpg")
            return source.getvalue(), "image/jpeg"

        monkeypatch.setattr(videos, "download_media", download)
        response = client.get(path)
        assert Image.open(BytesIO(response.content)).getpixel((600, 315))[0] > 240
        assert client.get(path).content == response.content
        assert calls == [page, image]
        post.moderation_status = "hidden"
        db.commit()
        assert client.get(path).status_code == 404
    videos._x_cover.cache_clear()


@pytest.mark.parametrize("status,src", [
    ("123456", "https://pbs.twimg.com/media/other.jpg"),
    ("123457", "https://pbs.twimg.com/profile_images/user.jpg"),
    ("123457", "http://pbs.twimg.com/media/photo.jpg"),
    ("123457", ""),
])
def test_x_cover_rejects_unrelated_or_missing_media(monkeypatch, status, src):
    from routers import videos

    def download(url, **kwargs):
        assert url == "https://fxtwitter.com/i/status/123457"
        markup = f'<meta property="og:url" content="https://x.com/user/status/{status}"><meta property="og:image" content="{src}">'
        return markup.encode(), "text/html"

    monkeypatch.setattr(videos, "download_media", download)
    with pytest.raises(ValueError):
        videos._x_cover("123457")


def test_public_share_card_uses_video_poster_or_caption_and_respects_moderation(monkeypatch):
    _, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        post = DiscussionPost(author_label="Alice", body="Shared a Facebook video.", moderation_status="published")
        post.attachments.append(DiscussionAttachment(attachment_type="issue", issue_slug="housing-rent"))
        post.video_link = DiscussionVideoLink(
            provider="facebook", provider_video_id="123456789", canonical_url="https://www.facebook.com/reel/123456789",
        )
        session.add(post)
        session.commit()
        path = f"/videos/community/{post.id}/share.jpg"

        def unavailable(*args):
            raise ValueError("Poster unavailable")

        monkeypatch.setattr("routers.videos._fetch_provider_poster", unavailable)
        response = client.get(path)
        assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
        card = Image.open(BytesIO(response.content))
        assert card.size == (1200, 630)
        assert card.crop((64, 150, 1136, 490)).getextrema()[0][1] > 220

        poster = BytesIO()
        Image.new("RGB", (640, 360), "red").save(poster, format="WEBP")
        monkeypatch.setattr("routers.videos._fetch_provider_poster", lambda link: (poster.getvalue(), "image/webp"))
        assert Image.open(BytesIO(client.get(path).content)).getpixel((600, 315))[0] > 240
        assert client.head(path).status_code == 200
        post.moderation_status = "pending"
        session.commit()
        assert client.get(path).status_code == 404


def test_image_post_is_sanitized_published_and_returned_in_the_feed():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    source = BytesIO()
    Image.new("RGB", (120, 80), color=(220, 169, 31)).save(source, format="PNG")
    payload = {
        "body": "A test image for the housing agenda.",
        "issue_slug": "housing-rent",
        "alt_text": "Gold test rectangle",
        "content_type": "image/png",
        "image_base64": base64.b64encode(source.getvalue()).decode(),
    }

    assert client.post("/discussions/images", json=payload).status_code == 401
    _as_user(app, Session, alice_id)
    created = client.post("/discussions/images", json=payload)

    assert created.status_code == 201
    post_id = created.json()["id"]
    detail = client.get(f"/discussions/{post_id}").json()
    assert detail["body"] == payload["body"]
    assert detail["image"]["alt_text"] == payload["alt_text"]
    preview = client.get(f"/videos/community/{post_id}/share.jpg")
    assert Image.open(BytesIO(preview.content)).getpixel((600, 315)) == pytest.approx((220, 169, 31), abs=5)
    assert detail["image"]["width"] == 120
    assert detail["image"]["height"] == 80
    assert detail["image"]["url"].startswith("/discussions/images/")
    feed = client.get("/discussions", params={"content": "discussions"}).json()
    assert any(item["id"] == post_id and item["image"] for item in feed["items"])
    served = client.get(detail["image"]["url"])
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/webp"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.content[:4] == b"RIFF"


def test_image_comment_is_published_and_served_without_waiting_for_review():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    post_id = client.get("/discussions").json()["items"][0]["id"]
    source = BytesIO()
    Image.new("RGB", (32, 24), color=(42, 110, 180)).save(source, format="PNG")
    _as_user(app, Session, alice_id)

    created = client.post(f"/discussions/{post_id}/replies", json={
        "body": "Here is the chart.",
        "image_content_type": "image/png",
        "image_base64": base64.b64encode(source.getvalue()).decode(),
        "image_alt_text": "Blue chart sample",
    })

    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"
    detail = client.get(f"/discussions/{post_id}").json()
    reply = next(item for item in detail["replies"] if item["id"] == created.json()["id"])
    assert reply["image"]["alt_text"] == "Blue chart sample"
    served = client.get(reply["image"]["url"])
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/webp"


def test_image_post_rejects_unreviewed_issue_and_non_image_bytes():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    bad_payload = {
        "content_type": "image/png",
        "image_base64": base64.b64encode(b"not-an-image").decode(),
    }
    assert client.post(
        "/discussions/images",
        json={**bad_payload, "issue_slug": "not-reviewed"},
    ).status_code == 422
    assert client.post(
        "/discussions/images",
        json={**bad_payload, "issue_slug": "housing-rent"},
    ).status_code == 422


def test_youtu_be_share_link_with_tracking_params_is_normalized():
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)

    created = client.post(
        "/discussions",
        json={
            "video_url": "https://youtu.be/Lrog_FWy-x4?si=iWk-oJ2fw8n30Nr5",
            "issue_slug": "housing-rent",
        },
    )

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "youtube",
        "provider_video_id": "Lrog_FWy-x4",
        "canonical_url": "https://www.youtube.com/watch?v=Lrog_FWy-x4",
        "frame_aspect": "landscape",
        "frame_ratio": None,
    }


def test_youtube_short_is_normalized_and_classified_without_user_help(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        session.add(Issue(slug="crime-violence", title="Crime & Violence"))
        session.commit()
    _as_user(app, Session, alice_id)
    monkeypatch.setattr(
        "routers.discussions.fetch_social_metadata",
        lambda provider, url: "Hemp growers and sellers take Texas to court over THC ban WFAA",
    )

    created = client.post(
        "/discussions",
        json={"video_url": "https://www.youtube.com/shorts/ssTeslcxXbY"},
    )

    assert created.status_code == 201
    assert created.json()["moderation_status"] == "published"
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"] == {
        "provider": "youtube",
        "provider_video_id": "ssTeslcxXbY",
        "canonical_url": "https://www.youtube.com/watch?v=ssTeslcxXbY",
        "frame_aspect": "landscape",
        "frame_ratio": None,
    }
    assert detail["attachments"][0]["reference_id"] == "crime-violence"
    assert detail["attachments"][0]["label"] == "Crime & Violence"


def test_youtube_homelessness_video_is_classified_without_user_help(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        session.add(Issue(slug="poverty-hunger-homelessness", title="Poverty, Hunger & Homelessness"))
        session.commit()
    _as_user(app, Session, alice_id)
    monkeypatch.setattr(
        "routers.discussions.fetch_social_metadata",
        lambda provider, url: "What's behind rising homelessness in America? YouTube",
    )

    created = client.post(
        "/discussions",
        json={"video_url": "https://www.youtube.com/watch?v=KUpIEDqbVyk"},
    )

    assert created.status_code == 201
    detail = client.get(f"/discussions/{created.json()['id']}").json()
    assert detail["video_link"]["provider_video_id"] == "KUpIEDqbVyk"
    assert detail["attachments"][0]["reference_id"] == "poverty-hunger-homelessness"
    assert detail["attachments"][0]["label"] == "Poverty, Hunger & Homelessness"


def test_classifier_matches_related_word_forms_across_the_reviewed_vocabulary():
    cases = (
        ("homelessness is rising", "poverty-hunger-homelessness"),
        ("immigrants at the border", "immigration"),
        ("grocery prices increased", "food-costs-security"),
        ("tariffs affect imports", "trade-tariffs"),
        ("medical bills and insurance premiums", "health-care-costs"),
        ("shootings threaten public safety", "crime-violence"),
    )
    slugs = (
        "poverty-hunger-homelessness",
        "immigration",
        "food-costs-security",
        "trade-tariffs",
        "health-care-costs",
        "crime-violence",
    )
    for text, expected in cases:
        assert rank_agenda_issues(text, slugs)[0].slug == expected


def test_classifier_selects_each_reviewed_agenda_issue_from_realistic_metadata():
    cases = {
        "immigration": "Immigrants face deportation at the border as asylum rules change",
        "economy": "Economic recession concerns weigh on consumer confidence and GDP",
        "health-care-reform": "Universal healthcare and health insurance coverage reform",
        "cost-of-living": "Household budgets squeezed by living expenses and affordability",
        "inflation": "Inflation erodes purchasing power as prices rise",
        "housing-rent": "Renters face evictions while mortgages and home prices increase",
        "education-student-debt": "Schools teachers tuition and student loans shape education policy",
        "jobs-unemployment": "Layoffs hiring and unemployment reshape the job market",
        "poverty-hunger-homelessness": "Homelessness hunger poverty and shelters strain communities",
        "taxes": "Income taxes corporate tax rates and tax reform",
        "climate-environment": "Climate pollution emissions and global warming threaten the environment",
        "crime-violence": "Shootings violence and hate crimes raise public safety concerns",
        "health-care-costs": "Medical bills insurance premiums prescription costs and deductibles",
        "food-costs-security": "Groceries and food prices drive food insecurity",
        "federal-budget-debt": "Federal deficits national debt government spending and the debt ceiling",
        "welfare-entitlements": "Welfare public benefits eligibility and entitlement reforms",
        "wages": "Minimum wages worker pay and wage growth",
        "government-corruption": "Government fraud bribery ethics violations and accountability",
        "social-security": "Social Security retirement benefits and program financing",
        "trade-tariffs": "Tariffs imports exports and trade agreements",
    }
    slugs = tuple(cases)

    for expected, text in cases.items():
        matches = rank_agenda_issues(text, slugs)
        assert matches, expected
        assert matches[0].slug == expected, (expected, matches)


def test_video_post_rejects_untrusted_or_malformed_links():
    for url in (
        "http://www.youtube.com/watch?v=maODCSHgPww",
        "https://evil.example/watch?v=maODCSHgPww",
        "https://www.youtube.com/watch?v=not-valid",
        "https://www.youtube.com.evil.example/watch?v=maODCSHgPww",
        "https://www.tiktok.com.evil.example/@person/video/7512345678901234567",
        "https://www.instagram.com/profile-name/",
        "https://fb.watch/unresolved-short-link/",
    ):
        app, client, Session = _environment()
        alice_id, _ = _seed(Session)
        _as_user(app, Session, alice_id)
        assert client.post("/discussions", json={"body": "Discuss", "video_url": url}).status_code == 422
        with Session() as session:
            assert session.query(DiscussionVideoLink).count() == 0


def test_social_link_asks_for_topic_only_when_automatic_matching_fails(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    monkeypatch.setattr("routers.discussions.fetch_social_metadata", lambda provider, url: "")
    missing = client.post("/discussions", json={
        "body": "Where does this belong?",
        "video_url": "https://www.instagram.com/reel/ABC_def-123/",
    })
    assert missing.status_code == 422
    assert missing.json()["detail"] == "We could not match this link yet. Add a few words about its topic and try again"
    unknown = client.post("/discussions", json={
        "body": "Unknown issue",
        "video_url": "https://www.instagram.com/reel/ABC_def-123/",
        "issue_slug": "not-reviewed",
    })
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == "Choose a reviewed WTP issue"


def test_link_suggestion_uses_provider_metadata_and_returns_ranked_reviewed_issue(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        session.add_all((
            Issue(slug="health-care-reform", title="Health Care Reform"),
            Issue(slug="health-care-costs", title="Health Care Costs"),
        ))
        session.commit()
    _as_user(app, Session, alice_id)
    monkeypatch.setattr(
        "routers.discussions.fetch_social_metadata",
        lambda provider, url: "Our system is so broken #healthinsurance #universalhealthcare #chronicillness",
    )
    response = client.post("/discussions/link-suggestion", json={
        "video_url": "https://www.tiktok.com/@lemonsnlyme/video/7679228789091519757?sender_device=pc",
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["canonical_url"] == "https://www.tiktok.com/@lemonsnlyme/video/7679228789091519757"
    assert payload["suggested_issue"]["slug"] == "health-care-reform"
    assert payload["confidence"] == "high"


def test_blank_link_uses_selected_topic_if_description_is_unavailable(monkeypatch):
    monkeypatch.setattr('routers.discussions.link_description', lambda *args: None)
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    response = client.post("/discussions", json={
        "body": "",
        "video_url": "https://www.tiktok.com/@lemonsnlyme/video/7679228789091519757",
        "issue_slug": "housing-rent",
    })
    assert response.status_code == 201
    with Session() as session:
        post = session.get(DiscussionPost, response.json()["id"])
        assert post.body == "Shared a Tiktok video."
        assert client.get(f"/discussions/{post.id}").json()["body"] == "TikTok post about Housing & Rent."
        assert post.moderation_status == "published"


def test_link_post_automatically_attaches_the_best_issue_without_user_selection(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    with Session() as session:
        session.add(Issue(slug="health-care-reform", title="Health Care Reform"))
        session.commit()
    _as_user(app, Session, alice_id)
    monkeypatch.setattr(
        "routers.discussions.fetch_social_metadata",
        lambda provider, url: "#healthinsurance #universalhealthcare",
    )
    response = client.post("/discussions", json={
        "video_url": "https://www.tiktok.com/@lemonsnlyme/video/7679228789091519757",
    })
    assert response.status_code == 201
    assert response.json()["moderation_status"] == "published"
    with Session() as session:
        post = session.get(DiscussionPost, response.json()["id"])
        assert [(item.attachment_type, item.issue_slug) for item in post.attachments] == [
            ("issue", "health-care-reform")
        ]
        assert post.attachments[0].label == "Health Care Reform"







@pytest.mark.parametrize("field,first,second", [
    ("video_url", "https://youtu.be/maODCSHgPww", "https://www.youtube.com/watch?v=maODCSHgPww&utm_source=feed"),
    ("video_url", "https://www.facebook.com/share/r/1JZJM1kpfQ/", "https://www.facebook.com/watch/?v=1381393410775584"),
    ("link_url", "https://old.reddit.com/r/news/comments/abc123/a_title/", "https://redd.it/abc123"),
    ("link_url", "https://twitter.com/author/status/123456789?s=20", "https://x.com/user/status/123456789"),
    ("body", "https://example.org/article?id=30&utm_campaign=x", "https://example.org/article?id=30&fbclid=test"),
])
def test_duplicate_link_across_users(field, first, second, monkeypatch):
    monkeypatch.setattr("routers.discussions.cache_community_video_poster", lambda *_: None)
    monkeypatch.setattr("routers.discussions.summarize_discussion_video", lambda *_: None)
    app, client, Session = _environment()
    alice, bob = _seed(Session)
    _as_user(app, Session, alice)
    created = client.post("/discussions", json={field: first, "issue_slug": "housing-rent"})
    assert created.status_code == 201
    post_id = created.json()["id"]
    _as_user(app, Session, bob)
    preview = client.post("/discussions/check-link", json={"video_url": second})
    assert preview.json() == {"duplicate": True, "post_id": post_id}
    rejected = client.post("/discussions", json={field: second})
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["post_id"] == post_id
    with Session() as db:
        db.get(DiscussionPost, post_id).moderation_status = "hidden"
        db.commit()
    assert client.post("/discussions/check-link", json={"video_url": second}).json() == {
        "duplicate": True, "post_id": None,
    }


def test_duplicate_after_two_clear_previews_is_caught_by_database(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from routers.discussions import _duplicate, _flush_discussion

    engine = create_engine(f"sqlite:///{tmp_path.as_posix()}/race.sqlite")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    ready = Barrier(2)
    key = "youtube:maODCSHgPww"

    def publish(name):
        with Session() as db:
            assert _duplicate(db, key) is None
            db.rollback()  # Preview and submission use separate transactions.
            ready.wait(timeout=10)
            post = DiscussionPost(author_label=name, body=name, link_key=key)
            try:
                _flush_discussion(db, post)
                db.commit()
                return 201, post.id
            except HTTPException as conflict:
                return conflict.status_code, conflict.detail["post_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(publish, ["One", "Two"]))
    with Session() as db:
        winner = db.query(DiscussionPost).one()
        assert outcomes == [(201, winner.id), (409, winner.id)]
    engine.dispose()


def test_duplicate_migration_preserves_history_and_catches_old_api_writes():
    from jobs.migrate_discussion_links import upgrade
    with create_engine("sqlite://").begin() as db:
        db.execute(text("CREATE TABLE discussion_posts (id INTEGER PRIMARY KEY, body TEXT, moderation_status TEXT)"))
        db.execute(text("CREATE TABLE discussion_video_links (post_id INTEGER, provider TEXT, provider_video_id TEXT)"))
        db.execute(text("""INSERT INTO discussion_posts VALUES
            (1, 'video', 'published'), (2, 'same video', 'published'),
            (3, 'https://x.com/author/status/123456', 'published'),
            (4, 'https://example.org/a', 'removed')"""))
        db.execute(text("INSERT INTO discussion_video_links VALUES (1, 'youtube', 'maODCSHgPww'), (2, 'youtube', 'maODCSHgPww')"))
        upgrade(db)
        db.execute(text("""INSERT INTO discussion_posts (id, body, moderation_status)
                           VALUES (5, 'https://youtu.be/ssTeslcxXbY', 'published')"""))
        upgrade(db)
        assert db.execute(text("SELECT link_key FROM discussion_posts ORDER BY id")).scalars().all() == [
            "youtube:maODCSHgPww", None, "x:123456", None, "youtube:ssTeslcxXbY",
        ]

def test_link_draft_and_immediate_publish_preserve_author_edits(monkeypatch):
    app, client, Session = _environment()
    alice_id, _ = _seed(Session)
    _as_user(app, Session, alice_id)
    calls = []
    def draft(link, metadata):
        calls.append(link)
        return "The post compares Disney ticket prices in 1971 and 2026."
    monkeypatch.setattr("routers.discussions.link_description", draft)
    monkeypatch.setattr("routers.discussions.fetch_social_metadata", lambda *_: "")
    monkeypatch.setattr("routers.discussions.moderate_discussion_record", lambda *_: None)
    url = "https://www.tiktok.com/@didyouuknowhub/photo/7725494023103810837"
    preview = client.post("/discussions/link-suggestion", json={"video_url": url, "describe": True})
    assert preview.json()["description"].startswith("The post compares")
    for link, text in [(url, ""), (url[:-1] + "8", "My own opinion.")]:
        result = client.post("/discussions", json={"video_url": link, "body": text, "issue_slug": "housing-rent"})
        assert result.status_code == 201
        assert client.get("/discussions/" + str(result.json()["id"])).json()["body"] == (text or preview.json()["description"])
    assert len(calls) == 2


def test_link_description_with_cover_and_missing_metadata(monkeypatch):
    from services import link_descriptions as service
    monkeypatch.setattr(service, "get_secret", lambda _: "mock")
    monkeypatch.setattr(service, "check_budget", lambda _: (True, 5))
    monkeypatch.setattr(service, "record_spend", lambda *args: None)
    evidence = "Disney World ticket prices"
    def generate(url, **kwargs):
        import json
        content = kwargs["json"]["messages"][1]["content"]
        assert content[1]["image_url"]["url"].startswith("data:image/webp;base64,")
        class Result:
            status_code = 200
            def raise_for_status(self):
                pass
            def json(self):
                return {"choices": [{"message": {"content": json.dumps({"description": "The post compares ticket prices.", "evidence": evidence})}}]}
        return Result()
    monkeypatch.setattr(service.requests, "post", generate)
    link = ("tiktok", "1234567", "https://www.tiktok.com/@person/photo/1234567")
    assert service.describe_link(link, "", lambda: (b"image", "image/webp")) == "The post compares ticket prices."
    evidence = ""
    assert service.describe_link(link, "", lambda: (b"image", "image/webp")) is None
    assert service.describe_link(link, "") is None


def test_source_caption_fallback_ignores_empty_or_unavailable_sources(monkeypatch):
    from services import link_descriptions as service
    monkeypatch.setattr(service, "get_secret", lambda _: "")
    link = ("tiktok", "1234567", "https://www.tiktok.com/@person/photo/1234567")
    assert service.describe_link(link, "Ticket prices over time #travel") == 'TikTok caption: "Ticket prices over time"'
    assert service.describe_link(link, "Log in to view this content") is None
    assert service.describe_link(link, "#fyp #viral") is None


def test_description_backfill_only_updates_exact_published_placeholders():
    from jobs.backfill_link_descriptions import apply
    app, client, Session = _environment()
    _seed(Session)
    with Session() as session:
        original = "Shared a Tiktok post."
        url = "https://www.tiktok.com/@person/photo/1234567"
        post = DiscussionPost(author_label="Alice", body=original, moderation_status="published")
        post.video_link = DiscussionVideoLink(provider="tiktok", provider_video_id="1234567", canonical_url=url)
        session.add(post)
        session.commit()
        row = dict(id=post.id, original=original, url=url, description="The post compares ticket prices.")
        assert not apply(session, dict(row, url="https://example.com"))
        post.body = "My own words"
        session.commit()
        assert not apply(session, row)
        post.body = original
        session.commit()
        assert apply(session, row)
        session.commit()
        assert post.body == row["description"]
        assert not apply(session, row)
