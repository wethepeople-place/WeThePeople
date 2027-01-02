import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

os.environ.setdefault("WTP_JWT_SECRET", "creator-video-test-secret-that-is-long-enough")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.auth_models import APIKeyRecord, User
from models.civic_models import AgendaProposal, AgendaProposalSupport
from models.creator_video_models import CreatorVideoUpload
from models.database import Base, get_db
from models.issue_models import Issue
from models.social_models import DiscussionAttachment, DiscussionPost
from routers.creator_videos import get_stream_client, router
from services.cloudflare_stream import DirectUploadAuthorization, StreamPlaybackToken, StreamVideoSnapshot
from services.creator_video_publication import publish_creator_video, publish_due_creator_videos
from services.jwt_auth import get_current_user, get_optional_user


NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)


class FakeStream:
    def __init__(self):
        self.authorizations = 0
        self.imports = []
        self.deleted = []
        self.snapshot = StreamVideoSnapshot(
            provider_uid="cf-video-1",
            state="ready",
            ready_to_stream=True,
            progress=100,
            failure_code=None,
            duration_seconds=22.5,
            width=1080,
            height=1920,
        )

    def create_resumable_upload(self, **kwargs):
        self.authorizations += 1
        return DirectUploadAuthorization(
            provider_uid="cf-video-1",
            upload_url="https://upload.videodelivery.net/tus/cf-video-1",
            expires_at=NOW + timedelta(minutes=15),
        )

    def get_video(self, provider_uid):
        assert provider_uid == "cf-video-1"
        return self.snapshot

    def import_video_from_url(self, **kwargs):
        self.imports.append(kwargs)
        return StreamVideoSnapshot(
            provider_uid="cf-import-1",
            state="downloading",
            ready_to_stream=False,
            progress=0,
            failure_code=None,
            duration_seconds=None,
            width=None,
            height=None,
        )

    def delete_video(self, provider_uid):
        self.deleted.append(provider_uid)

    def create_playback_token(self, provider_uid, *, expires_in_seconds):
        assert provider_uid == "cf-video-1"
        assert expires_in_seconds == 900
        return StreamPlaybackToken("signed-playback-token", NOW + timedelta(minutes=15))


def environment(monkeypatch):
    monkeypatch.setenv("WTP_CREATOR_VIDEO_UPLOADS_ENABLED", "1")
    monkeypatch.setattr("routers.creator_videos.UPLOADS_PER_MINUTE", 20)
    monkeypatch.setenv(
        "WTP_CREATOR_VIDEO_PLAYBACK_ORIGINS",
        "https://politicsgram.com,https://www.politicsgram.com",
    )
    monkeypatch.setenv("CLOUDFLARE_STREAM_CUSTOMER_HOST", "customer-example.cloudflarestream.com")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)
    fake = FakeStream()

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_stream_client] = lambda: fake
    with Session() as session:
        issue = Issue(slug="immigration", title="Immigration")
        uncategorized = Issue(slug="uncategorized", title="New / Uncategorized")
        alice = User(
            email=f"creator-{uuid4().hex}@example.test",
            hashed_password="unused",
            display_name="Creator Alice",
            email_verified_at=NOW,
        )
        bob = User(
            email=f"creator-{uuid4().hex}@example.test",
            hashed_password="unused",
            display_name="Creator Bob",
            email_verified_at=NOW,
        )
        session.add_all((issue, uncategorized, alice, bob))
        session.commit()
        alice_id, bob_id = alice.id, bob.id

    def as_user(user_id):
        def current_user():
            with Session() as session:
                return session.get(User, user_id)

        app.dependency_overrides[get_current_user] = current_user
        app.dependency_overrides[get_optional_user] = current_user

    return app, TestClient(app), Session, fake, alice_id, bob_id, as_user


