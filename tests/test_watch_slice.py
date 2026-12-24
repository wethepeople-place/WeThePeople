from copy import deepcopy
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobs.load_housing_rent_slice import load_fixture as load_housing
from jobs.load_watch_fixture import WatchFixtureValidationError, load_fixture, validate_fixture
from models.database import Base, get_db
from models.auth_models import User
from models.issue_models import Issue, Video, VideoBill, VideoDislike, VideoIssue, VideoLike, VideoSave
from models.social_models import DiscussionAttachment, DiscussionBookmark, DiscussionPost, DiscussionReaction, DiscussionReply, DiscussionVideoLink
from middleware.security import SecurityHeadersMiddleware
from routers.videos import _facebook_thumbnail_url, _mix_issue_categories, router
from services.jwt_auth import get_current_user, get_optional_user
from tests.test_housing_rent_loader import _fixture as housing_fixture


def _jpeg_bytes(size=(960, 1280)):
    output = BytesIO()
    Image.new("RGB", size, (38, 92, 135)).save(output, format="JPEG")
    return output.getvalue()


def _watch_fixture():
    return {
        "videos": [{
            "video_id": "housing-rent-why-rents-move",
            "creator_label": "WeThePeople.place",
            "caption": "Start with official housing evidence.",
            "transcript": "Inspect the evidence and related bill.",
            "captions_url": None,
            "media_url": "https://example.gov/video.mp4",
            "published_at": "2026-07-31T00:00:00Z",
            "issue_slug": "housing-rent",
            "bill_ids": ["hr1-119"],
            "source": {
                "url": "https://www.congress.gov/bill/119th-congress/house-bill/1",
                "publisher": "Congress.gov",
                "retrieved_at": "2026-07-31T00:00:00Z",
            },
        }]
    }


def _client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'watch.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), Session


def test_watch_feed_randomizes_and_round_robins_issue_categories():
    def community(marker: str, issue_slug: str):
        return ("community", (SimpleNamespace(marker=marker), None, None, SimpleNamespace(slug=issue_slug)))

    batched = [
        community("health-1", "health-care-costs"),
        community("health-2", "health-care-costs"),
        community("health-3", "health-care-costs"),
        community("housing-1", "housing-rent"),
        community("housing-2", "housing-rent"),
        community("immigration-1", "immigration"),
    ]
    first = _mix_issue_categories(batched, "0123456789abcdef")
    repeated = _mix_issue_categories(batched, "0123456789abcdef")
    slugs = [value[3].slug for _, value in first]

    assert first == repeated
    assert first[0][1][0].marker == "health-1"
    assert set(slugs[1:4]) == {"health-care-costs", "housing-rent", "immigration"}
    assert [value[0].marker for _, value in first if value[3].slug == "health-care-costs"] == [
        "health-1", "health-2", "health-3",
    ]
    assert sorted(value[0].marker for _, value in first) == sorted(value[0].marker for _, value in batched)


def test_watch_empty_missing_and_openapi(tmp_path):
    client, _ = _client(tmp_path)
    assert client.get("/videos").json() == {"total": 0, "videos": [], "next_cursor": None, "has_more": False}
    assert client.get("/videos/missing").status_code == 404
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"VideoItem", "VideosResponse"} <= set(schemas)


def test_watch_reads_are_never_publicly_cached(tmp_path):
    client, _ = _client(tmp_path)
    client.app.add_middleware(SecurityHeadersMiddleware)
    client.app.include_router(router, prefix="/v1")

    paths = (
        "/videos", "/videos/saved", "/videos/missing",
        "/v1/videos", "/v1/videos/saved", "/v1/videos/missing",
    )
    for path in paths:
        response = client.get(path)
        assert response.headers["cache-control"] == "no-store, no-cache, must-revalidate, max-age=0"
        assert response.headers["pragma"] == "no-cache"


