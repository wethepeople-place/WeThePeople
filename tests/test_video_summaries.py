from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.auth_models import User  # noqa: F401 - registers the users table
from models.database import Base
from models.social_models import DiscussionPost, DiscussionVideoLink, DiscussionVideoSummary
from services import video_summaries


def test_pending_youtube_video_is_summarized_without_storing_transcript(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'summaries.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        post = DiscussionPost(author_label="Community member", body="A debt explainer", moderation_status="published")
        post.video_link = DiscussionVideoLink(
            provider="youtube",
            provider_video_id="ssTeslcxXbY",
            canonical_url="https://www.youtube.com/watch?v=ssTeslcxXbY",
        )
        db.add(post)
        db.flush()
        db.add(DiscussionVideoSummary(post_id=post.id, points=[], status="pending"))
        db.commit()
        post_id = post.id

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(video_summaries, "SessionLocal", Session)
    monkeypatch.setattr(video_summaries, "_fetch_youtube_transcript", lambda _: "A sufficiently long transcript about debt and federal borrowing choices.")
    monkeypatch.setattr(video_summaries, "_summary_points", lambda _: [
        "Debt reflects accumulated federal borrowing.",
        "Annual deficits increase the total debt.",
        "Interest costs use part of the federal budget.",
    ])

    video_summaries.summarize_discussion_video(post_id)

    with Session() as db:
        summary = db.get(DiscussionVideoSummary, post_id)
        assert summary.status == "ready"
        assert summary.points == [
            "Debt reflects accumulated federal borrowing.",
            "Annual deficits increase the total debt.",
            "Interest costs use part of the federal budget.",
        ]
        assert not hasattr(summary, "transcript")


def test_youtube_api_uses_webshare_rotating_residential_proxy(monkeypatch):
    import youtube_transcript_api
    import youtube_transcript_api.proxies

    observed = {}

    class FakeProxyConfig:
        def __init__(self, proxy_username, proxy_password):
            observed["credentials"] = (proxy_username, proxy_password)

    class FakeApi:
        def __init__(self, proxy_config=None):
            observed["proxy_config"] = proxy_config

    secrets = {
        "WEBSHARE_PROXY_USERNAME": "proxy-user",
        "WEBSHARE_PROXY_PASSWORD": "proxy-pass",
    }
    monkeypatch.setattr(video_summaries, "get_secret", lambda name, **_: secrets.get(name))
    monkeypatch.setattr(youtube_transcript_api.proxies, "WebshareProxyConfig", FakeProxyConfig)
    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", FakeApi)

    api = video_summaries._youtube_api()

    assert isinstance(api, FakeApi)
    assert observed["credentials"] == ("proxy-user", "proxy-pass")
    assert isinstance(observed["proxy_config"], FakeProxyConfig)


def _tiktok_summary_fixture(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'tiktok-summaries.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        post = DiscussionPost(author_label="Community member", body="A TikTok explainer", moderation_status="published")
        post.video_link = DiscussionVideoLink(
            provider="tiktok",
            provider_video_id="7715266549581466910",
            canonical_url="https://www.tiktok.com/@example/video/7715266549581466910",
        )
        db.add(post)
        db.flush()
        db.add(DiscussionVideoSummary(post_id=post.id, points=[], status="pending"))
        db.commit()
        return Session, post.id


def test_pending_tiktok_video_uses_hybrid_transcript_pipeline(tmp_path, monkeypatch):
    Session, post_id = _tiktok_summary_fixture(tmp_path)
    transcript = "A sufficiently long TikTok transcript about an immigration policy proposal."
    points = [
        "The speaker describes an immigration policy proposal.",
        "The proposal would change the current process.",
        "The speaker identifies people affected by the change.",
    ]
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(video_summaries, "SessionLocal", Session)
    monkeypatch.setattr(video_summaries, "_fetch_tiktok_transcript", lambda _: transcript)
    monkeypatch.setattr(video_summaries, "_summary_points", lambda supplied: points if supplied == transcript else [])

    video_summaries.summarize_discussion_video(post_id)

    with Session() as db:
        summary = db.get(DiscussionVideoSummary, post_id)
        assert summary.status == "ready"
        assert summary.points == points
        assert summary.error is None


def test_uploaded_video_is_deleted_after_summary(tmp_path, monkeypatch):
    Session, post_id = _tiktok_summary_fixture(tmp_path)
    upload = tmp_path / "fallback.mp4"
    upload.write_bytes(b"temporary-media")
    points = ["First point.", "Second point.", "Third point."]
    monkeypatch.setattr(video_summaries, "SessionLocal", Session)
    monkeypatch.setattr(video_summaries, "_transcribe_media", lambda path: "A long enough uploaded video transcript for a summary.")
    monkeypatch.setattr(video_summaries, "_summary_points", lambda _: points)

    video_summaries.summarize_uploaded_video(post_id, str(upload))

    assert not upload.exists()
    with Session() as db:
        summary = db.get(DiscussionVideoSummary, post_id)
        assert summary.status == "ready"
        assert summary.points == points


def test_caption_parser_removes_timestamps_and_duplicate_lines():
    caption = """WEBVTT

00:00:00.000 --> 00:00:02.000
First point

00:00:02.000 --> 00:00:04.000
First point

00:00:04.000 --> 00:00:06.000
Second &amp; final point
"""
    assert video_summaries._caption_text(caption) == "First point Second & final point"


def test_safe_error_redacts_webshare_credentials(monkeypatch):
    secrets = {
        "WEBSHARE_PROXY_USERNAME": "secret-user",
        "WEBSHARE_PROXY_PASSWORD": "secret-pass",
    }
    monkeypatch.setattr(video_summaries, "get_secret", lambda name, **_: secrets.get(name))
    error = RuntimeError("proxy http://secret-user:secret-pass@p.webshare.io:80 failed")

    safe = video_summaries._safe_error(error)

    assert "secret-user" not in safe
    assert "secret-pass" not in safe
    assert "[redacted" in safe