def request_body(**overrides):
    values = {
        "client_upload_id": "device-upload-0001",
        "size_bytes": 8_000_000,
        "mime_type": "video/mp4",
        "caption": "A creator explains the issue.",
        "issue_slug": "immigration",
        "rights_confirmed": True,
    }
    values.update(overrides)
    return values


def test_authorization_is_owned_idempotent_and_capability_url_is_not_persisted(monkeypatch):
    app, client, Session, fake, alice_id, bob_id, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post("/creator/videos/uploads", json=request_body())
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["upload_protocol"] == "tus"
    assert payload["upload_url"].startswith("https://upload.videodelivery.net/")
    assert payload["upload_status"] == "authorized"
    assert fake.authorizations == 1

    replay = client.post("/creator/videos/uploads", json=request_body())
    assert replay.status_code == 201
    assert replay.json()["id"] == payload["id"]
    assert replay.json()["upload_url"] is None
    assert replay.json()["resume_required"] is True
    assert fake.authorizations == 1

    with Session() as session:
        stored = session.get(CreatorVideoUpload, payload["id"])
        assert stored.provider_uid == "cf-video-1"
        assert not hasattr(stored, "upload_url")

    as_user(bob_id)
    assert client.get(f"/creator/videos/uploads/{payload['id']}").status_code == 404


