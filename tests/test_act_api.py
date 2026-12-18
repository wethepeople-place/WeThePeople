import json
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.act_models import (
    ActReceipt,
    ActionCircle,
    CivicActivity,
    OfficialOfficeContact,
    Petition,
)
from models.auth_models import AuditLog, User
from models.database import Base, Bill, TrackedMember, get_db
from models.social_models import SystemEvent
from jobs.load_official_office_contacts import ContactFixtureError, load_fixture
from routers import act as act_router_module
from routers.act import router
from routers.government_feed import _validate_event_id
from services.jwt_auth import get_current_user, get_optional_user


def _environment():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return app, TestClient(app), Session


def _seed(Session):
    with Session() as session:
        verified = datetime.now(timezone.utc)
        user = User(email="resident@example.test", hashed_password="test", display_name="Resident", email_verified_at=verified)
        other = User(email="other@example.test", hashed_password="test", display_name="Other", email_verified_at=verified)
        admin = User(email="admin@example.test", hashed_password="test", display_name="ACT Reviewer", role="admin", email_verified_at=verified)
        member = TrackedMember(
            person_id="rep-example", bioguide_id="E000001", display_name="Representative Example",
            chamber="house", state="MD", party="I", is_active=1,
        )
        other_member = TrackedMember(
            person_id="rep-other", bioguide_id="E000002", display_name="Representative Other",
            chamber="house", state="VA", party="I", is_active=1,
        )
        bill = Bill(bill_id="hr6644-119", congress=119, bill_type="hr", bill_number=6644, title="Housing bill")
        session.add_all((user, other, admin, member, other_member, bill)); session.flush()
        now = datetime.now(timezone.utc)
        session.add_all((
            OfficialOfficeContact(
                person_id=member.person_id, office_type="district", label="District office",
                phone="301-555-0100", contact_url=None, source_url="https://example.house.gov/contact",
                source_publisher="U.S. House of Representatives", verification_status="verified",
                retrieved_at=now, verified_at=now,
            ),
            OfficialOfficeContact(
                person_id=member.person_id, office_type="contact_form", label="Official contact form",
                contact_url="https://example.house.gov/contact", source_url="https://example.house.gov/contact",
                source_publisher="U.S. House of Representatives", verification_status="verified",
                retrieved_at=now, verified_at=now,
            ),
            OfficialOfficeContact(
                person_id=member.person_id, office_type="washington", label="Old office",
                phone="202-555-0199", source_url="https://example.house.gov/contact",
                source_publisher="U.S. House of Representatives", verification_status="stale",
                retrieved_at=now, verified_at=now,
            ),
        ))
        session.commit()
        return user.id, other.id


def _as_user(app, Session, user_id):
    def current_user():
        with Session() as session:
            return session.get(User, user_id)

    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_optional_user] = current_user


def test_representative_act_options_expose_only_verified_public_contacts():
    _, client, Session = _environment(); _seed(Session)
    response = client.get("/act/representatives/rep-example")
    assert response.status_code == 200
    payload = response.json()
    assert {item["label"] for item in payload["contacts"]} == {"District office", "Official contact form"}
    assert payload["fallback"]["phone"] == "202-224-3121"
    assert payload["fallback"]["official_directory"] == {
        "label": "Official House member page",
        "url": "https://clerk.house.gov/Members/E000001",
        "publisher": "Office of the Clerk, U.S. House of Representatives",
    }
    assert payload["message_policy"] == {
        "auto_send": False,
        "delivery_claimed": False,
        "instructions": "Review your message, then copy it or open the official office form. WeThePeople does not submit it for you.",
    }
    assert client.get("/act/representatives/missing").status_code == 404


