from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from middleware.security import SecurityHeadersMiddleware
from models.auth_models import User
from models.civic_models import Milestone, Promise
from models.database import Base, Person, get_db
from models.social_models import DiscussionPost
from routers.civic import MilestoneCreate, PromiseCreate, router as civic_router
from services.jwt_auth import get_current_user


def _civic_environment():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(civic_router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    with Session() as session:
        admin = User(
            email="security-admin@example.test",
            hashed_password="test",
            display_name="Security Admin",
            role="admin",
        )
        member = User(
            email="security-member@example.test",
            hashed_password="test",
            display_name="Community Member",
            role="free",
        )
        session.add_all((
            admin,
            member,
            Person(id="security-person", name="Security Test Person"),
        ))
        session.commit()
        return app, TestClient(app), Session, admin.id, member.id


def _as_user(app, Session, user_id):
    def current_user():
        with Session() as session:
            return session.get(User, user_id)

    app.dependency_overrides[get_current_user] = current_user


def _promise_payload(**updates):
    payload = {
        "person_id": "security-person",
        "title": "A sourced public commitment",
        "description": "Security regression fixture",
        "source_url": "https://example.gov/commitment",
    }
    payload.update(updates)
    return payload


def test_promise_and_milestone_links_require_https():
    assert PromiseCreate(**_promise_payload()).source_url.startswith("https://")
    assert MilestoneCreate(title="Checkpoint", evidence_url="").evidence_url == ""

    for unsafe in (
        "http://example.gov/commitment",
        "javascript:alert(1)",
        "https://user:password@example.gov/commitment",
        "//example.gov/commitment",
    ):
        with pytest.raises(ValidationError):
            PromiseCreate(**_promise_payload(source_url=unsafe))
        with pytest.raises(ValidationError):
            MilestoneCreate(title="Checkpoint", evidence_url=unsafe)


def test_only_admins_can_mutate_promises_and_milestones():
    app, client, Session, admin_id, member_id = _civic_environment()

    _as_user(app, Session, member_id)
    denied = client.post("/civic/promises", json=_promise_payload())
    assert denied.status_code == 403

    _as_user(app, Session, admin_id)
    created = client.post("/civic/promises", json=_promise_payload())
    assert created.status_code == 201, created.text
    promise_id = created.json()["id"]

    _as_user(app, Session, member_id)
    assert client.patch(f"/civic/promises/{promise_id}?new_status=fulfilled").status_code == 403
    assert client.post(
        f"/civic/promises/{promise_id}/milestones",
        json={"title": "Checkpoint", "evidence_url": "https://example.gov/evidence"},
    ).status_code == 403

    _as_user(app, Session, admin_id)
    milestone = client.post(
        f"/civic/promises/{promise_id}/milestones",
        json={"title": "Checkpoint", "evidence_url": "https://example.gov/evidence"},
    )
    assert milestone.status_code == 201, milestone.text
    milestone_id = milestone.json()["id"]

    _as_user(app, Session, member_id)
    assert client.patch(f"/civic/milestones/{milestone_id}?new_status=achieved").status_code == 403

    _as_user(app, Session, admin_id)
    assert client.patch(f"/civic/milestones/{milestone_id}?new_status=not-real").status_code == 400
    assert client.patch(f"/civic/milestones/{milestone_id}?new_status=achieved").status_code == 200
    assert client.patch(f"/civic/promises/{promise_id}?new_status=fulfilled").status_code == 200

    with Session() as session:
        assert session.get(Milestone, milestone_id).status == "achieved"
        assert session.get(Promise, promise_id).status == "fulfilled"


def test_authenticated_gets_are_never_publicly_cacheable():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/public")
    def public():
        return {"ok": True}

    client = TestClient(app)
    public = client.get("/public")
    assert public.headers["cache-control"].startswith("public")
    assert "Accept-Encoding" in public.headers["vary"]

    authenticated = client.get("/public", headers={"Authorization": "Bearer test"})
    assert authenticated.headers["cache-control"].startswith("private, no-store")
    assert {"authorization", "cookie"} <= {
        item.strip().lower() for item in authenticated.headers["vary"].split(",")
    }

    cookie_session = client.get("/public", cookies={"session": "test"})
    assert cookie_session.headers["cache-control"].startswith("private, no-store")


def test_operator_responses_are_never_cacheable():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/ops/runtime")
    @app.get("/v1/ops/runtime")
    def operator_runtime():
        return {"ok": True}

    client = TestClient(app)
    for path in ("/ops/runtime", "/v1/ops/runtime"):
        assert client.get(path, headers={"X-WTP-API-Key": "fixture"}).headers["cache-control"].startswith("no-store")
        assert client.get(path, params={"token": "fixture"}).headers["cache-control"].startswith("no-store")


def test_private_and_credentialed_responses_have_no_store():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/messages/conversations")
    @app.get("/v1/creator/videos/uploads")
    @app.get("/membership")
    def private_resource():
        return Response(status_code=401, headers={"Cache-Control": "public, max-age=60"})

    @app.get("/messages/unknown")
    def missing_message():
        return Response(status_code=404)

    @app.get("/public")
    def public_resource():
        return {"ok": True}

    client = TestClient(app)
    for path in ("/messages/conversations", "/messages/unknown", "/v1/creator/videos/uploads", "/membership"):
        assert client.get(path).headers["cache-control"].startswith("no-store")
    assert client.get("/public", headers={"X-WTP-API-Key": "fixture"}).headers["cache-control"].startswith("private, no-store")


def test_public_community_poster_preserves_immutable_cache_control():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/videos/community/{post_id}/poster")
    @app.get("/v1/videos/community/{post_id}/poster")
    def poster(post_id: int):
        return Response(
            content=f"poster-{post_id}".encode(),
            media_type="image/webp",
            headers={"Cache-Control": "public, max-age=2592000, immutable"},
        )

    @app.get("/videos")
    def personalized_videos():
        return {"videos": []}

    client = TestClient(app)
    assert client.get("/videos/community/924/poster").headers["cache-control"] == (
        "public, max-age=2592000, immutable"
    )
    assert client.get("/v1/videos/community/924/poster").headers["cache-control"] == (
        "public, max-age=2592000, immutable"
    )
    assert client.get("/videos").headers["cache-control"].startswith("no-store")


def test_pending_edit_is_published_only_after_allow_decision(tmp_path, monkeypatch):
    import services.content_moderation as moderation

    engine = create_engine(f"sqlite:///{tmp_path / 'moderation.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        post = DiscussionPost(
            author_label="Community member",
            body="Edited civic discussion",
            moderation_status="pending",
        )
        session.add(post)
        session.commit()
        post_id = post.id

    monkeypatch.setattr(moderation, "SessionLocal", Session)
    monkeypatch.setattr(moderation, "get_secret", lambda name: "test-key")
    monkeypatch.setattr(moderation, "_decision", lambda *args, **kwargs: "allow")
    moderation.moderate_discussion_record("post", post_id)

    with Session() as session:
        assert session.get(DiscussionPost, post_id).moderation_status == "published"