def test_watch_loader_and_api_are_bounded_idempotent_and_source_backed(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        assert load_fixture(_watch_fixture(), session) == {
            "videos": 1, "video_issues": 1, "video_bills": 1,
        }
        assert load_fixture(_watch_fixture(), session) == {
            "videos": 1, "video_issues": 1, "video_bills": 1,
        }
        assert session.query(Video).count() == 1
        assert session.query(VideoIssue).count() == 1
        assert session.query(VideoBill).count() == 1

    response = client.get("/videos").json()
    assert response["total"] == 1
    item = response["videos"][0]
    assert item["video_id"] == "housing-rent-why-rents-move"
    assert item["issue"] == {"slug": "housing-rent", "title": "Housing & Rent"}
    assert [bill["bill_id"] for bill in item["bills"]] == ["hr1-119"]
    assert item["source"]["url"].startswith("https://")
    assert datetime.fromisoformat(item["published_at"])
    assert client.get(f"/videos/{item['video_id']}").json() == item


def test_watch_exposes_only_published_exact_or_issue_discussion(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)
        published = DiscussionPost(author_label="Editor", body="Published discussion", moderation_status="published")
        hidden = DiscussionPost(author_label="Editor", body="Hidden discussion", moderation_status="hidden")
        session.add_all((published, hidden)); session.flush()
        session.add(DiscussionAttachment(post_id=published.id, attachment_type="video", video_id="housing-rent-why-rents-move", label="Watch discussion"))
        session.add(DiscussionAttachment(post_id=hidden.id, attachment_type="issue", issue_slug="housing-rent", label="Hidden"))
        session.commit()
        published_id = published.id
    assert client.get("/videos/housing-rent-why-rents-move").json()["discussion_post_id"] == published_id


def test_watch_automatically_includes_published_community_provider_videos(tmp_path, monkeypatch):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)
        author = User(email="video-author@example.test", hashed_password="unused", username="video_author")
        session.add(author); session.flush()
        published = DiscussionPost(author_id=author.id, author_label="Community member", body="Shared a YouTube video.", moderation_status="published")
        hidden = DiscussionPost(author_id=author.id, author_label="Community member", body="Hidden provider video", moderation_status="hidden")
        session.add_all((published, hidden)); session.flush()
        session.add_all((
            DiscussionAttachment(post_id=published.id, attachment_type="issue", issue_slug="housing-rent", label="Housing & Rent"),
            DiscussionAttachment(post_id=hidden.id, attachment_type="issue", issue_slug="housing-rent", label="Housing & Rent"),
            DiscussionVideoLink(post_id=published.id, provider="youtube", provider_video_id="ssTeslcxXbY", canonical_url="https://www.youtube.com/shorts/ssTeslcxXbY"),
            DiscussionVideoLink(post_id=hidden.id, provider="youtube", provider_video_id="KUpIEDqbVyk", canonical_url="https://www.youtube.com/watch?v=KUpIEDqbVyk"),
        ))
        session.commit()
        post_id = published.id
        author_id = author.id

    feed = client.get("/videos").json()
    assert feed["total"] == 2
    item = feed["videos"][0]
    assert item["video_id"] == f"community-{post_id}"
    assert item["content_origin"] == "community"
    assert item["creator_label"] == "Community member"
    assert item["creator_user_id"] == author_id
    assert item["caption"] == "YouTube video about Housing & Rent"
    assert item["issue"] == {"slug": "housing-rent", "title": "Housing & Rent"}
    assert item["delivery"]["poster_url"] == f"/videos/community/{post_id}/poster"
    assert item["delivery"]["provider_video_id"] == "ssTeslcxXbY"
    assert item["discussion_post_id"] == post_id
    assert item["discussion_count"] == 0
    assert client.get(f"/videos/community-{post_id}").json() == item
    assert all(not video["delivery"] or video["delivery"].get("provider_video_id") != "KUpIEDqbVyk" for video in feed["videos"])

    filtered = client.get("/videos", params={"issue_slug": "housing-rent"}).json()
    assert filtered["total"] == 2
    assert {video["video_id"] for video in filtered["videos"]} == {
        "housing-rent-why-rents-move", f"community-{post_id}",
    }
    assert client.get("/videos", params={"issue_slug": "immigration"}).json() == {
        "total": 0, "videos": [], "next_cursor": None, "has_more": False,
    }

    author_feed = client.get("/videos", params={"author_id": author_id}).json()
    assert author_feed["total"] == 1
    assert [video["video_id"] for video in author_feed["videos"]] == [f"community-{post_id}"]
    assert client.get("/videos", params={"author_id": author_id + 1000}).json() == {
        "total": 0, "videos": [], "next_cursor": None, "has_more": False,
    }

    thumbnail = _jpeg_bytes()

    class ThumbnailResponse:
        content = thumbnail
        headers = {"Content-Type": "image/jpeg"}
        def raise_for_status(self):
            return None

    monkeypatch.setattr("routers.videos.requests.get", lambda *args, **kwargs: ThumbnailResponse())
    poster = client.get(f"/videos/community/{post_id}/poster")
    assert poster.status_code == 200
    assert poster.headers["content-type"] == "image/webp"
    assert len(poster.content) < len(thumbnail)
    assert Image.open(BytesIO(poster.content)).size == (640, 360)

    monkeypatch.setattr("routers.videos.requests.get", lambda *args, **kwargs: pytest.fail("cached poster fetched upstream"))
    cached = client.get(f"/videos/community/{post_id}/poster")
    assert cached.content == poster.content
    assert cached.headers["cache-control"] == "public, max-age=2592000, immutable"
    assert client.get(
        f"/videos/community/{post_id}/poster",
        headers={"If-None-Match": cached.headers["etag"]},
    ).status_code == 304