def test_receipts_are_authenticated_private_idempotent_and_cannot_be_retargeted():
    app, client, Session = _environment(); user_id, other_id = _seed(Session)
    body = {
        "idempotency_key": "rep-example-message", "action_kind": "message",
        "target_type": "representative", "target_id": "rep-example",
        "representative_id": "rep-example", "status": "opened",
        "private_note": "Office form opened", "allow_aggregate": False,
    }
    assert client.put("/act/receipts/rep-example-message", json=body).status_code == 401
    _as_user(app, Session, user_id)
    first = client.put("/act/receipts/rep-example-message", json=body)
    assert first.status_code == 200
    mismatch = {**body, "idempotency_key": "rep-mismatch-message", "representative_id": "rep-other"}
    assert client.put("/act/receipts/rep-mismatch-message", json=mismatch).status_code == 422
    body["status"] = "user_confirmed_submitted"
    second = client.put("/act/receipts/rep-example-message", json=body)
    assert second.json()["id"] == first.json()["id"]
    body["representative_id"] = None
    body["target_id"] = "rep-example"
    assert client.put("/act/receipts/rep-example-message", json=body).status_code == 409
    body["representative_id"] = "rep-example"
    body["target_id"] = "different"
    assert client.put("/act/receipts/rep-example-message", json=body).status_code == 409
    assert client.get("/act/receipts").json()["items"][0]["private_note"] == "Office form opened"

    _as_user(app, Session, other_id)
    assert client.get("/act/receipts").json()["items"] == []
    with Session() as session:
        assert session.query(ActReceipt).count() == 1


def test_action_circles_are_moderated_and_membership_identity_stays_private():
    app, client, Session = _environment(); user_id, other_id = _seed(Session)
    _as_user(app, Session, user_id)
    created = client.post("/act/circles", json={
        "name": "Maryland housing call circle",
        "objective": "Ask the delegation to explain its H.R. 6644 position.",
        "description": "Residents prepare sourced questions and contact their own congressional offices.",
        "target_type": "bill", "target_id": "hr6644-119", "geography": "Maryland",
        "location_precision": "state", "membership_mode": "open",
        "conduct_rules": "Use sourced claims, respect participants, and never publish private contact details.",
        "completion_condition": "The delegation publishes or sends a documented response.",
    })
    assert created.status_code == 201 and created.json()["moderation_status"] == "pending"
    assert client.get("/act/circles").json()["items"] == []
    with Session() as session:
        circle = session.get(ActionCircle, created.json()["id"]); circle.moderation_status = "published"; session.commit()

    _as_user(app, Session, other_id)
    joined = client.put(f"/act/circles/{created.json()['id']}/membership")
    assert joined.json() == {"status": "active", "member_count_is_public": True, "member_identity_is_public": False}
    public = client.get("/act/circles").json()["items"][0]
    assert public["member_count"] == 2 and "members" not in public


def test_activities_are_moderated_capacity_bounded_and_legal_actions_stay_disabled():
    app, client, Session = _environment(); user_id, other_id = _seed(Session)
    _as_user(app, Session, user_id)
    future = datetime.now(timezone.utc) + timedelta(days=2)
    created = client.post("/act/activities", json={
        "title": "Constituent call preparation",
        "description": "Prepare sourced questions before calling each participant's own office.",
        "host_type": "community", "format": "online", "starts_at": future.isoformat(),
        "timezone": "America/New_York", "public_url": "https://example.org/activity", "capacity": 1,
    })
    assert created.status_code == 201 and client.get("/act/activities").json()["items"] == []
    with Session() as session:
        activity = session.get(CivicActivity, created.json()["id"]); activity.moderation_status = "published"; session.commit()
    _as_user(app, Session, other_id)
    assert client.put(f"/act/activities/{created.json()['id']}/rsvp").json()["attendee_identity_is_public"] is False
    _as_user(app, Session, user_id)
    assert client.put(f"/act/activities/{created.json()['id']}/rsvp").status_code == 409
    _as_user(app, Session, other_id)
    assert client.delete(f"/act/activities/{created.json()['id']}/rsvp").status_code == 204
    _as_user(app, Session, user_id)
    assert client.put(f"/act/activities/{created.json()['id']}/rsvp").status_code == 200
    _as_user(app, Session, other_id)
    assert client.put(f"/act/activities/{created.json()['id']}/rsvp").status_code == 409
    assert client.get("/act/legal-pathways").json()["enabled"] is False
    assert client.get("/act/petitions").json() == {"enabled": True, "total": 0, "limit": 30, "offset": 0, "items": []}


