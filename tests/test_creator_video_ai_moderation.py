from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import services.creator_video_ai_moderation as moderation
from models.auth_models import User
from models.creator_video_models import CreatorVideoUpload
from models.database import Base
from models.issue_models import Issue
from models.social_models import DiscussionPost  # noqa: F401 - registers publication targets


NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)


def setup_video(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(moderation, "SessionLocal", Session)
    monkeypatch.setattr(
        moderation,
        "_collect_review_transcript",
        lambda provider_uid: ("Ordinary spoken commentary.", "en"),
    )
    with Session() as db:
        user = User(
            email=f"creator-{uuid4().hex}@example.test",
            hashed_password="unused",
            display_name="Creator",
            email_verified_at=NOW,
        )
        issue = Issue(slug="immigration", title="Immigration")
        db.add_all((user, issue))
        db.flush()
        row = CreatorVideoUpload(
            id=str(uuid4()),
            user_id=user.id,
            client_upload_id=f"upload-{uuid4().hex}",
            provider_uid="cf-video-1",
            upload_status="ready",
            publication_status="pending_review",
            moderation_status="pending",
            processing_progress=100,
            caption="A short creator video.",
            issue_slug=issue.slug,
            mime_type="video/mp4",
            size_bytes=1_000_000,
            max_duration_seconds=180,
            duration_seconds=39,
            rights_confirmed_at=NOW,
            ready_at=NOW,
        )
        db.add(row)
        db.commit()
        return Session, row.id, user.id


def test_private_thumbnail_samples_use_supported_cloudflare_parameters(monkeypatch):
    class FakeProvider:
        def create_playback_token(self, provider_uid, *, expires_in_seconds):
            assert provider_uid == "cf-video-1"
            assert expires_in_seconds == 300
            return SimpleNamespace(token="signed-token")

    class FakeResponse:
        headers = {"Content-Type": "image/jpeg"}
        content = b"x" * 200

        def raise_for_status(self):
            return None

    calls = []

    def fake_get(url, *, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse()

    monkeypatch.setattr(
        moderation.CloudflareStreamClient,
        "from_environment",
        classmethod(lambda cls: FakeProvider()),
    )
    monkeypatch.setattr(moderation, "_playback_host", lambda: "customer-example.cloudflarestream.com")
    monkeypatch.setattr(moderation.requests, "get", fake_get)

    frames = moderation._collect_review_frames("cf-video-1", 39)

    assert len(frames) == 5
    assert all(call[1]["fit"] == "clip" for call in calls)
    assert all(call[1]["height"] == "360" for call in calls)
    assert all(call[0].endswith("/signed-token/thumbnails/thumbnail.jpg") for call in calls)


def test_vtt_transcript_removes_timing_markup_and_handles_silence():
    value = """WEBVTT

1
00:00.000 --> 00:01.000
<v Speaker>First line</v>

2
00:01.000 --> 00:02.000
First line

3
00:02.000 --> 00:03.000
Second line
"""
    assert moderation._vtt_to_text(value) == "First line Second line"
    assert moderation._vtt_to_text("WEBVTT\n\n") == "[No speech detected]"


def test_failed_generated_caption_is_retried_and_remains_private_while_processing(monkeypatch):
    calls = []

    class FakeProvider:
        def list_captions(self, provider_uid):
            assert provider_uid == "cf-video-1"
            return [SimpleNamespace(language="en", status="error", generated=True)]

        def generate_caption(self, provider_uid, language):
            calls.append((provider_uid, language))
            return SimpleNamespace(language=language, status="inprogress", generated=True)

    monkeypatch.setattr(
        moderation.CloudflareStreamClient,
        "from_environment",
        classmethod(lambda cls: FakeProvider()),
    )

    with pytest.raises(moderation._TranscriptPending):
        moderation._collect_review_transcript("cf-video-1")

    assert calls == [("cf-video-1", "en")]


def test_failed_generated_caption_retry_can_reach_ready(monkeypatch):
    class FakeProvider:
        def list_captions(self, provider_uid):
            return [SimpleNamespace(language="en", status="error", generated=True)]

        def generate_caption(self, provider_uid, language):
            return SimpleNamespace(language=language, status="ready", generated=True)

        def get_caption_vtt(self, provider_uid, language):
            return "WEBVTT\n\n00:00.000 --> 00:01.000\nOrdinary speech.\n"

    monkeypatch.setattr(
        moderation.CloudflareStreamClient,
        "from_environment",
        classmethod(lambda cls: FakeProvider()),
    )

    assert moderation._collect_review_transcript("cf-video-1") == ("Ordinary speech.", "en")


def test_speech_only_threat_stays_private(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    monkeypatch.setattr(
        moderation,
        "_collect_review_transcript",
        lambda provider_uid: ("I will hurt the named official tomorrow.", "en"),
    )
    monkeypatch.setattr(
        moderation, "_collect_review_frames", lambda provider_uid, duration: [b"benign-frame"]
    )

    observed = {}

    def decide(**kwargs):
        observed["transcript"] = kwargs["transcript"]
        observed["frames"] = kwargs["frames"]
        return "review", "The spoken transcript contains a threat."

    monkeypatch.setattr(moderation, "_ai_decision", decide)
    moderation.moderate_creator_video(upload_id)

    assert "hurt" in observed["transcript"]
    assert observed["frames"] == [b"benign-frame"]
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert row.discussion_post_id is None


def test_transcript_processing_stays_private_and_is_retryable(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)

    def pending(provider_uid):
        raise moderation._TranscriptPending("processing")

    monkeypatch.setattr(moderation, "_collect_review_transcript", pending)
    moderation.moderate_creator_video(upload_id)

    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert row.moderation_reason == (
            "Audio transcript is still processing; automated safety review will retry."
        )

    calls = []
    monkeypatch.setattr(moderation, "moderate_creator_video", calls.append)
    assert moderation.process_pending_creator_video_reviews(limit=10) == 1
    assert calls == [upload_id]


def test_human_review_decision_is_not_automatically_retried(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        row.moderation_reason = (
            "Automated safety review needs human review: transcript and frames disagree."
        )
        db.commit()

    calls = []
    monkeypatch.setattr(moderation, "moderate_creator_video", calls.append)
    assert moderation.process_pending_creator_video_reviews(limit=10) == 0
    assert calls == []


def test_explicit_safe_ai_decision_publishes_video(monkeypatch):
    Session, upload_id, user_id = setup_video(monkeypatch)
    monkeypatch.setattr(
        moderation, "_collect_review_frames", lambda provider_uid, duration: [b"frame-data"]
    )
    monkeypatch.setattr(
        moderation,
        "_ai_decision",
        lambda **kwargs: ("allow", "No safety concerns in the sampled frames."),
    )

    moderation.moderate_creator_video(upload_id)

    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "approved"
        assert row.publication_status == "published"
        assert row.reviewed_by_user_id is None
        assert row.reviewed_at is not None
        assert row.moderation_reason.startswith("Automated safety review approved:")
        post = db.get(DiscussionPost, row.discussion_post_id)
        assert post is not None
        assert post.author_id == user_id
        assert post.moderation_status == "published"


def test_uncertain_ai_decision_stays_private_for_human_review(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    monkeypatch.setattr(
        moderation, "_collect_review_frames", lambda provider_uid, duration: [b"frame-data"]
    )
    monkeypatch.setattr(
        moderation,
        "_ai_decision",
        lambda **kwargs: ("review", "The sampled evidence is ambiguous."),
    )

    moderation.moderate_creator_video(upload_id)

    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert row.discussion_post_id is None
        assert "needs human review" in row.moderation_reason


def test_ai_or_provider_outage_fails_closed(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)

    def unavailable(provider_uid, duration):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(moderation, "_collect_review_frames", unavailable)
    moderation.moderate_creator_video(upload_id)

    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert row.discussion_post_id is None
        assert row.moderation_reason == (
            "Automated safety review unavailable; waiting for human review or retry."
        )


def test_network_review_inputs_are_detached_from_database_session(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    observed = {}

    def collect(provider_uid, duration_seconds):
        observed["provider_uid"] = provider_uid
        observed["duration_seconds"] = duration_seconds
        with Session() as db:
            row = db.get(CreatorVideoUpload, upload_id)
            assert row.moderation_status == "reviewing"
            row.moderation_reason = "Network work can proceed without the claim session."
            db.commit()
        return [b"frame-data"]

    monkeypatch.setattr(moderation, "_collect_review_frames", collect)
    monkeypatch.setattr(
        moderation,
        "_ai_decision",
        lambda **kwargs: ("review", "Keep private for human review."),
    )

    moderation.moderate_creator_video(upload_id)

    assert observed == {"provider_uid": "cf-video-1", "duration_seconds": 39}
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"


def test_pending_review_can_only_be_claimed_once(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)

    first = moderation._claim_review(upload_id)
    second = moderation._claim_review(upload_id)

    assert first is not None
    assert first.provider_uid == "cf-video-1"
    assert second is None
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "reviewing"
        assert row.moderation_reason == "Automated safety review in progress."


def test_stale_review_claim_is_returned_to_private_queue(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        row.moderation_status = "reviewing"
        row.updated_at = NOW - timedelta(minutes=20)
        db.commit()

    recovered = moderation.recover_stale_creator_video_reviews(
        observed_at=NOW,
        stale_after_minutes=10,
    )

    assert recovered == 1
    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert "did not finish" in row.moderation_reason

def test_hard_timeout_returns_claim_to_retryable_private_queue(monkeypatch):
    Session, upload_id, _ = setup_video(monkeypatch)
    assert moderation._claim_review(upload_id) is not None

    moderation.restore_creator_video_review(
        upload_id,
        "Automated safety review timed out; waiting for human review or retry.",
    )

    with Session() as db:
        row = db.get(CreatorVideoUpload, upload_id)
        assert row.moderation_status == "pending"
        assert row.publication_status == "pending_review"
        assert row.moderation_reason in moderation.RETRYABLE_REASONS

    calls = []
    monkeypatch.setattr(moderation, "moderate_creator_video", calls.append)
    assert moderation.process_pending_creator_video_reviews(limit=1) == 1
    assert calls == [upload_id]