def test_tiktok_community_video_and_plain_link_get_proxied_posters(tmp_path, monkeypatch):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        post = DiscussionPost(author_label="Community member", body="Shared a Tiktok video.", moderation_status="published")
        session.add(post)
        session.flush()
        session.add_all((
            DiscussionAttachment(post_id=post.id, attachment_type="issue", issue_slug="housing-rent", label="Housing & Rent"),
            DiscussionVideoLink(
                post_id=post.id,
                provider="tiktok",
                provider_video_id="7512345678901234567",
                canonical_url="https://www.tiktok.com/@civic.creator/video/7512345678901234567",
            ),
        ))
        session.commit()
        post_id = post.id

    class OEmbedResponse:
        url = "https://www.tiktok.com/oembed"
        content = b""
        text = ""
        headers = {"Content-Type": "application/json"}

        def raise_for_status(self):
            return None

        def json(self):
            return {}

    class PageResponse:
        url = "https://www.tiktok.com/@civic.creator/video/7512345678901234567"
        text = '{"video":{"cover":"https:\\u002F\\u002Fp16-sign.tiktokcdn.com\\u002Ftiktok-cover.jpeg"}}'
        content = text.encode()
        headers = {"Content-Type": "text/html"}

        def raise_for_status(self):
            return None

    thumbnail = _jpeg_bytes()

    class ImageResponse:
        url = "https://p16-sign.tiktokcdn.com/tiktok-cover.jpeg"
        content = thumbnail
        text = ""
        headers = {"Content-Type": "image/jpeg"}

        def raise_for_status(self):
            return None

    def fake_get(url, *args, **kwargs):
        if url == "https://www.tiktok.com/oembed":
            return OEmbedResponse()
        if url.startswith("https://www.tiktok.com/"):
            return PageResponse()
        return ImageResponse()

    monkeypatch.setattr("routers.videos.requests.get", fake_get)

    item = next(video for video in client.get("/videos").json()["videos"] if video["video_id"] == f"community-{post_id}")
    assert item["delivery"]["poster_url"] == f"/videos/community/{post_id}/poster"

    community_poster = client.get(f"/videos/community/{post_id}/poster")
    assert community_poster.status_code == 200
    assert community_poster.headers["content-type"] == "image/webp"
    assert Image.open(BytesIO(community_poster.content)).size == (640, 360)

    plain_link_poster = client.get("/videos/tiktok/poster", params={"url": "https://www.tiktok.com/t/ZPNCsyELV/"})
    assert plain_link_poster.status_code == 200
    assert plain_link_poster.content == thumbnail




