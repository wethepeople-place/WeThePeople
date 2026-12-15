"""Privacy-safe Civic Conversation Loop ACT API.

The API prepares actions and stores optional private receipts. It never sends a
message, places a call, signs a petition, enrolls a plaintiff, or exposes member
and attendee identities publicly.
"""

from datetime import date, datetime, timezone
from typing import Literal, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.act_models import (
    ActReceipt,
    ActionCircle,
    ActionCircleMembership,
    CivicActivity,
    CivicActivityRsvp,
    OfficialOfficeContact,
    Petition,
    PetitionOrganizerMembership,
    PetitionSignature,
    PetitionUpdate,
)
from models.auth_models import User
from models.civic_models import Proposal
from models.database import Bill, TrackedMember, Vote, get_db
from models.issue_models import Issue, Video
from models.social_models import DiscussionPost
from services.jwt_auth import get_current_user, get_optional_user
from services.audit import log_from_request
from services.rate_limit_store import check_rate_limit
from services.rbac import require_role
from services.system_events import SystemEventDraft, publish_system_event


router = APIRouter(prefix="/act", tags=["act"])

ActionKind = Literal["call", "message", "follow", "event", "petition", "circle", "public_comment"]
TargetType = Literal["video", "discussion", "issue", "bill", "vote", "representative", "solution", "activity", "circle", "petition"]
ReceiptStatus = Literal["prepared", "opened", "user_confirmed_submitted", "response_received", "attended", "completed", "cancelled"]

OFFICIAL_CONTACT_HOSTS = ("house.gov", "senate.gov", "congress.gov")


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _rate_limit(request: Request, user: User, endpoint: str, maximum: int, db: Session) -> None:
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(
        ip=f"user:{user.id}:ip:{host}", endpoint=endpoint,
        max_requests=maximum, window_seconds=60, db=db,
    )
    if not allowed:
        retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
        raise HTTPException(status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry_after)})


def _safe_official_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == allowed or host.endswith(f".{allowed}") for allowed in OFFICIAL_CONTACT_HOSTS):
        raise ValueError("Contact links must use an official House, Senate, or Congress HTTPS domain")
    return parsed.geturl()


def _safe_public_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Public activity links must be credential-free HTTPS URLs")
    return parsed.geturl()


def _target_exists(db: Session, target_type: str, target_id: str) -> bool:
    if target_type == "video": return db.get(Video, target_id) is not None
    if target_type == "issue": return db.get(Issue, target_id) is not None
    if target_type == "bill": return db.get(Bill, target_id) is not None
    if target_type == "representative": return db.query(TrackedMember).filter_by(person_id=target_id, is_active=1).first() is not None
    try:
        numeric_id = int(target_id)
    except ValueError:
        return False
    model = {
        "discussion": DiscussionPost, "vote": Vote, "solution": Proposal,
        "activity": CivicActivity, "circle": ActionCircle, "petition": Petition,
    }.get(target_type)
    return model is not None and db.get(model, numeric_id) is not None