def test_petitions_are_moderated_verified_private_and_auditable():
    app, client, Session = _environment(); user_id, other_id = _seed(Session)
    _as_user(app, Session, user_id)
    created = client.post("/act/petitions", json={
        "title": "Publish county shelter inspection reports",
        "summary": "Ask the county to publish timely shelter inspection reports in a searchable public format.",
        "description": "Residents need a consistent public record to understand shelter conditions and hold the responsible office accountable.",
        "requested_action": "Publish each inspection report within fourteen days, including findings and corrective actions.",
        "target_name": "Example County Department of Health",
        "target_kind": "agency", "scope": "local", "geography": "Example County",
        "signature_goal": 100, "target_url": "https://example.gov/health",
    })
    assert created.status_code == 201
    petition_id = created.json()["id"]
    assert client.get("/act/petitions").json()["items"] == []
    assert client.get(f"/act/petitions/{petition_id}").json()["moderation_status"] == "pending"

    with Session() as session:
        admin_id = session.query(User).filter_by(email="admin@example.test").one().id
    _as_user(app, Session, admin_id)
    queue = client.get("/act/admin/moderation").json()
    assert queue["counts"]["petitions"] == 1
    assert "signers" not in queue["items"][0]
    published = client.patch(f"/act/admin/petitions/{petition_id}", json={
        "status": "published", "reason": "Specific lawful request with a clearly named target.",
    })
    assert published.status_code == 200

    _as_user(app, Session, other_id)
    signed = client.put(f"/act/petitions/{petition_id}/signature", json={"display_publicly": False})
    assert signed.json() == {"signed": True, "signature_count": 1, "signer_identity_public": False}
    public = client.get(f"/act/petitions/{petition_id}").json()
    assert public["viewer_signed"] is True and public["signature_count"] == 1
    assert public["signature_policy"]["official_filing_signature"] is False
    assert "signers" not in public
    organizer = client.put(f"/act/petitions/{petition_id}/organizer-membership").json()
    assert organizer == {"status": "pending", "organizer_identity_public": False}

    _as_user(app, Session, user_id)
    owner_view = client.get(f"/act/petitions/{petition_id}").json()
    assert owner_view["viewer_can_manage_organizers"] is True
    assert owner_view["organizer_memberships"] == [{
        "user_id": other_id, "display_name": "Other", "status": "pending",
        "created_at": owner_view["organizer_memberships"][0]["created_at"],
    }]
    approved = client.patch(
        f"/act/petitions/{petition_id}/organizer-memberships/{other_id}",
        json={"status": "active"},
    )
    assert approved.status_code == 200 and approved.json()["status"] == "active"
    update = client.post(f"/act/petitions/{petition_id}/updates", json={
        "kind": "delivery", "title": "Delivered to the county",
        "body": "The petition and verified signature count were delivered during the public meeting.",
        "evidence_url": "https://example.gov/meetings/record", "petition_status": "delivered",
    })
    assert update.status_code == 201 and update.json()["status"] == "delivered"
    detail = client.get(f"/act/petitions/{petition_id}").json()
    assert detail["updates"][0]["kind"] == "delivery"
    with Session() as session:
        assert session.get(Petition, petition_id).delivered_at is not None
        events = session.query(SystemEvent).filter(
            SystemEvent.event_key.in_([
                f"petition:{petition_id}:petition_launched",
                f"petition:{petition_id}:petition_updated",
            ])
        ).all()
        assert {event.event_type for event in events} == {"petition_launched", "petition_updated"}
        assert all(event.publish_state == "published" for event in events)


def test_petition_feed_event_ids_are_safe_for_engagement():
    _validate_event_id("petition:42:petition_launched")
    _validate_event_id("petition:42:petition_updated")
    _validate_event_id("petition:42:petition_milestone:100")
    try:
        _validate_event_id("petition:42:petition_milestone:33")
        assert False, "unsupported petition milestone must fail"
    except Exception as error:
        assert getattr(error, "status_code", None) == 404