def test_facebook_reel_poster_extracts_validated_fbcdn_image(monkeypatch):
    class PageResponse:
        url = "https://www.facebook.com/reel/1381393410775584"
        text = (
            '<img src="https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&amp;y=2">'
            '<img src="https://scontent-bkk1-1.xx.fbcdn.net/v/t39.30808-1/avatar.jpg">'
        )
        content = text.encode()

        def raise_for_status(self):
            return None

    calls = []

    def fake_get(url, *args, **kwargs):
        calls.append((url, kwargs))
        return PageResponse()

    monkeypatch.setattr("routers.videos._webshare_proxy_url", lambda: "http://proxy.example:9000")
    monkeypatch.setattr("routers.videos.requests.get", fake_get)

    poster = _facebook_thumbnail_url("https://www.facebook.com/reel/1381393410775584")

    assert poster == "https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&y=2"
    assert calls[0][0] == "https://www.facebook.com/plugins/video.php"
    assert calls[0][1]["params"]["href"] == "https://www.facebook.com/reel/1381393410775584"
    assert calls[0][1]["proxies"] == {
        "http": "http://proxy.example:9000",
        "https": "http://proxy.example:9000",
    }


def test_facebook_reel_poster_retries_directly_when_proxy_has_no_preview(monkeypatch):
    class PageResponse:
        url = "https://www.facebook.com/reel/1381393410775584"

        def __init__(self, text):
            self.text = text
            self.content = text.encode()

        def raise_for_status(self):
            return None

    calls = []

    def fake_get(url, *args, **kwargs):
        calls.append(kwargs.get("proxies"))
        if kwargs.get("proxies"):
            return PageResponse("<html><body>Facebook login</body></html>")
        return PageResponse(
            '<img src="https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&amp;y=2">'
        )

    monkeypatch.setattr("routers.videos._webshare_proxy_url", lambda: "http://proxy.example:9000")
    monkeypatch.setattr("routers.videos.requests.get", fake_get)

    poster = _facebook_thumbnail_url("https://www.facebook.com/reel/1381393410775584")

    assert poster == "https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&y=2"
    assert calls == [
        {"http": "http://proxy.example:9000", "https": "http://proxy.example:9000"},
        None,
    ]


def test_plain_youtube_links_get_proxied_posters(tmp_path, monkeypatch):
    client, _ = _client(tmp_path)
    requested_urls = []

    class ThumbnailResponse:
        content = b"youtube-thumbnail"
        headers = {"Content-Type": "image/jpeg; charset=binary"}

        def raise_for_status(self):
            return None

    def fake_get(url, *args, **kwargs):
        requested_urls.append(url)
        return ThumbnailResponse()

    monkeypatch.setattr("routers.videos.requests.get", fake_get)

    for shared_url in (
        "https://youtu.be/maODCSHgPww",
        "https://www.youtube.com/watch?v=maODCSHgPww",
        "https://www.youtube.com/shorts/maODCSHgPww",
    ):
        poster = client.get("/videos/youtube/poster", params={"url": shared_url})
        assert poster.status_code == 200
        assert poster.headers["content-type"] == "image/jpeg"
        assert poster.content == b"youtube-thumbnail"

    assert requested_urls == ["https://i.ytimg.com/vi/maODCSHgPww/hqdefault.jpg"] * 3
    assert client.get(
        "/videos/youtube/poster",
        params={"url": "https://youtube.com.evil.test/watch?v=maODCSHgPww"},
    ).status_code == 404
    assert len(requested_urls) == 3