class ReceiptWrite(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
    action_kind: ActionKind
    target_type: TargetType
    target_id: str = Field(min_length=1, max_length=255)
    representative_id: Optional[str] = Field(default=None, max_length=100)
    status: ReceiptStatus
    private_note: Optional[str] = Field(default=None, max_length=2000)
    allow_aggregate: bool = False

    @field_validator("target_id", "private_note")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class CircleCreate(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    objective: str = Field(min_length=10, max_length=500)
    description: str = Field(min_length=20, max_length=10000)
    target_type: TargetType
    target_id: str = Field(min_length=1, max_length=255)
    geography: Optional[str] = Field(default=None, max_length=120)
    location_precision: Literal["none", "state", "district", "city"] = "none"
    membership_mode: Literal["open", "approval"] = "approval"
    conduct_rules: str = Field(min_length=20, max_length=5000)
    completion_condition: str = Field(min_length=10, max_length=500)

    @field_validator("name", "objective", "description", "target_id", "geography", "conduct_rules", "completion_condition")
    @classmethod
    def trim_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class ActivityCreate(BaseModel):
    circle_id: Optional[int] = Field(default=None, ge=1)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=20, max_length=10000)
    host_type: Literal["official", "organization", "community"]
    format: Literal["in_person", "online", "hybrid"]
    starts_at: datetime
    ends_at: Optional[datetime] = None
    timezone: str = Field(min_length=1, max_length=80)
    public_location: Optional[str] = Field(default=None, max_length=500)
    public_url: Optional[str] = Field(default=None, max_length=500)
    accessibility: Optional[str] = Field(default=None, max_length=2000)
    capacity: Optional[int] = Field(default=None, ge=1, le=100000)

    @field_validator("public_url")
    @classmethod
    def validate_public_url(cls, value):
        return _safe_public_url(value)


class PetitionCreate(BaseModel):
    title: str = Field(min_length=10, max_length=180)
    summary: str = Field(min_length=20, max_length=500)
    description: str = Field(min_length=50, max_length=20000)
    requested_action: str = Field(min_length=20, max_length=5000)
    target_name: str = Field(min_length=2, max_length=200)
    target_kind: Literal["official", "agency", "government_body", "institution", "company", "other"]
    target_url: Optional[str] = Field(default=None, max_length=500)
    issue_slug: Optional[str] = Field(default=None, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    geography: Optional[str] = Field(default=None, max_length=120)
    scope: Literal["local", "state", "federal", "national"]
    signature_goal: int = Field(default=100, ge=10, le=10_000_000)
    deadline: Optional[date] = None
    video_url: Optional[str] = Field(default=None, max_length=500)

    @field_validator("target_url", "video_url")
    @classmethod
    def validate_urls(cls, value):
        return _safe_public_url(value)

    @field_validator(
        "title", "summary", "description", "requested_action", "target_name",
        "issue_slug", "geography", mode="before",
    )
    @classmethod
    def trim_petition_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class PetitionSignatureWrite(BaseModel):
    display_publicly: bool = False


class PetitionOrganizerDecision(BaseModel):
    status: Literal["active", "declined", "removed"]


class PetitionUpdateCreate(BaseModel):
    kind: Literal["organizer_update", "delivery", "response", "outcome"]
    title: str = Field(min_length=5, max_length=180)
    body: str = Field(min_length=20, max_length=10000)
    evidence_url: Optional[str] = Field(default=None, max_length=500)
    petition_status: Optional[Literal["open", "delivered", "response_received", "won", "partially_won", "closed"]] = None

    @field_validator("evidence_url")
    @classmethod
    def validate_evidence_url(cls, value):
        return _safe_public_url(value)

    @field_validator("title", "body", mode="before")
    @classmethod
    def trim_update_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class ModerationDecision(BaseModel):
    status: str = Field(min_length=6, max_length=20)
    reason: str = Field(min_length=10, max_length=1000)

    @field_validator("status", "reason", mode="before")
    @classmethod
    def trim_decision(cls, value):
        return value.strip() if isinstance(value, str) else value


def _contact(row: OfficialOfficeContact) -> dict:
    return {
        "id": row.id,
        "office_type": row.office_type,
        "label": row.label,
        "phone": row.phone,
        "contact_url": row.contact_url,
        "address": row.address,
        "source": {"publisher": row.source_publisher, "url": row.source_url},
        "verification_status": row.verification_status,
        "retrieved_at": row.retrieved_at.isoformat(),
        "verified_at": row.verified_at.isoformat(),
    }


def _circle(row: ActionCircle, db: Session, user: Optional[User]) -> dict:
    public_count = db.query(ActionCircleMembership).filter_by(circle_id=row.id, status="active").count()
    viewer = None
    if user:
        membership = db.query(ActionCircleMembership).filter_by(circle_id=row.id, user_id=user.id).first()
        viewer = membership.status if membership else None
    return {
        "id": row.id,
        "name": row.name,
        "objective": row.objective,
        "description": row.description,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "geography": row.geography,
        "location_precision": row.location_precision,
        "membership_mode": row.membership_mode,
        "conduct_rules": row.conduct_rules,
        "completion_condition": row.completion_condition,
        "moderation_status": row.moderation_status,
        "member_count": public_count,
        "viewer_membership_status": viewer,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/representatives/{person_id}")
def representative_actions(person_id: str, db: Session = Depends(get_db)):
    member = db.query(TrackedMember).filter_by(person_id=person_id, is_active=1).first()
    if member is None:
        raise HTTPException(status_code=404, detail="Representative not found")
    contacts = db.query(OfficialOfficeContact).filter_by(person_id=person_id, verification_status="verified").order_by(
        OfficialOfficeContact.office_type.asc(), OfficialOfficeContact.label.asc()
    ).all()
    if member.chamber == "house":
        official_directory = {
            "label": "Official House member page",
            "url": f"https://clerk.house.gov/Members/{member.bioguide_id}",
            "publisher": "Office of the Clerk, U.S. House of Representatives",
        }
    else:
        official_directory = {
            "label": "Official Senate directory",
            "url": "https://www.senate.gov/senators/senators-contact.htm",
            "publisher": "U.S. Senate",
        }
    return {
        "representative": {
            "person_id": member.person_id,
            "display_name": member.display_name,
            "chamber": member.chamber,
            "state": member.state,
            "party": member.party,
        },
        "contacts": [_contact(row) for row in contacts],
        "fallback": {
            "label": "U.S. Capitol Switchboard",
            "phone": "202-224-3121",
            "official_directory": official_directory,
            "source": {"publisher": "U.S. Senate", "url": "https://www.senate.gov/senators/senators-contact.htm"},
        },
        "message_policy": {
            "auto_send": False,
            "delivery_claimed": False,
            "instructions": "Review your message, then copy it or open the official office form. WeThePeople does not submit it for you.",
        },
    }


@router.get("/receipts")
def list_receipts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(ActReceipt).filter_by(user_id=user.id).order_by(ActReceipt.created_at.desc(), ActReceipt.id.desc()).limit(100).all()
    return {"items": [{
        "id": row.id, "action_kind": row.action_kind, "target_type": row.target_type,
        "target_id": row.target_id, "representative_id": row.representative_id,
        "status": row.status, "private_note": row.private_note,
        "allow_aggregate": bool(row.allow_aggregate), "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    } for row in rows]}


@router.put("/receipts/{idempotency_key}")
def save_receipt(idempotency_key: str, body: ReceiptWrite, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:receipt", 20, db)
    if idempotency_key != body.idempotency_key:
        raise HTTPException(status_code=422, detail="Idempotency key mismatch")
    row = db.query(ActReceipt).filter_by(user_id=user.id, idempotency_key=idempotency_key).first()
    immutable = (row.action_kind, row.target_type, row.target_id, row.representative_id) if row is not None else None
    incoming = (body.action_kind, body.target_type, body.target_id, body.representative_id)
    if immutable and immutable != incoming:
        raise HTTPException(status_code=409, detail="An action receipt cannot be retargeted")
    if body.representative_id and db.query(TrackedMember).filter_by(person_id=body.representative_id, is_active=1).first() is None:
        raise HTTPException(status_code=404, detail="Representative not found")
    if body.target_type == "representative" and body.representative_id not in (None, body.target_id):
        raise HTTPException(status_code=422, detail="Representative receipt target mismatch")
    if not _target_exists(db, body.target_type, body.target_id):
        raise HTTPException(status_code=404, detail="ACT target not found")
    if row is None:
        row = ActReceipt(user_id=user.id, idempotency_key=idempotency_key)
        db.add(row)
    row.action_kind, row.target_type, row.target_id, row.representative_id = incoming
    row.status = body.status
    row.private_note = body.private_note or None
    row.allow_aggregate = int(body.allow_aggregate)
    db.commit(); db.refresh(row)
    return {"id": row.id, "status": row.status, "allow_aggregate": bool(row.allow_aggregate)}


@router.get("/circles")
def list_circles(
    target_type: Optional[TargetType] = None,
    target_id: Optional[str] = Query(default=None, min_length=1, max_length=255),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    query = db.query(ActionCircle).filter(ActionCircle.moderation_status.in_(("published", "completed")))
    if target_type: query = query.filter(ActionCircle.target_type == target_type)
    if target_id: query = query.filter(ActionCircle.target_id == target_id)
    rows = query.order_by(ActionCircle.created_at.desc(), ActionCircle.id.desc()).limit(50).all()
    return {"items": [_circle(row, db, user) for row in rows]}


@router.post("/circles", status_code=status.HTTP_201_CREATED)
def create_circle(body: CircleCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:circle-create", 3, db)
    if not _target_exists(db, body.target_type, body.target_id):
        raise HTTPException(status_code=404, detail="ACT target not found")
    row = ActionCircle(organizer_id=user.id, moderation_status="pending", **body.model_dump())
    db.add(row); db.flush()
    db.add(ActionCircleMembership(circle_id=row.id, user_id=user.id, role="organizer", status="active"))
    db.commit(); db.refresh(row)
    return {"id": row.id, "moderation_status": row.moderation_status, "message": "Circle submitted for moderation"}


@router.put("/circles/{circle_id}/membership")
def join_circle(circle_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:circle-membership", 10, db)
    circle = db.get(ActionCircle, circle_id)
    if circle is None or circle.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Action Circle not found")
    row = db.query(ActionCircleMembership).filter_by(circle_id=circle_id, user_id=user.id).first()
    next_status = "active" if circle.membership_mode == "open" else "pending"
    if row is None:
        row = ActionCircleMembership(circle_id=circle_id, user_id=user.id, role="member")
        db.add(row)
    row.status = next_status
    db.commit()
    return {"status": next_status, "member_count_is_public": True, "member_identity_is_public": False}


@router.get("/activities")
def list_activities(circle_id: Optional[int] = Query(default=None, ge=1), db: Session = Depends(get_db)):
    query = db.query(CivicActivity).filter_by(moderation_status="published")
    if circle_id: query = query.filter_by(circle_id=circle_id)
    rows = query.order_by(CivicActivity.starts_at.asc()).limit(100).all()
    return {"items": [{
        "id": row.id, "circle_id": row.circle_id, "title": row.title, "description": row.description,
        "host_type": row.host_type, "format": row.format, "starts_at": row.starts_at.isoformat(),
        "ends_at": row.ends_at.isoformat() if row.ends_at else None, "timezone": row.timezone,
        "public_location": row.public_location, "public_url": row.public_url,
        "accessibility": row.accessibility, "capacity": row.capacity,
    } for row in rows]}


@router.post("/activities", status_code=status.HTTP_201_CREATED)
def create_activity(body: ActivityCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:activity-create", 5, db)
    if body.ends_at and _utc(body.ends_at) <= _utc(body.starts_at):
        raise HTTPException(status_code=422, detail="Activity end must be after its start")
    if _utc(body.starts_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Activity must start in the future")
    if body.circle_id:
        membership = db.query(ActionCircleMembership).filter_by(circle_id=body.circle_id, user_id=user.id, status="active").first()
        if membership is None or membership.role not in ("organizer", "moderator"):
            raise HTTPException(status_code=403, detail="Only Circle organizers or moderators may add activities")
    row = CivicActivity(organizer_id=user.id, moderation_status="pending", **body.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "moderation_status": row.moderation_status, "message": "Activity submitted for moderation"}


@router.put("/activities/{activity_id}/rsvp")
def rsvp_activity(activity_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:activity-rsvp", 10, db)
    activity = db.get(CivicActivity, activity_id)
    if activity is None or activity.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Activity not found")
    if _utc(activity.starts_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This activity has already started")
    row = db.query(CivicActivityRsvp).filter_by(activity_id=activity_id, user_id=user.id).first()
    if row is None or row.status != "going":
        if activity.capacity:
            going = db.query(CivicActivityRsvp).filter_by(activity_id=activity_id, status="going").count()
            if going >= activity.capacity:
                raise HTTPException(status_code=409, detail="Activity capacity reached")
    if row is None:
        row = CivicActivityRsvp(activity_id=activity_id, user_id=user.id, status="going")
        db.add(row)
    else:
        row.status = "going"
    db.commit()
    return {"status": "going", "attendee_identity_is_public": False}


@router.delete("/activities/{activity_id}/rsvp", status_code=status.HTTP_204_NO_CONTENT)
def cancel_rsvp(activity_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:activity-rsvp", 10, db)
    row = db.query(CivicActivityRsvp).filter_by(activity_id=activity_id, user_id=user.id).first()
    if row:
        row.status = "cancelled"; db.commit()
    return None


@router.get("/legal-pathways")
def legal_pathway_gate():
    return {
        "enabled": False,
        "actions": [],
        "message": "Legal pathways require separate legal, privacy, source-verification, and operator approval. WeThePeople does not determine eligibility or enroll plaintiffs.",
    }


def _require_verified_email(user: User) -> None:
    if user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Verify your email before creating, signing, or organizing a petition")


def _petition_counts(row: Petition, db: Session) -> tuple[int, int]:
    signatures = db.query(PetitionSignature).filter_by(petition_id=row.id).count()
    organizers = db.query(PetitionOrganizerMembership).filter_by(petition_id=row.id, status="active").count()
    return signatures, organizers


def _petition(row: Petition, db: Session, user: Optional[User], include_updates: bool = False) -> dict:
    signatures, organizers = _petition_counts(row, db)
    owner = db.get(User, row.organizer_id)
    viewer_signed = False
    viewer_organizer_status = None
    viewer_can_manage = False
    viewer_can_manage_organizers = False
    if user:
        viewer_signed = db.query(PetitionSignature).filter_by(petition_id=row.id, user_id=user.id).first() is not None
        membership = db.query(PetitionOrganizerMembership).filter_by(petition_id=row.id, user_id=user.id).first()
        viewer_organizer_status = membership.status if membership else None
        viewer_can_manage = bool(membership and membership.status == "active" and membership.role in ("owner", "organizer"))
        viewer_can_manage_organizers = bool(membership and membership.status == "active" and membership.role == "owner")
    payload = {
        "id": row.id,
        "title": row.title,
        "summary": row.summary,
        "description": row.description,
        "requested_action": row.requested_action,
        "target_name": row.target_name,
        "target_kind": row.target_kind,
        "target_url": row.target_url,
        "issue_slug": row.issue_slug,
        "geography": row.geography,
        "scope": row.scope,
        "signature_goal": row.signature_goal,
        "signature_count": signatures,
        "organizer_count": organizers,
        "deadline": row.deadline.isoformat() if row.deadline else None,
        "video_url": row.video_url,
        "status": row.status,
        "moderation_status": row.moderation_status,
        "organizer": {"display_name": (owner.display_name or owner.username or "Community member") if owner else "Community member"},
        "viewer_signed": viewer_signed,
        "viewer_organizer_status": viewer_organizer_status,
        "viewer_can_manage": viewer_can_manage,
        "viewer_can_manage_organizers": viewer_can_manage_organizers,
        "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "signature_policy": {
            "verified_account_required": True,
            "signer_identities_public": False,
            "official_filing_signature": False,
            "notice": "A signature records community support on WeThePeople. It is not an official ballot, recall, referendum, or candidate filing signature.",
        },
    }
    if include_updates:
        updates = db.query(PetitionUpdate).filter_by(petition_id=row.id).order_by(PetitionUpdate.created_at.desc(), PetitionUpdate.id.desc()).all()
        payload["updates"] = [{
            "id": update.id,
            "kind": update.kind,
            "title": update.title,
            "body": update.body,
            "evidence_url": update.evidence_url,
            "created_at": update.created_at.isoformat(),
        } for update in updates]
        if viewer_can_manage_organizers:
            memberships = (
                db.query(PetitionOrganizerMembership, User)
                .join(User, User.id == PetitionOrganizerMembership.user_id)
                .filter(
                    PetitionOrganizerMembership.petition_id == row.id,
                    PetitionOrganizerMembership.role == "organizer",
                    PetitionOrganizerMembership.status.in_(("pending", "active")),
                )
                .order_by(PetitionOrganizerMembership.created_at.asc(), PetitionOrganizerMembership.id.asc())
                .all()
            )
            payload["organizer_memberships"] = [{
                "user_id": membership.user_id,
                "display_name": member.display_name or member.username or "Community member",
                "status": membership.status,
                "created_at": membership.created_at.isoformat(),
            } for membership, member in memberships]
    return payload


def _petition_event(
    db: Session,
    row: Petition,
    event_type: str,
    *,
    milestone: Optional[int] = None,
    update: Optional[PetitionUpdate] = None,
) -> None:
    signatures, _ = _petition_counts(row, db)
    issue = db.get(Issue, row.issue_slug) if row.issue_slug else None
    suffix = f":{milestone}" if milestone is not None else ""
    if event_type == "petition_launched":
        label = "Petition launched"
        headline = row.title
        summary = row.summary
        importance = 5
    elif event_type == "petition_milestone":
        label = "Petition milestone"
        headline = f"{row.title} reached {milestone}% of its signature goal"
        summary = f"{signatures:,} verified members have signed toward a goal of {row.signature_goal:,}."
        importance = 4
    else:
        label = "Petition update"
        headline = f"{row.title}: {update.title}" if update else row.title
        summary = update.body if update else row.summary
        importance = 5
    publish_system_event(db, SystemEventDraft(
        event_key=f"petition:{row.id}:{event_type}{suffix}",
        event_type=event_type,
        source_type="community_petition",
        source_record_id=str(row.id),
        source_label="WeThePeople community petition",
        source_url=f"https://wethepeople.place/act/petitions/{row.id}",
        occurred_at=datetime.now(timezone.utc),
        importance=importance,
        issue_slug=row.issue_slug,
        payload={
            "label": label,
            "headline": headline,
            "summary": summary,
            "issue": {
                "slug": row.issue_slug or "petitions",
                "title": issue.title if issue else "Petitions",
            },
            "petition_id": row.id,
            "petition_path": f"/act/petitions/{row.id}",
            "petition_status": row.status,
            "petition_signature_count": signatures,
            "petition_signature_goal": row.signature_goal,
            "petition_target_name": row.target_name,
            "petition_scope": row.scope,
        },
    ))


@router.get("/petitions")
def list_petitions(
    issue_slug: Optional[str] = Query(default=None, max_length=100),
    petition_status: Optional[Literal["open", "delivered", "response_received", "won", "partially_won", "closed"]] = Query(default=None, alias="status"),
    q: Optional[str] = Query(default=None, min_length=2, max_length=100),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    query = db.query(Petition).filter(Petition.moderation_status == "published")
    if issue_slug:
        query = query.filter(Petition.issue_slug == issue_slug)
    if petition_status:
        query = query.filter(Petition.status == petition_status)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(Petition.title.ilike(pattern), Petition.summary.ilike(pattern), Petition.target_name.ilike(pattern)))
    total = query.count()
    rows = query.order_by(Petition.created_at.desc(), Petition.id.desc()).offset(offset).limit(limit).all()
    return {"enabled": True, "total": total, "limit": limit, "offset": offset, "items": [_petition(row, db, user) for row in rows]}


@router.post("/petitions", status_code=status.HTTP_201_CREATED)
def create_petition(body: PetitionCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_verified_email(user)
    _rate_limit(request, user, "act:petition-create", 3, db)
    if body.deadline and body.deadline <= date.today():
        raise HTTPException(status_code=422, detail="Petition deadline must be in the future")
    if body.issue_slug and db.get(Issue, body.issue_slug) is None:
        raise HTTPException(status_code=404, detail="Agenda topic not found")
    row = Petition(organizer_id=user.id, moderation_status="pending", status="open", **body.model_dump())
    db.add(row)
    db.flush()
    db.add(PetitionOrganizerMembership(petition_id=row.id, user_id=user.id, role="owner", status="active"))
    log_from_request(
        db, request, action="petition_submitted", user_id=user.id,
        resource="petition", resource_id=str(row.id),
        details={"title": row.title, "target_name": row.target_name},
    )
    db.refresh(row)
    return {"id": row.id, "moderation_status": row.moderation_status, "message": "Petition submitted for moderation"}


@router.get("/petitions/{petition_id}")
def get_petition(petition_id: int, user: Optional[User] = Depends(get_optional_user), db: Session = Depends(get_db)):
    row = db.get(Petition, petition_id)
    if row is None or row.moderation_status != "published":
        if user is None or row is None or row.organizer_id != user.id:
            raise HTTPException(status_code=404, detail="Petition not found")
    return _petition(row, db, user, include_updates=True)


@router.put("/petitions/{petition_id}/signature")
def sign_petition(petition_id: int, body: PetitionSignatureWrite, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_verified_email(user)
    _rate_limit(request, user, "act:petition-signature", 15, db)
    row = db.get(Petition, petition_id)
    if row is None or row.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Petition not found")
    if row.status != "open" or (row.deadline and row.deadline < date.today()):
        raise HTTPException(status_code=409, detail="This petition is no longer accepting signatures")
    signature = db.query(PetitionSignature).filter_by(petition_id=petition_id, user_id=user.id).first()
    if signature is None:
        signature = PetitionSignature(petition_id=petition_id, user_id=user.id)
        db.add(signature)
    signature.display_publicly = body.display_publicly
    db.flush()
    signature_count = db.query(PetitionSignature).filter_by(petition_id=petition_id).count()
    for milestone in (25, 50, 75, 100):
        threshold = max(1, (row.signature_goal * milestone + 99) // 100)
        if signature_count == threshold:
            _petition_event(db, row, "petition_milestone", milestone=milestone)
    db.commit()
    return {"signed": True, "signature_count": signature_count, "signer_identity_public": False}


@router.delete("/petitions/{petition_id}/signature", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_petition_signature(petition_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "act:petition-signature", 15, db)
    signature = db.query(PetitionSignature).filter_by(petition_id=petition_id, user_id=user.id).first()
    if signature:
        db.delete(signature)
        db.commit()
    return None


@router.put("/petitions/{petition_id}/organizer-membership")
def request_petition_organizer_membership(petition_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_verified_email(user)
    _rate_limit(request, user, "act:petition-organizer", 8, db)
    petition = db.get(Petition, petition_id)
    if petition is None or petition.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Petition not found")
    membership = db.query(PetitionOrganizerMembership).filter_by(petition_id=petition_id, user_id=user.id).first()
    if membership is None:
        membership = PetitionOrganizerMembership(petition_id=petition_id, user_id=user.id, role="organizer", status="pending")
        db.add(membership)
    elif membership.role != "owner":
        membership.status = "pending"
    db.commit()
    return {"status": membership.status, "organizer_identity_public": False}


@router.patch("/petitions/{petition_id}/organizer-memberships/{member_user_id}")
def decide_petition_organizer_membership(
    petition_id: int,
    member_user_id: int,
    body: PetitionOrganizerDecision,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_verified_email(user)
    _rate_limit(request, user, "act:petition-organizer-decision", 15, db)
    petition = db.get(Petition, petition_id)
    if petition is None or petition.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Petition not found")
    owner = db.query(PetitionOrganizerMembership).filter_by(
        petition_id=petition_id, user_id=user.id, role="owner", status="active",
    ).first()
    if owner is None:
        raise HTTPException(status_code=403, detail="Only the petition owner may manage organizer requests")
    membership = db.query(PetitionOrganizerMembership).filter_by(
        petition_id=petition_id, user_id=member_user_id, role="organizer",
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Organizer request not found")
    previous = membership.status
    allowed = {
        "pending": {"active", "declined"},
        "active": {"removed"},
        "declined": {"active"},
        "removed": {"active"},
        "left": {"active"},
    }
    if body.status not in allowed.get(previous, set()):
        raise HTTPException(status_code=409, detail=f"Cannot change organizer request from {previous} to {body.status}")
    membership.status = body.status
    log_from_request(
        db, request, action="petition_organizer_membership_decided", user_id=user.id,
        resource="petition", resource_id=str(petition_id),
        details={"member_user_id": member_user_id, "from": previous, "to": body.status},
    )
    return {"user_id": member_user_id, "status": membership.status}


PETITION_STATUS_TRANSITIONS = {
    "open": {"delivered", "closed"},
    "delivered": {"response_received", "won", "partially_won", "closed"},
    "response_received": {"won", "partially_won", "closed"},
    "won": set(), "partially_won": {"won", "closed"}, "closed": set(),
}


@router.post("/petitions/{petition_id}/updates", status_code=status.HTTP_201_CREATED)
def create_petition_update(petition_id: int, body: PetitionUpdateCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _require_verified_email(user)
    _rate_limit(request, user, "act:petition-update", 10, db)
    petition = db.get(Petition, petition_id)
    if petition is None or petition.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Petition not found")
    membership = db.query(PetitionOrganizerMembership).filter_by(petition_id=petition_id, user_id=user.id, status="active").first()
    if membership is None:
        raise HTTPException(status_code=403, detail="Only active petition organizers may post updates")
    if body.petition_status:
        if body.petition_status not in PETITION_STATUS_TRANSITIONS.get(petition.status, set()):
            raise HTTPException(status_code=409, detail=f"Cannot change petition from {petition.status} to {body.petition_status}")
        petition.status = body.petition_status
        if body.petition_status == "delivered":
            petition.delivered_at = datetime.now(timezone.utc)
        if body.petition_status in ("won", "partially_won", "closed"):
            petition.closed_at = datetime.now(timezone.utc)
    update = PetitionUpdate(
        petition_id=petition_id, author_id=user.id, kind=body.kind,
        title=body.title, body=body.body, evidence_url=body.evidence_url,
    )
    db.add(update)
    db.flush()
    _petition_event(db, petition, "petition_updated", update=update)
    log_from_request(
        db, request, action="petition_updated", user_id=user.id,
        resource="petition", resource_id=str(petition.id),
        details={"kind": body.kind, "status": petition.status, "evidence_url": body.evidence_url},
    )
    db.refresh(update)
    return {"id": update.id, "status": petition.status, "message": "Petition update published"}


def _admin_circle(row: ActionCircle, db: Session) -> dict:
    organizer = db.get(User, row.organizer_id)
    return {
        "kind": "circle", "id": row.id, "moderation_status": row.moderation_status,
        "organizer": {"display_name": organizer.display_name or "Community member"},
        "name": row.name, "objective": row.objective, "description": row.description,
        "target_type": row.target_type, "target_id": row.target_id,
        "geography": row.geography, "location_precision": row.location_precision,
        "membership_mode": row.membership_mode, "conduct_rules": row.conduct_rules,
        "completion_condition": row.completion_condition,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


def _admin_activity(row: CivicActivity, db: Session) -> dict:
    organizer = db.get(User, row.organizer_id)
    return {
        "kind": "activity", "id": row.id, "moderation_status": row.moderation_status,
        "organizer": {"display_name": organizer.display_name or "Community member"},
        "circle_id": row.circle_id, "title": row.title, "description": row.description,
        "host_type": row.host_type, "format": row.format,
        "starts_at": row.starts_at.isoformat(), "ends_at": row.ends_at.isoformat() if row.ends_at else None,
        "timezone": row.timezone, "public_location": row.public_location,
        "public_url": row.public_url, "accessibility": row.accessibility, "capacity": row.capacity,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


def _admin_petition(row: Petition, db: Session) -> dict:
    organizer = db.get(User, row.organizer_id)
    signatures, organizers = _petition_counts(row, db)
    return {
        "kind": "petition", "id": row.id, "moderation_status": row.moderation_status,
        "organizer": {"display_name": (organizer.display_name or organizer.username or "Community member") if organizer else "Community member"},
        "title": row.title, "summary": row.summary, "description": row.description,
        "requested_action": row.requested_action, "target_name": row.target_name,
        "target_kind": row.target_kind, "target_url": row.target_url,
        "issue_slug": row.issue_slug, "geography": row.geography, "scope": row.scope,
        "signature_goal": row.signature_goal, "signature_count": signatures,
        "organizer_count": organizers,
        "deadline": row.deadline.isoformat() if row.deadline else None,
        "video_url": row.video_url, "status": row.status,
        "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
    }


@router.get("/admin/moderation")
def moderation_queue(
    kind: Literal["all", "circle", "activity", "petition"] = "all",
    moderation_status: Literal["pending", "published", "hidden", "archived", "cancelled", "completed"] = Query("pending", alias="status"),
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    admin: User = Depends(require_role("admin")), db: Session = Depends(get_db),
):
    items = []
    circle_total = activity_total = petition_total = 0
    if kind in ("all", "circle") and moderation_status != "cancelled":
        circle_query = db.query(ActionCircle).filter_by(moderation_status=moderation_status)
        circle_total = circle_query.count()
        items.extend(_admin_circle(row, db) for row in circle_query.order_by(ActionCircle.created_at.desc(), ActionCircle.id.desc()).limit(200).all())
    if kind in ("all", "activity") and moderation_status != "archived":
        activity_query = db.query(CivicActivity).filter_by(moderation_status=moderation_status)
        activity_total = activity_query.count()
        items.extend(_admin_activity(row, db) for row in activity_query.order_by(CivicActivity.created_at.desc(), CivicActivity.id.desc()).limit(200).all())
    if kind in ("all", "petition") and moderation_status not in ("archived", "cancelled", "completed"):
        petition_query = db.query(Petition).filter_by(moderation_status=moderation_status)
        petition_total = petition_query.count()
        items.extend(_admin_petition(row, db) for row in petition_query.order_by(Petition.created_at.desc(), Petition.id.desc()).limit(200).all())
    items.sort(key=lambda item: (item["created_at"], item["kind"], item["id"]), reverse=True)
    return {"total": circle_total + activity_total + petition_total, "counts": {"circles": circle_total, "activities": activity_total, "petitions": petition_total}, "limit": limit, "offset": offset, "items": items[offset:offset + limit]}


CIRCLE_TRANSITIONS = {
    "pending": {"published", "hidden"}, "published": {"hidden", "completed", "archived"},
    "hidden": {"published", "archived"}, "completed": {"archived"}, "archived": set(),
}
ACTIVITY_TRANSITIONS = {
    "pending": {"published", "hidden", "cancelled"}, "published": {"hidden", "cancelled", "completed"},
    "hidden": {"published", "cancelled"}, "cancelled": set(), "completed": set(),
}
PETITION_MODERATION_TRANSITIONS = {
    "pending": {"published", "hidden"}, "published": {"hidden"}, "hidden": {"published"},
}


def _moderate(row, body: ModerationDecision, transitions: dict, kind: str, request: Request, admin: User, db: Session):
    if body.status not in transitions.get(row.moderation_status, set()):
        raise HTTPException(status_code=409, detail=f"Cannot change {kind} from {row.moderation_status} to {body.status}")
    if kind == "activity" and body.status == "published":
        if _utc(row.starts_at) <= datetime.now(timezone.utc):
            raise HTTPException(status_code=409, detail="Past activities cannot be published")
        if row.circle_id:
            circle = db.get(ActionCircle, row.circle_id)
            if circle is None or circle.moderation_status != "published":
                raise HTTPException(status_code=409, detail="Publish the linked Circle before publishing this activity")
    previous = row.moderation_status
    row.moderation_status = body.status
    log_from_request(
        db, request, action=f"act_{kind}_moderated", user_id=admin.id,
        resource=f"act_{kind}", resource_id=str(row.id),
        details={"from": previous, "to": body.status, "reason": body.reason},
    )
    db.refresh(row)
    return _admin_circle(row, db) if kind == "circle" else _admin_activity(row, db)


@router.patch("/admin/circles/{circle_id}")
def moderate_circle(circle_id: int, body: ModerationDecision, request: Request, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    row = db.get(ActionCircle, circle_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Circle not found")
    return _moderate(row, body, CIRCLE_TRANSITIONS, "circle", request, admin, db)


@router.patch("/admin/activities/{activity_id}")
def moderate_activity(activity_id: int, body: ModerationDecision, request: Request, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    row = db.get(CivicActivity, activity_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return _moderate(row, body, ACTIVITY_TRANSITIONS, "activity", request, admin, db)


@router.patch("/admin/petitions/{petition_id}")
def moderate_petition(petition_id: int, body: ModerationDecision, request: Request, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    row = db.get(Petition, petition_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Petition not found")
    if body.status not in PETITION_MODERATION_TRANSITIONS.get(row.moderation_status, set()):
        raise HTTPException(status_code=409, detail=f"Cannot change petition from {row.moderation_status} to {body.status}")
    previous = row.moderation_status
    row.moderation_status = body.status
    if body.status == "published":
        _petition_event(db, row, "petition_launched")
    log_from_request(
        db, request, action="act_petition_moderated", user_id=admin.id,
        resource="act_petition", resource_id=str(row.id),
        details={"from": previous, "to": body.status, "reason": body.reason},
    )
    db.refresh(row)
    return _admin_petition(row, db)