def test_processing_submission_and_cancellation_are_separate_gates(monkeypatch):
    app, client, Session, fake, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post("/creator/videos/uploads", json=request_body()).json()

    too_early = client.post(f"/creator/videos/uploads/{created['id']}/submit")
    assert too_early.status_code == 409
    refreshed = client.post(f"/creator/videos/uploads/{created['id']}/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["upload_status"] == "ready"
    assert refreshed.json()["duration_seconds"] == 22.5

    submitted = client.post(f"/creator/videos/uploads/{created['id']}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["publication_status"] == "pending_review"
    with Session() as session:
        stored = session.get(CreatorVideoUpload, created["id"])
        assert stored.moderation_status == "pending"
        assert stored.publication_status == "pending_review"
        assert stored.discussion_post_id is None

    cancelled = client.delete(f"/creator/videos/uploads/{created['id']}")
    assert cancelled.status_code == 204
    assert fake.deleted == ["cf-video-1"]


def test_submission_and_admin_retry_leave_review_for_isolated_worker(monkeypatch):
    app, client, Session, _, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post(
        "/creator/videos/uploads",
        json=request_body(client_upload_id="ai-review-upload-0001"),
    ).json()
    client.post(f"/creator/videos/uploads/{created['id']}/refresh")
    submitted = client.post(f"/creator/videos/uploads/{created['id']}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["message"] == "Video is pending automated safety review"
    with Session() as session:
        row = session.get(CreatorVideoUpload, created["id"])
        assert row.moderation_status == "pending"
        assert row.moderation_reason == "Waiting for automated safety review."

    with Session() as session:
        session.get(User, alice_id).role = "admin"
        session.commit()
    as_user(alice_id)
    retried = client.post(f"/creator/videos/admin/uploads/{created['id']}/auto-review")
    assert retried.status_code == 202
    assert retried.json()["message"] == "Automated safety review started"
    with Session() as session:
        row = session.get(CreatorVideoUpload, created["id"])
        assert row.moderation_status == "pending"
        assert row.moderation_reason == "Waiting for automated safety review."


def test_ready_creator_draft_can_edit_and_clear_metadata_before_review(monkeypatch):
    app, client, Session, fake, alice_id, bob_id, as_user = environment(monkeypatch)
    app.include_router(router, prefix="/v1")
    as_user(alice_id)
    created = client.post("/v1/creator/videos/uploads", json=request_body()).json()
    path = f"/v1/creator/videos/uploads/{created['id']}"
    assert client.patch(path, json={"caption": "New caption"}).status_code == 409
    assert client.post(f"{path}/refresh").status_code == 200

    upload_key, publish_key = uuid4().hex, uuid4().hex
    with Session() as session:
        for key, scope in ((upload_key, "creator:upload"), (publish_key, "creator:publish")):
            session.add(APIKeyRecord(
                user_id=alice_id,
                key_hash=hashlib.sha256(key.encode()).hexdigest(),
                name=scope,
                scopes=json.dumps([scope]),
            ))
        session.commit()
    assert client.patch(path, json={"caption": "Wrong scope"}, headers={"X-WTP-API-KEY": upload_key}).status_code == 403
    scheduled = datetime.now(timezone.utc) + timedelta(days=1)
    edited = client.patch(
        path, json={"caption": "  New caption  ", "scheduled_for": scheduled.isoformat()},
        headers={"X-WTP-API-KEY": publish_key},
    )
    assert edited.status_code == 200, edited.text
    draft = edited.json()
    assert draft["caption"] == "New caption"
    assert datetime.fromisoformat(draft["scheduled_for"]) == scheduled
    assert draft["upload_url"] is None
    assert draft["publication_status"] == "draft"
    assert draft["moderation_status"] == "pending"
    assert fake.authorizations == 1

    replay = client.patch(path, json={"caption": "New caption", "scheduled_for": scheduled.isoformat()})
    assert replay.status_code == 200
    assert replay.json()["updated_at"] == draft["updated_at"]
    cleared = client.patch(path, json={"scheduled_for": None})
    assert cleared.status_code == 200
    assert cleared.json()["scheduled_for"] is None
    assert cleared.json()["caption"] == "New caption"

    as_user(bob_id)
    assert client.patch(path, json={"caption": "Other owner"}).status_code == 404
    as_user(alice_id)
    assert client.post(f"{path}/submit").status_code == 200
    assert client.patch(path, json={"caption": "After submit"}).status_code == 409
    with Session() as session:
        assert session.get(CreatorVideoUpload, created["id"]).caption == "New caption"


def test_creator_draft_edit_validates_fields_and_has_its_own_rate_limit(monkeypatch):
    _, client, _, _, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post("/creator/videos/uploads", json=request_body()).json()
    path = f"/creator/videos/uploads/{created['id']}"
    assert client.post(f"{path}/refresh").status_code == 200

    for body in ({}, {"caption": None}, {"rights_confirmed": False},
                 {"scheduled_for": "2027-01-01T13:00:00"},
                 {"scheduled_for": "2020-01-01T13:00:00Z"}):
        assert client.patch(path, json=body).status_code == 422
    assert client.get(path).json()["caption"] == request_body()["caption"]

    monkeypatch.setattr("routers.creator_videos.DRAFT_EDITS_PER_MINUTE", 1)
    limited = client.patch(path, json={"caption": "Change"})
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0
    authorization_replay = client.post("/creator/videos/uploads", json=request_body())
    assert authorization_replay.status_code == 201
    assert authorization_replay.json()["id"] == created["id"]


def test_provider_duration_limit_is_enforced_and_asset_is_deleted(monkeypatch):
    app, client, _, fake, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post(
        "/creator/videos/uploads",
        json=request_body(client_upload_id="duration-limit-0001"),
    ).json()
    fake.snapshot = StreamVideoSnapshot(
        provider_uid="cf-video-1",
        state="ready",
        ready_to_stream=True,
        progress=100,
        failure_code=None,
        duration_seconds=181,
        width=1920,
        height=1080,
        size_bytes=10_000_000,
    )
    refreshed = client.post(f"/creator/videos/uploads/{created['id']}/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["upload_status"] == "failed"
    assert refreshed.json()["failure_code"] == "creator_video_limit_exceeded"
    assert fake.deleted == ["cf-video-1"]


def test_rights_issue_size_and_idempotency_conflict_fail_closed(monkeypatch):
    app, client, _, _, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    assert client.post(
        "/creator/videos/uploads", json=request_body(rights_confirmed=False)
    ).status_code == 422
    assert client.post(
        "/creator/videos/uploads", json=request_body(issue_slug="not-reviewed")
    ).status_code == 422
    assert client.post(
        "/creator/videos/uploads", json=request_body(size_bytes=2_147_483_649)
    ).status_code == 422

    assert client.post("/creator/videos/uploads", json=request_body()).status_code == 201
    conflict = client.post(
        "/creator/videos/uploads", json=request_body(size_bytes=9_000_000)
    )
    assert conflict.status_code == 409
    assert client.post(
        "/creator/videos/uploads", json=request_body(caption="Changed caption")
    ).status_code == 409
    assert client.post(
        "/creator/videos/uploads",
        json=request_body(
            scheduled_for=(datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        ),
    ).status_code == 409


def test_proposed_agenda_requires_complete_uncategorized_metadata(monkeypatch):
    _, client, _, _, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)

    missing_summary = client.post(
        "/creator/videos/uploads",
        json=request_body(
            client_upload_id="agenda-validation-0001",
            issue_slug="uncategorized",
            proposed_agenda_title="Quality of Life",
        ),
    )
    assert missing_summary.status_code == 422

    reviewed_issue = client.post(
        "/creator/videos/uploads",
        json=request_body(
            client_upload_id="agenda-validation-0002",
            proposed_agenda_title="Quality of Life",
            proposed_agenda_summary="Improve everyday living and community wellbeing.",
        ),
    )
    assert reviewed_issue.status_code == 422


def test_approved_video_creates_and_links_proposed_agenda_once(monkeypatch):
    _, client, Session, _, alice_id, bob_id, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post(
        "/creator/videos/uploads",
        json=request_body(
            client_upload_id="quality-of-life-agenda-0001",
            issue_slug="uncategorized",
            proposed_agenda_title="  Quality of Life  ",
            proposed_agenda_summary=(
                "  Improve everyday living, public spaces, affordability, and community wellbeing.  "
            ),
        ),
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["proposed_agenda_title"] == "Quality of Life"
    assert payload["proposed_agenda_summary"].startswith("Improve everyday living")
    client.post(f"/creator/videos/uploads/{payload['id']}/refresh")
    client.post(f"/creator/videos/uploads/{payload['id']}/submit")

    with Session() as session:
        session.get(User, bob_id).role = "admin"
        session.commit()
    as_user(bob_id)
    approved = client.post(
        f"/creator/videos/admin/uploads/{payload['id']}/moderate",
        json={"decision": "approved", "reason": "Safe civic video."},
    )
    assert approved.status_code == 200, approved.text

    with Session() as session:
        upload = session.get(CreatorVideoUpload, payload["id"])
        proposal = session.query(AgendaProposal).one()
        assert proposal.slug == "quality-of-life"
        assert proposal.author_id == alice_id
        assert proposal.source_post_id == upload.discussion_post_id
        assert proposal.support_count == 1
        assert session.query(AgendaProposalSupport).filter_by(
            proposal_id=proposal.id, user_id=alice_id
        ).count() == 1
        assert session.query(DiscussionAttachment).filter_by(
            post_id=upload.discussion_post_id, issue_slug="uncategorized"
        ).count() == 1

        publish_creator_video(upload, session)
        session.commit()
        assert session.query(AgendaProposal).count() == 1


def test_remote_import_for_postiz_is_private_idempotent_and_ssrf_bounded(monkeypatch):
    app, client, Session, fake, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    body = {
        "client_upload_id": "postiz-job-0001",
        "media_url": "https://media.example.test/video.mp4?signature=secret-value",
        "caption": "Scheduled by a creator tool.",
        "issue_slug": "immigration",
        "rights_confirmed": True,
    }
    imported = client.post("/creator/videos/imports", json=body)
    assert imported.status_code == 202, imported.text
    payload = imported.json()
    assert payload["ingest_method"] == "remote_import"
    assert payload["source_host"] == "media.example.test"
    assert payload["upload_status"] == "processing"
    assert fake.imports[0]["media_url"] == body["media_url"]

    replay = client.post("/creator/videos/imports", json=body)
    assert replay.status_code == 202
    assert replay.json()["id"] == payload["id"]
    assert len(fake.imports) == 1

    caption_conflict = client.post(
        "/creator/videos/imports", json=dict(body, caption="Changed caption")
    )
    assert caption_conflict.status_code == 409
    schedule_conflict = client.post(
        "/creator/videos/imports",
        json=dict(
            body,
            scheduled_for=(datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        ),
    )
    assert schedule_conflict.status_code == 409
    assert len(fake.imports) == 1

    with Session() as session:
        stored = session.get(CreatorVideoUpload, payload["id"])
        assert stored.source_url_hash
        assert "secret-value" not in repr(stored.__dict__)

    rejected = dict(body, client_upload_id="postiz-job-0002", media_url="https://127.0.0.1/video.mp4")
    assert client.post("/creator/videos/imports", json=rejected).status_code == 422


def test_external_creator_key_requires_least_privilege_scope(monkeypatch):
    app, client, Session, _, alice_id, _, _ = environment(monkeypatch)
    wrong_key = "wtp_read_only_test_key"
    creator_key = "wtp_creator_upload_test_key"
    expired_key = "wtp_expired_creator_upload_test_key"
    with Session() as session:
        session.add_all((
            APIKeyRecord(
                user_id=alice_id,
                key_hash=hashlib.sha256(wrong_key.encode()).hexdigest(),
                name="Wrong scope",
                scopes=json.dumps(["read"]),
            ),
            APIKeyRecord(
                user_id=alice_id,
                key_hash=hashlib.sha256(creator_key.encode()).hexdigest(),
                name="Postiz",
                scopes=json.dumps(["creator:upload", "creator:publish"]),
                # Reproduce production DB drivers that deserialize a UTC
                # timestamp without tzinfo.
                expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).replace(tzinfo=None),
            ),
            APIKeyRecord(
                user_id=alice_id,
                key_hash=hashlib.sha256(expired_key.encode()).hexdigest(),
                name="Expired Postiz",
                scopes=json.dumps(["creator:upload", "creator:publish"]),
                expires_at=(datetime.now(timezone.utc) - timedelta(days=1)).replace(tzinfo=None),
            ),
        ))
        session.commit()
    body = {
        "client_upload_id": "postiz-scope-0001",
        "media_url": "https://media.example.test/video.mp4",
        "caption": "Creator API scope test.",
        "issue_slug": "immigration",
        "rights_confirmed": True,
    }
    denied = client.post(
        "/creator/videos/imports", json=body, headers={"X-WTP-API-KEY": wrong_key}
    )
    assert denied.status_code == 403
    accepted = client.post(
        "/creator/videos/imports", json=body, headers={"X-WTP-API-KEY": creator_key}
    )
    assert accepted.status_code == 202, accepted.text
    expired = client.post(
        "/creator/videos/imports",
        json=dict(body, client_upload_id="postiz-scope-expired-0001"),
        headers={"X-WTP-API-KEY": expired_key},
    )
    assert expired.status_code == 401
    assert expired.json()["detail"] == "API key expired"


def test_unverified_creator_and_global_capacity_fail_closed(monkeypatch):
    app, client, Session, _, alice_id, _, as_user = environment(monkeypatch)
    as_user(alice_id)
    with Session() as session:
        session.get(User, alice_id).email_verified_at = None
        session.commit()
    assert client.post("/creator/videos/uploads", json=request_body()).status_code == 403

    with Session() as session:
        session.get(User, alice_id).email_verified_at = NOW
        session.commit()
    monkeypatch.setenv("WTP_CREATOR_VIDEO_MAX_RESERVED_MINUTES", "1")
    full = client.post("/creator/videos/uploads", json=request_body())
    assert full.status_code == 503
    assert "capacity" in full.json()["detail"].lower()


def test_admin_moderation_is_the_only_publish_and_playback_gate(monkeypatch):
    app, client, Session, _, alice_id, bob_id, as_user = environment(monkeypatch)
    as_user(alice_id)
    created = client.post("/creator/videos/uploads", json=request_body()).json()
    client.post(f"/creator/videos/uploads/{created['id']}/refresh")
    client.post(f"/creator/videos/uploads/{created['id']}/submit")

    assert client.get(f"/creator/videos/published/{created['id']}/playback").status_code == 404
    assert client.get("/creator/videos/admin/review-queue").status_code == 403

    with Session() as session:
        admin = session.get(User, bob_id)
        admin.role = "admin"
        session.commit()
    as_user(bob_id)
    queue = client.get("/creator/videos/admin/review-queue")
    assert queue.status_code == 200
    assert [item["id"] for item in queue.json()["items"]] == [created["id"]]
    preview = client.get(f"/creator/videos/admin/uploads/{created['id']}/playback")
    assert preview.status_code == 200
    assert preview.json()["iframe_url"].endswith("signed-playback-token/iframe")
    approved = client.post(
        f"/creator/videos/admin/uploads/{created['id']}/moderate",
        json={"decision": "approved", "reason": "Rights and civic relevance reviewed."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["publication_status"] == "published"
    assert approved.json()["discussion_post_id"]

    playback = client.get(f"/creator/videos/published/{created['id']}/playback")
    assert playback.status_code == 200, playback.text
    assert playback.json()["hls_url"] == (
        "https://customer-example.cloudflarestream.com/"
        "signed-playback-token/manifest/video.m3u8"
    )
    with Session() as session:
        stored = session.get(CreatorVideoUpload, created["id"])
        post = session.get(DiscussionPost, stored.discussion_post_id)
        assert stored.reviewed_by_user_id == bob_id
        assert post.author_id == alice_id
        assert post.moderation_status == "published"


def test_approved_future_video_waits_for_scheduler(monkeypatch):
    app, client, Session, _, alice_id, bob_id, as_user = environment(monkeypatch)
    scheduled_for = datetime.now(timezone.utc) + timedelta(hours=1)
    as_user(alice_id)
    created = client.post(
        "/creator/videos/uploads",
        json=request_body(
            client_upload_id="scheduled-upload-0001",
            scheduled_for=scheduled_for.isoformat(),
        ),
    ).json()
    client.post(f"/creator/videos/uploads/{created['id']}/refresh")
    client.post(f"/creator/videos/uploads/{created['id']}/submit")

    with Session() as session:
        session.get(User, bob_id).role = "admin"
        session.commit()
    as_user(bob_id)
    approved = client.post(
        f"/creator/videos/admin/uploads/{created['id']}/moderate",
        json={"decision": "approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["publication_status"] == "scheduled"
    assert approved.json()["discussion_post_id"] is None

    with Session() as session:
        assert publish_due_creator_videos(
            session, observed_at=scheduled_for + timedelta(seconds=1)
        ) == 1
        stored = session.get(CreatorVideoUpload, created["id"])
        assert stored.publication_status == "published"
        assert stored.discussion_post_id is not None


def test_standalone_discussion_migration_registers_creator_video_mapper():
    script = """
import models.auth_models  # noqa: F401
import models.issue_models  # noqa: F401
from models.database import Base, SessionLocal, engine
from models.social_models import DiscussionVideoLink  # noqa: F401
from jobs.migrate_facebook_share_video_links import upgrade

Base.metadata.create_all(bind=engine)
with SessionLocal() as session:
    assert upgrade(session) == (0, [])
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "WTP_DB_URL": "sqlite://", "DISABLE_STARTUP_FETCH": "1"},
    )
    assert result.returncode == 0, result.stdout + result.stderr