def test_reviewed_contact_loader_is_idempotent_and_rejects_nonofficial_sources():
    _, _, Session = _environment(); _seed(Session)
    now = datetime.now(timezone.utc).isoformat()
    payload = {"schema_version": 1, "contacts": [
        {
            "person_id": "rep-example", "office_type": "district", "label": "District office",
            "phone": "301-555-0100", "contact_url": "https://example.house.gov/contact",
            "source_url": "https://example.house.gov/contact", "source_publisher": "U.S. House of Representatives",
            "retrieved_at": now, "verified_at": now,
        },
        {
            "person_id": "rep-example", "office_type": "meeting_request", "label": "Request a meeting",
            "phone": None, "contact_url": "https://example.house.gov/schedule",
            "source_url": "https://example.house.gov/schedule", "source_publisher": "U.S. House of Representatives",
            "retrieved_at": now, "verified_at": now,
        },
    ]}
    with Session() as session:
        assert load_fixture(payload, session) == {"verified_contacts": 2, "members": 1}
        assert load_fixture(payload, session) == {"verified_contacts": 2, "members": 1}
        assert session.query(OfficialOfficeContact).filter_by(person_id="rep-example", office_type="district").count() == 1
        assert session.query(OfficialOfficeContact).filter_by(person_id="rep-example", office_type="meeting_request").count() == 1
        hostile = {"schema_version": 1, "contacts": [{**payload["contacts"][0], "source_url": "https://not-official.example/contact"}]}
        try:
            load_fixture(hostile, session)
            assert False, "nonofficial source must fail"
        except ContactFixtureError:
            pass


def test_petition_idea_analysis_requires_auth_uses_ai_and_has_safe_fallback(monkeypatch):
    app, client, Session = _environment(); user_id, _ = _seed(Session)
    body = {"idea": "Immediate reversal of the hemp ban", "clarifications": []}
    assert client.post("/act/petitions/analyze", json=body).status_code == 401

    _as_user(app, Session, user_id)
    suggestion = act_router_module.PetitionIdeaSuggestion(
        scope="federal",
        geography=None,
        issue_slug="hemp-cannabis",
        decision_makers=["lawmakers", "agency"],
        primary_decision_maker="lawmakers",
        audiences=["workers", "patients"],
        reasons=["jobs", "health", "rights"],
        tone="urgent",
        confidence="medium",
        rationale="A ban may involve federal lawmakers and an implementing agency, but the jurisdiction needs confirmation.",
        clarification_questions=["Is this a federal ban or a specific state policy?"],
    )
    monkeypatch.setattr(act_router_module, "_call_petition_ai", lambda request, agenda_topics: suggestion)
    analyzed = client.post("/act/petitions/analyze", json=body)
    assert analyzed.status_code == 200
    payload = analyzed.json()
    assert payload["source"] == "ai"
    assert payload["decision_makers"] == ["lawmakers", "agency"]
    assert payload["primary_decision_maker"] == "lawmakers"
    assert payload["issue_slug"] == "hemp-cannabis"
    assert payload["clarification_questions"] == ["Is this a federal ban or a specific state policy?"]

    def unavailable(_request, _agenda_topics):
        raise ValueError("provider unavailable")

    monkeypatch.setattr(act_router_module, "_call_petition_ai", unavailable)
    fallback = client.post("/act/petitions/analyze", json=body)
    assert fallback.status_code == 200
    fallback_payload = fallback.json()
    assert fallback_payload["source"] == "fallback"
    assert fallback_payload["confidence"] == "low"
    assert fallback_payload["clarification_questions"]
    assert fallback_payload["primary_decision_maker"] in fallback_payload["decision_makers"]

    clarified = client.post("/act/petitions/analyze", json={
        "idea": body["idea"],
        "clarifications": [{
            "question": fallback_payload["clarification_questions"][0],
            "answer": "This is the federal rule passed by Congress.",
        }],
    })
    assert clarified.status_code == 200
    assert clarified.json()["scope"] == "federal"
    assert clarified.json()["clarification_questions"] == []