def test_community_watch_like_and_save_use_canonical_discussion_state(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        user = User(email="community@example.test", hashed_password="unused")
        post = DiscussionPost(author_label="Community member", body="Shared a YouTube video.", moderation_status="published")
        post.video_link = DiscussionVideoLink(provider="youtube", provider_video_id="ssTeslcxXbY", canonical_url="https://www.youtube.com/watch?v=ssTeslcxXbY")
        post.attachments.append(DiscussionAttachment(attachment_type="issue", issue_slug="housing-rent", label="Housing & Rent"))
        session.add_all((user, post)); session.commit()
        user_id, post_id = user.id, post.id

    def current_user():
        with Session() as session:
            return session.get(User, user_id)

    client.app.dependency_overrides[get_current_user] = current_user
    client.app.dependency_overrides[get_optional_user] = current_user
    video_id = f"community-{post_id}"
    liked = client.put(f"/videos/{video_id}/like", json={"active": True})
    disliked = client.put(f"/videos/{video_id}/dislike", json={"active": True})
    reliked = client.put(f"/videos/{video_id}/like", json={"active": True})
    saved = client.put(f"/videos/{video_id}/save", json={"active": True})
    assert liked.status_code == disliked.status_code == reliked.status_code == saved.status_code == 200
    assert liked.json()["liked"] is True and liked.json()["like_count"] == 1
    assert disliked.json()["disliked"] is True and disliked.json()["dislike_count"] == 1
    assert disliked.json()["liked"] is False and disliked.json()["like_count"] == 0
    assert reliked.json()["liked"] is True and reliked.json()["disliked"] is False
    assert saved.json()["saved"] is True
    item = client.get(f"/videos/{video_id}").json()
    assert item["liked"] is True and item["saved"] is True and item["like_count"] == 1
    feed_item = next(
        video for video in client.get("/videos").json()["videos"]
        if video["video_id"] == video_id
    )
    assert feed_item["liked"] is True and feed_item["saved"] is True and feed_item["like_count"] == 1
    private_collection = client.get("/videos/saved").json()
    assert private_collection["total"] == 1
    assert private_collection["videos"][0]["video_id"] == video_id
    with Session() as session:
        assert session.query(DiscussionReaction).filter_by(target_type="post", target_id=post_id, reaction="like").count() == 1
        assert session.query(DiscussionReaction).filter_by(target_type="post", target_id=post_id, reaction="disagree").count() == 0
        assert session.query(DiscussionBookmark).filter_by(post_id=post_id).count() == 1


def test_watch_interactions_are_authenticated_idempotent_private_and_video_scoped(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)
        original = session.get(Video, "housing-rent-why-rents-move")
        other = Video(video_id="other-video", creator_label="Editor", caption="Other", media_url=original.media_url, source=original.source, published_at=original.published_at, sort_order=2)
        alice = User(email="alice@example.test", hashed_password="unused")
        bob = User(email="bob@example.test", hashed_password="unused")
        session.add_all((other, alice, bob)); session.flush()
        session.add(VideoIssue(video=other, issue=original.issue_links[0].issue))
        post = DiscussionPost(author_id=alice.id, author_label="Alice", body="Published", moderation_status="published")
        hidden = DiscussionPost(author_id=alice.id, author_label="Alice", body="Hidden", moderation_status="hidden")
        session.add_all((post, hidden)); session.flush()
        session.add_all((
            DiscussionAttachment(post_id=post.id, attachment_type="video", video_id=original.video_id, label="Watch"),
            DiscussionAttachment(post_id=hidden.id, attachment_type="video", video_id=original.video_id, label="Hidden"),
            DiscussionReply(post_id=post.id, author_id=bob.id, body="Published reply", moderation_status="published"),
            VideoSave(user_id=bob.id, video_id=original.video_id),
        ))
        session.commit()
        alice_id = alice.id

    assert client.put("/videos/housing-rent-why-rents-move/like", json={"active": True}).status_code == 401
    assert client.put("/videos/housing-rent-why-rents-move/dislike", json={"active": True}).status_code == 401
    assert client.get("/videos/saved").status_code == 401

    def current_user():
        with Session() as session:
            return session.get(User, alice_id)

    client.app.dependency_overrides[get_current_user] = current_user
    client.app.dependency_overrides[get_optional_user] = current_user
    first = client.put("/videos/housing-rent-why-rents-move/like", json={"active": True})
    second = client.put("/videos/housing-rent-why-rents-move/like", json={"active": True})
    disliked_other = client.put("/videos/other-video/dislike", json={"active": True})
    saved = client.put("/videos/housing-rent-why-rents-move/save", json={"active": True})
    assert first.status_code == second.status_code == disliked_other.status_code == saved.status_code == 200
    assert first.json()["like_count"] == second.json()["like_count"] == 1
    assert disliked_other.json()["disliked"] is True and disliked_other.json()["dislike_count"] == 1
    assert saved.json()["saved"] is True

    item = client.get("/videos/housing-rent-why-rents-move").json()
    assert item["liked"] is True and item["saved"] is True
    assert item["discussion_count"] == 2
    feed_items = {video["video_id"]: video for video in client.get("/videos").json()["videos"]}
    assert feed_items["housing-rent-why-rents-move"]["liked"] is True
    assert feed_items["housing-rent-why-rents-move"]["saved"] is True
    assert feed_items["housing-rent-why-rents-move"]["discussion_count"] == 2
    assert feed_items["other-video"]["disliked"] is True
    assert "save_count" not in item and "savers" not in item
    private_collection = client.get("/videos/saved").json()
    assert private_collection["total"] == 1
    assert [video["video_id"] for video in private_collection["videos"]] == ["housing-rent-why-rents-move"]
    assert private_collection["videos"][0]["saved"] is True
    assert "save_count" not in private_collection["videos"][0]
    assert "savers" not in private_collection["videos"][0]
    other_item = client.get("/videos/other-video").json()
    assert other_item["like_count"] == 0 and other_item["dislike_count"] == 1 and other_item["disliked"] is True
    with Session() as session:
        assert session.query(VideoLike).count() == 1
        assert session.query(VideoDislike).count() == 1
        assert session.query(VideoSave).count() == 2


def test_watch_cursor_is_deterministic_and_rejects_tampering(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)
        original = session.get(Video, "housing-rent-why-rents-move")
        for index in range(1, 4):
            copy = Video(video_id=f"development-video-{index}", creator_label="Development fixture", caption=f"Fixture {index}", transcript="Development-only transcript", media_url=original.media_url, source=original.source, published_at=original.published_at, sort_order=index)
            session.add(copy)
            session.flush()
            session.add(VideoIssue(video=copy, issue=original.issue_links[0].issue))
        session.commit()
    first = client.get("/videos?limit=2").json()
    assert [item["video_id"] for item in first["videos"]] == ["housing-rent-why-rents-move", "development-video-1"]
    assert first["has_more"] is True and first["next_cursor"]
    second = client.get("/videos", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert [item["video_id"] for item in second["videos"]] == ["development-video-2", "development-video-3"]
    assert second["has_more"] is False and second["next_cursor"] is None
    assert client.get("/videos", params={"cursor": first["next_cursor"] + "x"}).status_code == 400


def test_watch_list_query_count_is_bounded_after_category_mixing(tmp_path, monkeypatch):
    client, Session = _client(tmp_path)
    monkeypatch.setattr("routers.videos.secrets.token_hex", lambda _length: "0123456789abcdef")
    with Session() as session:
        issues = [
            Issue(slug="housing-rent", title="Housing & Rent"),
            Issue(slug="education", title="Education"),
            Issue(slug="health-care", title="Health Care"),
        ]
        author = User(email="feed-query-count@example.test", hashed_password="unused")
        session.add_all([*issues, author])
        session.flush()
        newest_post_id = None
        for index in range(45):
            post = DiscussionPost(
                author_id=author.id,
                author_label="Feed performance fixture",
                body=f"Community video {index}",
                moderation_status="published",
            )
            post.video_link = DiscussionVideoLink(
                provider="youtube",
                provider_video_id=f"video{index:06d}",
                canonical_url=f"https://www.youtube.com/watch?v=video{index:06d}",
            )
            post.attachments.append(DiscussionAttachment(
                attachment_type="issue",
                issue_slug=issues[index % len(issues)].slug,
                label=issues[index % len(issues)].title,
            ))
            session.add(post)
            session.flush()
            newest_post_id = post.id
            session.add_all((
                DiscussionReply(
                    post_id=post.id,
                    author_id=author.id,
                    body=f"Reply {index}",
                    moderation_status="published",
                ),
                DiscussionReaction(
                    user_id=author.id,
                    target_type="post",
                    target_id=post.id,
                    reaction="like",
                ),
            ))
        session.commit()

    selects = []
    engine = Session.kw["bind"]

    def count_selects(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        response = client.get("/videos", params={"limit": 10})
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 45
    assert len(payload["videos"]) == 10
    assert payload["videos"][0]["video_id"] == f"community-{newest_post_id}"
    assert all(item["discussion_count"] == 1 and item["like_count"] == 1 for item in payload["videos"])
    assert len(selects) <= 7


def test_watch_loader_rejects_scope_before_writing(tmp_path):
    _, Session = _client(tmp_path)
    payload = deepcopy(_watch_fixture())
    payload["videos"][0]["bill_ids"].append("s968-119")
    with Session() as session:
        with pytest.raises(WatchFixtureValidationError, match="exactly the reviewed"):
            load_fixture(payload, session)
        assert session.query(Video).count() == 0


def test_reviewed_catalog_replacement_is_exact_and_idempotent(tmp_path):
    _, Session = _client(tmp_path)
    reviewed = json.loads((Path(__file__).resolve().parents[1] / "runtime_data" / "watch_census_production_pilot.json").read_text(encoding="utf-8"))
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)
        first = load_fixture(reviewed, session, replace_reviewed_catalog=True)
        second = load_fixture(reviewed, session, replace_reviewed_catalog=True)
        assert first == second == {"videos": 3, "video_issues": 3, "video_bills": 3}
        assert {value for value, in session.query(Video.video_id).all()} == {item["video_id"] for item in reviewed["videos"]}
        assert {value for value, in session.query(VideoBill.bill_id).all()} == {"hr6644-119"}


def test_checked_in_watch_fixture_is_three_item_development_catalog(tmp_path, monkeypatch):
    client, Session = _client(tmp_path)
    payload = json.loads((Path(__file__).resolve().parents[1] / "data" / "watch_housing_rent.json").read_text(encoding="utf-8"))
    assert len(payload["videos"]) == 3
    assert [item["creator_label"] for item in payload["videos"]] == ["Money Instructor", "CNBC", "C-SPAN"]
    assert payload["videos"][0]["delivery"] == {
        "mode": "official_embed",
        "provider": "youtube",
        "provider_video_id": "maODCSHgPww",
        "canonical_url": "https://www.youtube.com/watch?v=maODCSHgPww",
        "poster_url": "/watch-thumbnails/housing-rent-road-act-explained.jpg",
        "source_label": "Money Instructor",
        "development_only": True,
    }
    assert payload["videos"][0]["accessibility"] == {
        "text_kind": "overview",
        "overview_points": [
            "Aims to increase the supply of available housing.",
            "Includes provisions intended to improve housing affordability.",
            "Effects on rents and home prices may take time.",
        ],
        "official_transcript_url": "https://www.govinfo.gov/app/details/BILLS-119hr6644enr",
        "official_transcript_label": "Official enrolled H.R. 6644",
        "development_only": True,
    }
    with Session() as session:
        load_housing(housing_fixture(), session)
        assert load_fixture(payload, session) == {"videos": 3, "video_issues": 3, "video_bills": 3}

    disabled = client.get("/videos/housing-rent-road-act-explained").json()
    assert disabled["delivery"] is None and disabled["accessibility"] is None
    monkeypatch.setenv("WTP_ENV", "development")
    monkeypatch.setenv("WTP_ENABLE_DEVELOPMENT_WATCH_EMBED", "true")
    enabled = client.get("/videos/housing-rent-road-act-explained").json()
    assert enabled["delivery"] == payload["videos"][0]["delivery"] | {"frame_aspect": "landscape", "frame_ratio": None}
    assert enabled["accessibility"] == payload["videos"][0]["accessibility"]
    assert client.get("/videos/housing-rent-road-act-becomes-law").json()["delivery"]["provider"] == "tiktok"
    assert client.get("/videos/housing-rent-road-act-speaker").json()["delivery"]["provider"] == "facebook"

    monkeypatch.setenv("WTP_ENV", "production")
    monkeypatch.delenv("WTP_ENABLE_DEVELOPMENT_WATCH_EMBED")
    production_disabled = client.get("/videos/housing-rent-road-act-explained").json()
    assert production_disabled["delivery"]["mode"] == "link_out"
    assert production_disabled["accessibility"]["official_transcript_label"] == "Official enrolled H.R. 6644"
    monkeypatch.setenv("WTP_ENABLE_PRODUCTION_WATCH_EMBED", "true")
    production_enabled = client.get("/videos/housing-rent-road-act-explained").json()
    # The production evidence expired on 2026-11-11. Enabling the runtime flag
    # must not bypass validation; expired items remain safe link-outs.
    assert production_enabled["delivery"] == {
        "mode": "link_out",
        "provider": None,
        "provider_video_id": None,
        "canonical_url": payload["videos"][0]["delivery"]["canonical_url"],
        "frame_aspect": "landscape",
        "frame_ratio": None,
        "poster_url": None,
        "source_label": None,
        "development_only": False,
    }
    assert production_enabled["accessibility"] == payload["videos"][0]["accessibility"] | {"development_only": False}
    for video_id in ("housing-rent-road-act-becomes-law", "housing-rent-road-act-speaker"):
        assert client.get(f"/videos/{video_id}").json()["delivery"]["mode"] == "link_out"


def test_watch_loader_rejects_unsafe_official_embed_metadata():
    payload = _watch_fixture()
    payload["videos"][0]["delivery"] = {
        "mode": "official_embed",
        "provider": "youtube",
        "provider_video_id": "example",
        "canonical_url": "https://www.youtube.com/watch?v=example",
        "source_label": "Official source",
        "development_only": False,
    }
    with pytest.raises(WatchFixtureValidationError, match="must remain development_only"):
        validate_fixture(payload)


def test_watch_loader_rejects_unsafe_accessibility_metadata():
    payload = _watch_fixture()
    payload["videos"][0]["accessibility"] = {
        "text_kind": "overview",
        "official_transcript_url": "http://example.test/transcript.pdf",
        "official_transcript_label": "Official transcript",
        "development_only": True,
    }
    with pytest.raises(WatchFixtureValidationError, match="must use HTTPS"):
        validate_fixture(payload)


def test_watch_share_preview_is_canonical_source_backed_and_missing_safe(tmp_path):
    client, Session = _client(tmp_path)
    with Session() as session:
        load_housing(housing_fixture(), session)
        load_fixture(_watch_fixture(), session)

    preview = client.get("/videos/housing-rent-why-rents-move/share")
    assert preview.status_code == 200
    assert preview.json() == {
        "video_id": "housing-rent-why-rents-move",
        "canonical_url": "https://wethepeople.place/watch/housing-rent-why-rents-move",
        "title": "Start with official housing evidence. | WeThePeople.place",
        "description": "WeThePeople.place · Housing & Rent · Source: Congress.gov",
        "image_url": "https://wethepeople.place/og-image.png",
        "source": {
            "url": "https://www.congress.gov/bill/119th-congress/house-bill/1",
            "publisher": "Congress.gov",
            "retrieved_at": "2026-07-31T00:00:00",
        },
    }
    assert client.get("/videos/missing/share").status_code == 404
    html = client.get("/videos/housing-rent-why-rents-move/preview")
    assert html.status_code == 200
    assert '<link rel="canonical" href="https://wethepeople.place/watch/housing-rent-why-rents-move">' in html.text
    assert '<meta property="og:title" content="Start with official housing evidence. | WeThePeople.place">' in html.text
    assert "Congress.gov" in html.text
    assert client.get("/videos/missing/preview").status_code == 404