def test_petition_ai_retries_with_json_mode_when_strict_schema_is_rejected(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    calls = []

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise act_router_module.requests.HTTPError(response=self)

        def json(self):
            return self._payload

    ai_result = {
        "scope": "federal",
        "geography": None,
        "issue_slug": "hemp-cannabis",
        "decision_makers": ["lawmakers", "agency"],
        "primary_decision_maker": "lawmakers",
        "audiences": ["workers", "patients"],
        "reasons": ["jobs", "health", "rights"],
        "tone": "urgent",
        "confidence": "medium",
        "rationale": "The proposal may require lawmakers and an implementing agency.",
        "clarification_questions": ["Which federal rule do you mean?"],
    }

    def fake_post(_url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) == 1:
            return FakeResponse(400)
        return FakeResponse(200, {
            "choices": [{"message": {"content": json.dumps(ai_result)}}],
            "usage": {},
            "model": "openai/gpt-5-mini",
        })

    monkeypatch.setattr(act_router_module.requests, "post", fake_post)
    result = act_router_module._call_petition_ai(
        act_router_module.PetitionIdeaAnalysisRequest(
            idea="Immediate reversal of the hemp ban",
            clarifications=[],
        ),
        [{"slug": "hemp-cannabis", "title": "Hemp & Cannabis"}],
    )

    assert len(calls) == 2
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert calls[1]["response_format"] == {"type": "json_object"}
    assert result.scope == "federal"
    assert result.issue_slug == "hemp-cannabis"
    assert result.decision_makers == ["lawmakers", "agency"]


def test_petition_fallback_matches_the_closest_available_agenda_topic():
    result = act_router_module._fallback_petition_analysis(
        "Immediate reversal of the hemp ban",
        agenda_topics=[
            {"slug": "housing-rent", "title": "Housing & Rent"},
            {"slug": "hemp-cannabis", "title": "Hemp & Cannabis"},
        ],
    )
    assert result.issue_slug == "hemp-cannabis"


def test_act_moderation_is_admin_only_transition_safe_and_audited():
    app, client, Session = _environment(); user_id, _ = _seed(Session)
    future = datetime.now(timezone.utc) + timedelta(days=3)
    with Session() as session:
        circle = ActionCircle(
            organizer_id=user_id, name="Housing evidence circle",
            objective="Ask representatives to respond to sourced housing evidence.",
            description="Residents prepare respectful questions tied to public legislative records.",
            target_type="bill", target_id="hr6644-119", location_precision="none",
            membership_mode="approval", conduct_rules="Use public evidence and never expose private contact details.",
            completion_condition="A documented official response is received.", moderation_status="pending",
        )
        session.add(circle); session.flush()
        activity = CivicActivity(
            organizer_id=user_id, circle_id=circle.id, title="Housing evidence preparation",
            description="Review public evidence before constituents contact their own offices.",
            host_type="community", format="online", starts_at=future,
            timezone="America/New_York", public_url="https://example.org/event", moderation_status="pending",
        )
        session.add(activity); session.commit(); circle_id, activity_id = circle.id, activity.id

    assert client.get("/act/admin/moderation").status_code == 401
    _as_user(app, Session, user_id)
    assert client.get("/act/admin/moderation").status_code == 403
    with Session() as session:
        admin_id = session.query(User).filter_by(email="admin@example.test").one().id
    _as_user(app, Session, admin_id)
    queue = client.get("/act/admin/moderation").json()
    assert queue["counts"] == {"circles": 1, "activities": 1, "petitions": 0}
    assert {item["organizer"]["display_name"] for item in queue["items"]} == {"Resident"}
    assert all("id" not in item["organizer"] for item in queue["items"])
    assert all("members" not in item and "attendees" not in item for item in queue["items"])

    blank_reason = client.patch(f"/act/admin/circles/{circle_id}", json={"status": "published", "reason": "          "})
    assert blank_reason.status_code == 422
    blocked = client.patch(f"/act/admin/activities/{activity_id}", json={"status": "published", "reason": "Reviewed and safe to publish."})
    assert blocked.status_code == 409
    published_circle = client.patch(f"/act/admin/circles/{circle_id}", json={"status": "published", "reason": "Objective and conduct rules are specific and safe."})
    assert published_circle.status_code == 200
    published_activity = client.patch(f"/act/admin/activities/{activity_id}", json={"status": "published", "reason": "Future public event with a safe HTTPS destination."})
    assert published_activity.status_code == 200
    assert client.patch(f"/act/admin/circles/{circle_id}", json={"status": "pending", "reason": "Invalid reverse transition attempt."}).status_code == 409
    with Session() as session:
        logs = session.query(AuditLog).filter(AuditLog.action.in_(("act_circle_moderated", "act_activity_moderated"))).all()
        assert len(logs) == 2 and all(log.user_id == admin_id for log in logs)

