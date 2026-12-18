"""Durable official government events for the unified civic Feed.

Canonical Congress records publish idempotently into ``system_events``.  The
public event keys remain unchanged so all existing engagement survives the
move away from request-time projections.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
import json
import logging
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, false, func, or_
from sqlalchemy.orm import Session, joinedload

from models.auth_models import User
from models.database import Bill, MemberVote, TrackedMember, Vote, get_db
from models.social_models import (
    GovernmentFeedBookmark,
    GovernmentFeedComment,
    GovernmentFeedCommentBookmark,
    GovernmentFeedCommentReaction,
    GovernmentFeedReaction,
    SystemEvent,
    SystemEventSourceControl,
    UserFeedPreference,
)
from services.bill_ai_summary import cached_ai_summary, schedule_summary_generation
from services.government_system_events import (
    classify_bill_action,
    ensure_recent_government_events,
)
from services.jwt_auth import get_current_user, get_optional_user
from services.rbac import require_role
from utils.bill_lifecycle import bill_lifecycle_context
from utils.normalization import normalize_bill_id
from utils.vote_legislation import vote_bill_reference


router = APIRouter(prefix="/feed/government", tags=["feed"])
logger = logging.getLogger(__name__)


class FeedIssue(BaseModel):
    slug: str
    title: str


LEGISLATION_ISSUE = FeedIssue(slug="legislation", title="Legislation")

FEED_PREFERENCE_KEYS = {
    "community", "system", "legislation", "votes", "money", "forecasts", "promises", "accountability", "petitions",
    "money.donations", "money.trades", "money.lobbying", "money.contracts", "money.enforcement",
    "accountability.recalls", "accountability.sanctions", "accountability.sec_filings",
    "accountability.emissions", "accountability.fara", "accountability.regulatory_comments",
    "accountability.state_bills", "accountability.anomalies", "accountability.influence_loops",
    "accountability.insider_trades", "accountability.fda_safety",
    "accountability.cfpb_complaints", "accountability.courts",
}

LEGISLATION_EVENT_TYPES = {
    "bill_introduced", "bill_committee", "bill_passed_house", "bill_passed_senate",
    "bill_passed_congress", "bill_sent_to_president", "bill_enacted", "bill_vetoed",
    "member_sponsored",
}
GovernmentFeedType = Literal[
    "all", "legislation", "votes", "money", "forecasts", "promises", "petitions", "accountability",
    "money.donations", "money.trades", "money.lobbying", "money.contracts", "money.enforcement",
    "accountability.recalls", "accountability.sanctions", "accountability.sec_filings",
    "accountability.emissions", "accountability.fara", "accountability.regulatory_comments",
    "accountability.state_bills", "accountability.anomalies", "accountability.influence_loops",
    "accountability.insider_trades", "accountability.fda_safety",
    "accountability.cfpb_complaints", "accountability.courts",
]


PREFERENCE_EVENT_TYPES = {
    "legislation": LEGISLATION_EVENT_TYPES,
    "votes": {"roll_call_vote"},
    "money": {
        "donation_batch", "congressional_trade_batch", "lobbying_filing",
        "government_contract_award", "enforcement_action",
    },
    "forecasts": {"forecast_opened", "forecast_resolved", "forecast_movement"},
    "promises": {"promise_created", "promise_evidence_added", "promise_status_changed"},
    "petitions": {"petition_launched", "petition_milestone", "petition_updated"},
    "accountability": {
        "product_recall", "sanctions_match", "sec_filing_batch", "emissions_report",
        "fara_registration_batch", "regulatory_comment", "state_bill_update",
        "anomaly_detected", "closed_influence_loop", "major_insider_trade",
        "health_safety_alert", "consumer_complaint_spike", "major_court_event",
    },
    "money.donations": {"donation_batch"},
    "money.trades": {"congressional_trade_batch"},
    "money.lobbying": {"lobbying_filing"},
    "money.contracts": {"government_contract_award"},
    "money.enforcement": {"enforcement_action"},
    "accountability.recalls": {"product_recall"},
    "accountability.sanctions": {"sanctions_match"},
    "accountability.sec_filings": {"sec_filing_batch"},
    "accountability.emissions": {"emissions_report"},
    "accountability.fara": {"fara_registration_batch"},
    "accountability.regulatory_comments": {"regulatory_comment"},
    "accountability.state_bills": {"state_bill_update"},
    "accountability.anomalies": {"anomaly_detected"},
    "accountability.influence_loops": {"closed_influence_loop"},
    "accountability.insider_trades": {"major_insider_trade"},
    "accountability.fda_safety": {"health_safety_alert"},
    "accountability.cfpb_complaints": {"consumer_complaint_spike"},
    "accountability.courts": {"major_court_event"},
}


class FeedPreferenceResponse(BaseModel):
    hidden_types: list[str]
    community_scope: Literal["everyone", "following"]


class FeedPreferenceUpdate(BaseModel):
    hidden_types: list[str] = Field(default_factory=list, max_length=32)
    community_scope: Literal["everyone", "following"] = "everyone"


def _normalize_hidden_types(values: list[str]) -> list[str]:
    invalid = sorted(set(values) - FEED_PREFERENCE_KEYS)
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown feed preference: {invalid[0]}")
    return sorted(set(values))


def _feed_preference_payload(db: Session, user_id: int) -> dict[str, Any]:
    row = db.get(UserFeedPreference, user_id)
    if row is None:
        return {"hidden_types": [], "community_scope": "everyone"}
    try:
        hidden = json.loads(row.hidden_types_json)
    except (TypeError, ValueError):
        hidden = []
    if not isinstance(hidden, list):
        hidden = []
    return {
        "hidden_types": [value for value in hidden if value in FEED_PREFERENCE_KEYS],
        "community_scope": row.community_scope if row.community_scope in {"everyone", "following"} else "everyone",
    }


def _apply_feed_preferences(query, hidden_types: list[str]):
    hidden = set(hidden_types)
    if "system" in hidden:
        return query.filter(false())
    excluded: set[str] = set()
    for key in hidden:
        excluded.update(PREFERENCE_EVENT_TYPES.get(key, set()))
    if excluded:
        query = query.filter(SystemEvent.event_type.notin_(sorted(excluded)))
    return query



class FeedPerson(BaseModel):
    person_id: str
    display_name: str
    party: str | None = None
    state: str | None = None
    chamber: str | None = None
    photo_url: str | None = None


class FeedMoneyRecipient(FeedPerson):
    amount: float
    candidate_id: str | None = None


class FeedVoteMember(FeedPerson):
    position: str


class GovernmentFeedEvent(BaseModel):
    id: str
    event_type: Literal[
        "bill_introduced",
        "bill_committee",
        "bill_passed_house",
        "bill_passed_senate",
        "bill_passed_congress",
        "bill_sent_to_president",
        "bill_enacted",
        "bill_vetoed",
        "member_sponsored",
        "member_vote",
        "political_donation",
        "roll_call_vote",
        "donation_batch",
        "forecast_opened",
        "forecast_resolved",
        "forecast_movement",
        "promise_created",
        "promise_evidence_added",
        "promise_status_changed",
        "product_recall",
        "sanctions_match",
        "sec_filing_batch",
        "emissions_report",
        "fara_registration_batch",
        "congressional_trade_batch",
        "lobbying_filing",
        "government_contract_award",
        "enforcement_action",
        "regulatory_comment",
        "state_bill_update",
        "anomaly_detected",
        "closed_influence_loop",
        "major_insider_trade",
        "health_safety_alert",
        "consumer_complaint_spike",
        "major_court_event",
        "petition_launched",
        "petition_milestone",
        "petition_updated",
    ]
    label: str
    headline: str
    summary: str
    occurred_at: str
    importance: int
    bill_id: str | None = None
    bill_display: str | None = None
    bill_title: str | None = None
    bill_summary: str | None = None
    bill_current_status: str | None = None
    bill_next_step: str | None = None
    bill_latest_action: str | None = None
    bill_latest_action_date: str | None = None
    vote_position: str | None = None
    vote_question: str | None = None
    vote_result: str | None = None
    vote_chamber: str | None = None
    vote_congress: int | None = None
    vote_session: int | None = None
    vote_roll_number: int | None = None
    vote_yea_count: int | None = None
    vote_nay_count: int | None = None
    vote_present_count: int | None = None
    vote_not_voting_count: int | None = None
    vote_members: list[FeedVoteMember] = Field(default_factory=list)
    money_amount: float | None = None
    money_entity_name: str | None = None
    money_recipient_name: str | None = None
    money_committee_name: str | None = None
    money_cycle: str | None = None
    money_recipient_count: int | None = None
    money_recipients: list[FeedMoneyRecipient] = Field(default_factory=list)
    forecast_market_id: int | None = None
    forecast_external_id: int | None = None
    forecast_market_type: str | None = None
    forecast_provider: str | None = None
    forecast_status: str | None = None
    forecast_question: str | None = None
    forecast_options: list[dict[str, Any]] = Field(default_factory=list)
    forecast_closes_at: str | None = None
    forecast_resolves_at: str | None = None
    forecast_resolved_option: str | None = None
    forecast_resolution_criteria: str | None = None
    forecast_resolution_reason: str | None = None
    forecast_path: str | None = None
    promise_id: int | None = None
    promise_person_id: str | None = None
    promise_title: str | None = None
    promise_count: int | None = None
    promise_items: list[dict[str, Any]] = Field(default_factory=list)
    promise_status: str | None = None
    promise_action_record: dict[str, Any] | None = None
    promise_previous_status: str | None = None
    promise_progress: int | None = None
    promise_evidence_title: str | None = None
    promise_evidence_status: str | None = None
    promise_path: str | None = None
    recall_agency: str | None = None
    recall_number: str | None = None
    recall_classification: str | None = None
    recall_status: str | None = None
    recall_component: str | None = None
    recall_product: str | None = None
    recall_reason: str | None = None
    recall_consequence: str | None = None
    recall_remedy: str | None = None
    sanction_authority: str | None = None
    sanction_status: str | None = None
    sanction_programs: str | None = None
    sanction_record_name: str | None = None
    sanction_checked_at: str | None = None
    sec_filing_date: str | None = None
    sec_filing_count: int | None = None
    sec_form_types: list[str] = Field(default_factory=list)
    sec_filings: list[dict[str, Any]] = Field(default_factory=list)
    emission_reporting_year: int | None = None
    emission_total_co2e: float | None = None
    emission_previous_year: int | None = None
    emission_previous_total_co2e: float | None = None
    emission_yoy_change: float | None = None
    emission_yoy_change_pct: float | None = None
    emission_direction: str | None = None
    emission_facility_count: int | None = None
    emission_facilities: list[dict[str, Any]] = Field(default_factory=list)
    fara_registration_number: str | None = None
    fara_registration_date: str | None = None
    fara_registrant_name: str | None = None
    fara_foreign_principal_count: int | None = None
    fara_foreign_principals: list[dict[str, Any]] = Field(default_factory=list)
    fara_country_count: int | None = None
    fara_agent_count: int | None = None
    influence_entity_name: str | None = None
    influence_path: str | None = None
    influence_amount: float | None = None
    influence_period: str | None = None
    influence_record_count: int | None = None
    influence_records: list[dict[str, Any]] = Field(default_factory=list)
    influence_type: str | None = None
    influence_agency: str | None = None
    influence_disclaimer: str | None = None
    accountability_entity_name: str | None = None
    accountability_path: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    person: FeedPerson | None = None
    issue: FeedIssue | None = None
    source_label: str = "Congress.gov"
    source_url: str
    like_count: int = 0
    dislike_count: int = 0
    comment_count: int = 0
    liked: bool = False
    disliked: bool = False
    saved: bool = False


class GovernmentFeedResponse(BaseModel):
    items: list[GovernmentFeedEvent]
    next_offset: int | None
    has_more: bool


class AdminSystemEvent(BaseModel):
    id: str
    event_type: str
    label: str
    headline: str
    summary: str
    occurred_at: str
    issue: FeedIssue | None = None
    bill_id: str | None = None
    person: FeedPerson | None = None
    source_type: str
    source_record_id: str
    source_label: str
    source_url: str
    publish_state: Literal["pending", "published", "suppressed"]
    suppression_reason: str | None = None
    backfill_status: Literal["live", "backfilled", "pending", "failed"]
    published_at: str | None = None
    first_seen_at: str
    last_seen_at: str
    updated_at: str


class BackfillSummary(BaseModel):
    total: int
    live: int = 0
    backfilled: int = 0
    pending: int = 0
    failed: int = 0


class AdminSystemEventSource(BaseModel):
    source_type: str
    source_label: str
    total: int
    published: int
    suppressed: int
    pending: int
    failed: int
    last_seen_at: str | None = None
    hours_since_seen: float | None = None
    health: Literal["healthy", "delayed", "stale", "attention", "paused"]
    is_paused: bool
    daily_publish_cap: int | None = None
    control_updated_at: str | None = None


class AdminSystemEventResponse(BaseModel):
    items: list[AdminSystemEvent]
    total: int
    next_offset: int | None
    has_more: bool
    backfill: BackfillSummary
    sources: list[AdminSystemEventSource]


class AdminSystemEventSourceUpdate(BaseModel):
    is_paused: bool = False
    daily_publish_cap: int | None = Field(default=None, ge=1, le=1000)


class EngagementRequest(BaseModel):
    active: bool


class EngagementResponse(BaseModel):
    like_count: int
    dislike_count: int
    comment_count: int
    liked: bool
    disliked: bool
    saved: bool


class GovernmentFeedCommentCreate(BaseModel):
    body: str


class GovernmentFeedCommentAuthor(BaseModel):
    display_name: str


class GovernmentFeedCommentItem(BaseModel):
    id: int
    body: str
    created_at: datetime
    author: GovernmentFeedCommentAuthor
    reactions: dict[str, int]
    viewer_reactions: list[Literal["like", "disagree"]]
    viewer_bookmarked: bool


_BILL_TYPE_LABELS = {
    "hr": "H.R.",
    "s": "S.",
    "hjres": "H.J.Res.",
    "sjres": "S.J.Res.",
    "hconres": "H.Con.Res.",
    "sconres": "S.Con.Res.",
    "hres": "H.Res.",
    "sres": "S.Res.",
}


def _bill_display(bill_type: str, bill_number: int) -> str:
    normalized = (bill_type or "").lower().replace(".", "").replace(" ", "")
    return f"{_BILL_TYPE_LABELS.get(normalized, normalized.upper())} {bill_number}"


def _iso(value: datetime | date) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return datetime.combine(value, time.min, tzinfo=timezone.utc).isoformat()


def _feed_bill_summary(bill: Bill) -> str | None:
    """Return the best already-grounded summary available for feed cards."""
    if bill.summary_text and bill.summary_text.strip():
        return bill.summary_text.strip()
    return cached_ai_summary(bill)


def _engagement(db: Session, event_id: str, user: User | None) -> dict[str, Any]:
    counts = {"like": 0, "disagree": 0}
    for reaction, count in (
        db.query(GovernmentFeedReaction.reaction, func.count(GovernmentFeedReaction.id))
        .filter(GovernmentFeedReaction.event_id == event_id)
        .group_by(GovernmentFeedReaction.reaction)
        .all()
    ):
        counts[reaction] = count
    viewer = set()
    saved = False
    if user is not None:
        viewer = {
            value for value, in db.query(GovernmentFeedReaction.reaction).filter_by(
                user_id=user.id, event_id=event_id
            ).all()
        }
        saved = db.query(GovernmentFeedBookmark.id).filter_by(user_id=user.id, event_id=event_id).first() is not None
    comment_count = db.query(func.count(GovernmentFeedComment.id)).filter_by(event_id=event_id).scalar() or 0
    return {
        "like_count": counts["like"],
        "dislike_count": counts["disagree"],
        "comment_count": comment_count,
        "liked": "like" in viewer,
        "disliked": "disagree" in viewer,
        "saved": saved,
    }


def _comment_engagement(db: Session, comment_id: int, user: User | None) -> dict[str, Any]:
    counts = {"like": 0, "disagree": 0}
    for reaction, count in (
        db.query(GovernmentFeedCommentReaction.reaction, func.count(GovernmentFeedCommentReaction.id))
        .filter(GovernmentFeedCommentReaction.comment_id == comment_id)
        .group_by(GovernmentFeedCommentReaction.reaction)
        .all()
    ):
        counts[reaction] = count
    viewer_reactions: list[str] = []
    viewer_bookmarked = False
    if user is not None:
        viewer_reactions = [value for value, in db.query(GovernmentFeedCommentReaction.reaction).filter_by(
            user_id=user.id, comment_id=comment_id
        ).order_by(GovernmentFeedCommentReaction.reaction.asc()).all()]
        viewer_bookmarked = db.query(GovernmentFeedCommentBookmark.id).filter_by(
            user_id=user.id, comment_id=comment_id
        ).first() is not None
    return {"reactions": counts, "viewer_reactions": viewer_reactions, "viewer_bookmarked": viewer_bookmarked}


def _validate_event_id(event_id: str) -> None:
    prefix, separator, value = event_id.partition(":")
    numeric_event = prefix in {"bill-action", "member-action", "member-vote"} and (value.isdigit() or re.fullmatch(r"[0-9a-f]{64}", value) is not None)
    donation_event = prefix in {"donation", "donation-batch"} and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    roll_call_event = prefix == "roll-call" and re.fullmatch(r"\d+:\d+:(?:house|senate|congress):\d+", value) is not None
    recall_event = prefix == "recall" and re.fullmatch(r"(?:fda|nhtsa):[0-9a-f]{64}", value) is not None
    sanction_event = prefix == "sanction" and re.fullmatch(r"[a-z0-9_-]+:[a-zA-Z0-9_-]+:[0-9a-f]{64}", value) is not None
    sec_event = prefix == "sec-filings" and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    emissions_event = prefix == "emissions" and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    fara_event = prefix == "fara" and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    phase3_event = prefix in {"trade-batch", "lobbying", "contract", "enforcement"} and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    phase5_event = prefix in {"reg-comment", "state-bill", "anomaly", "closed-loop"} and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    phase7_event = prefix in {"insider-trade", "health-alert", "complaint-spike", "court-event"} and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    petition_event = prefix == "petition" and re.fullmatch(
        r"\d+:(?:petition_launched|petition_updated|petition_milestone:(?:25|50|75|100))",
        value,
    ) is not None
    forecast_event = (
        prefix in {"forecast-opened", "external-forecast"}
        and re.fullmatch(r"(?:[0-9a-f]{24}|[0-9a-f]{64})", value) is not None
    ) or (
        prefix == "forecast-result"
        and re.fullmatch(r"(?:[0-9a-f]{24}|[0-9a-f]{64}):[0-9a-f]{12}", value) is not None
    ) or (
        prefix == "forecast-move"
        and re.fullmatch(r"(?:[0-9a-f]{24}|[0-9a-f]{64}):[0-9a-f]{16}", value) is not None
    )
    promise_event = (
        prefix == "promise-batch"
        and re.fullmatch(r"(?:[0-9a-f]{24}|[0-9a-f]{64}):\d{8}", value) is not None
    ) or (
        prefix == "promise-evidence"
        and re.fullmatch(
            r"(?:[0-9a-f]{24}|[0-9a-f]{64}):(?:[0-9a-f]{24}|[0-9a-f]{64})",
            value,
        ) is not None
    ) or (
        prefix == "promise-status"
        and re.fullmatch(r"(?:[0-9a-f]{24}|[0-9a-f]{64}):[0-9a-f]{12}", value) is not None
    )
    if separator != ":" or not (
        numeric_event or donation_event or roll_call_event or recall_event or sanction_event
        or sec_event or emissions_event or fara_event or phase3_event or phase5_event
        or phase7_event or petition_event or forecast_event or promise_event
    ):
        raise HTTPException(status_code=404, detail="Official feed event not found")


def _person(member: TrackedMember) -> FeedPerson:
    return FeedPerson(
        person_id=member.person_id,
        display_name=member.display_name,
        party=member.party,
        state=member.state,
        chamber=member.chamber,
        photo_url=member.photo_url,
    )


def _system_event_payload(row: SystemEvent) -> dict[str, Any]:
    try:
        payload = json.loads(row.payload_json)
    except (TypeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    payload.update({
        "id": row.event_key,
        "event_type": row.event_type,
        "occurred_at": _iso(row.occurred_at),
        "importance": row.importance,
        "bill_id": row.bill_id,
        "source_label": row.source_label,
        "source_url": row.source_url,
    })
    payload.setdefault("label", row.event_type.replace("_", " ").title())
    payload.setdefault("headline", row.event_key)
    payload.setdefault("summary", "Official source-backed update.")
    if not payload.get("issue"):
        issue_slug = (row.issue_slug or "").strip() or LEGISLATION_ISSUE.slug
        payload["issue"] = {
            "slug": issue_slug,
            "title": issue_slug.replace("-", " ").title(),
        }
    return payload


def _hydrate_published_events(
    db: Session,
    rows: list[SystemEvent],
    user: User | None,
) -> list[dict[str, Any]]:
    items = [_system_event_payload(row) for row in rows]

    # Cross-phase representative-action contract: person_id on the durable
    # event is sufficient to expose Follow and Contact office on its card.
    # Publishers should still include the person snapshot, but future phases
    # cannot accidentally omit the actions just because that payload field is
    # missing or predates the shared card invariant.
    missing_person_ids = {
        row.person_id
        for row, item in zip(rows, items)
        if row.person_id and not item.get("person")
    }
    if missing_person_ids:
        members = {
            member.person_id: _person(member).model_dump()
            for member in db.query(TrackedMember).filter(TrackedMember.person_id.in_(missing_person_ids)).all()
        }
        for row, item in zip(rows, items):
            if row.person_id and not item.get("person") and row.person_id in members:
                item["person"] = members[row.person_id]

    # Durable events intentionally keep their public IDs, even when an older
    # payload predates richer vote-card fields. Hydrate vote facts in one
    # canonical batch so old posts immediately gain the same official context
    # as newly published posts without changing engagement IDs.
    vote_items = {
        int(row.source_record_id): item
        for row, item in zip(rows, items)
        if row.source_type == "member_vote" and str(row.source_record_id).isdigit()
    }
    if vote_items:
        vote_rows = (
            db.query(MemberVote, Vote)
            .join(Vote, Vote.id == MemberVote.vote_id)
            .filter(MemberVote.id.in_(tuple(vote_items)))
            .all()
        )
        for member_vote, vote in vote_rows:
            item = vote_items[member_vote.id]
            item.update({
                "vote_position": member_vote.position,
                "vote_question": vote.question,
                "vote_result": vote.result,
                "vote_chamber": vote.chamber,
                "vote_congress": vote.congress,
                "vote_session": vote.vote_session,
                "vote_roll_number": vote.roll_number,
                "vote_yea_count": vote.yea_count,
                "vote_nay_count": vote.nay_count,
                "vote_present_count": vote.present_count,
                "vote_not_voting_count": vote.not_voting_count,
            })
            reference = vote_bill_reference(vote)
            if reference:
                congress, bill_type, number = reference
                bill_id = normalize_bill_id(congress, bill_type, number)
                display = _bill_display(bill_type, number)
                item["bill_id"] = bill_id
                item["bill_display"] = display
                person_name = (item.get("person") or {}).get("display_name")
                if person_name:
                    item["headline"] = f"{person_name} voted {member_vote.position} on {display}"

    # Older aggregate roll-call events may predate persisted bill references.
    # Reconnect them from their stable Congress/session/chamber/roll identity so
    # the existing bill-summary hydration below works without changing the
    # event ID or losing engagement.
    for row, item in zip(rows, items):
        if row.source_type != "roll_call_vote":
            continue
        match = re.fullmatch(
            r"(\d+):(\d+):(house|senate|congress):(\d+)",
            str(row.source_record_id or ""),
        )
        if match is None:
            continue
        congress, session, chamber, roll_number = match.groups()
        vote_query = db.query(Vote).filter(
            Vote.congress == int(congress),
            Vote.chamber == chamber,
            Vote.roll_number == int(roll_number),
        )
        vote_query = vote_query.filter(
            or_(Vote.vote_session == 0, Vote.vote_session.is_(None))
            if int(session) == 0
            else Vote.vote_session == int(session)
        )
        vote = vote_query.first()
        if vote is None:
            continue
        item.update({
            "vote_question": vote.question,
            "vote_result": vote.result,
            "vote_chamber": vote.chamber,
            "vote_congress": vote.congress,
            "vote_session": vote.vote_session,
            "vote_roll_number": vote.roll_number,
            "vote_yea_count": vote.yea_count,
            "vote_nay_count": vote.nay_count,
            "vote_present_count": vote.present_count,
            "vote_not_voting_count": vote.not_voting_count,
        })
        reference = vote_bill_reference(vote)
        if reference:
            bill_congress, bill_type, number = reference
            bill_id = normalize_bill_id(bill_congress, bill_type, number)
            display = _bill_display(bill_type, number)
            item["bill_id"] = bill_id
            item["bill_display"] = display
            chamber_label = (vote.chamber or "Congress").capitalize()
            item["headline"] = f"{chamber_label} roll call on {display}: {vote.result or 'result recorded'}"

    bill_ids = {item["bill_id"] for item in items if item.get("bill_id")}
    bills = {
        bill.bill_id: bill
        for bill in db.query(Bill).filter(Bill.bill_id.in_(tuple(bill_ids))).all()
    } if bill_ids else {}
    scheduled_summaries = 0
    for item in items:
        bill = bills.get(item.get("bill_id"))
        if bill is not None:
            item["bill_title"] = bill.title
            item["bill_summary"] = _feed_bill_summary(bill)
            current_status, next_step = bill_lifecycle_context(bill.status_bucket, bill.bill_type)
            item["bill_current_status"] = current_status
            item["bill_next_step"] = next_step
            item["bill_latest_action"] = bill.latest_action_text
            item["bill_latest_action_date"] = _iso(bill.latest_action_date) if bill.latest_action_date else None
            if not item.get("bill_summary") and scheduled_summaries < 2:
                if schedule_summary_generation(bill.bill_id):
                    scheduled_summaries += 1
        item.update(_engagement(db, item["id"], user))
    return items


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _admin_source_health(db: Session) -> list[dict[str, Any]]:
    controls = {
        row.source_type: row
        for row in db.query(SystemEventSourceControl).all()
    }
    aggregates = (
        db.query(
            SystemEvent.source_type,
            func.max(SystemEvent.source_label),
            func.count(SystemEvent.id),
            func.sum(case((SystemEvent.publish_state == "published", 1), else_=0)),
            func.sum(case((SystemEvent.publish_state == "suppressed", 1), else_=0)),
            func.sum(case((SystemEvent.publish_state == "pending", 1), else_=0)),
            func.sum(case((SystemEvent.backfill_status == "failed", 1), else_=0)),
            func.max(SystemEvent.last_seen_at),
        )
        .group_by(SystemEvent.source_type)
        .all()
    )
    rows = {
        source_type: {
            "source_type": source_type,
            "source_label": source_label or source_type.replace("_", " ").title(),
            "total": int(total or 0),
            "published": int(published or 0),
            "suppressed": int(suppressed or 0),
            "pending": int(pending or 0),
            "failed": int(failed or 0),
            "last_seen": _aware(last_seen),
        }
        for source_type, source_label, total, published, suppressed, pending, failed, last_seen in aggregates
    }
    for source_type, control in controls.items():
        rows.setdefault(source_type, {
            "source_type": source_type,
            "source_label": control.source_label,
            "total": 0,
            "published": 0,
            "suppressed": 0,
            "pending": 0,
            "failed": 0,
            "last_seen": None,
        })

    now = datetime.now(timezone.utc)
    result = []
    for source_type, metrics in rows.items():
        control = controls.get(source_type)
        last_seen = metrics.pop("last_seen")
        hours = round(max(0.0, (now - last_seen).total_seconds() / 3600), 1) if last_seen else None
        if control and control.is_paused:
            health = "paused"
        elif metrics["failed"]:
            health = "attention"
        elif hours is None or hours > 168:
            health = "stale"
        elif hours > 48:
            health = "delayed"
        else:
            health = "healthy"
        result.append({
            **metrics,
            "last_seen_at": _iso(last_seen) if last_seen else None,
            "hours_since_seen": hours,
            "health": health,
            "is_paused": bool(control.is_paused) if control else False,
            "daily_publish_cap": control.daily_publish_cap if control else None,
            "control_updated_at": _iso(control.updated_at) if control and control.updated_at else None,
        })
    priority = {"attention": 0, "stale": 1, "delayed": 2, "paused": 3, "healthy": 4}
    return sorted(result, key=lambda row: (priority[row["health"]], row["source_label"].lower()))


def _published_system_event_query(
    db: Session,
    *,
    user: User | None,
    issue_slug: str | None,
    feed_type: GovernmentFeedType,
    guest_hidden_types: list[str] | None = None,
):
    query = db.query(SystemEvent).filter(SystemEvent.publish_state == "published")
    if feed_type == "all":
        query = query.filter(SystemEvent.event_type.notin_(("member_vote", "political_donation")))
    else:
        event_types = PREFERENCE_EVENT_TYPES.get(feed_type, set())
        query = query.filter(SystemEvent.event_type.in_(sorted(event_types)))

    if feed_type == "all":
        if user is not None:
            query = _apply_feed_preferences(query, _feed_preference_payload(db, user.id)["hidden_types"])
        elif guest_hidden_types:
            query = _apply_feed_preferences(query, guest_hidden_types)

    if issue_slug and issue_slug != LEGISLATION_ISSUE.slug:
        query = query.filter(SystemEvent.issue_slug == issue_slug)
    return query


@router.get("/preferences", response_model=FeedPreferenceResponse)
def get_feed_preferences(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _feed_preference_payload(db, user.id)


@router.put("/preferences", response_model=FeedPreferenceResponse)
def update_feed_preferences(
    request: FeedPreferenceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    hidden = _normalize_hidden_types(request.hidden_types)
    row = db.get(UserFeedPreference, user.id)
    if row is None:
        row = UserFeedPreference(user_id=user.id)
        db.add(row)
    row.hidden_types_json = json.dumps(hidden, separators=(",", ":"))
    row.community_scope = request.community_scope
    db.commit()
    db.refresh(row)
    return _feed_preference_payload(db, user.id)


@router.get("/admin/posts", response_model=AdminSystemEventResponse)
def list_admin_system_events(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    feed_type: GovernmentFeedType = Query("all"),
    event_type: str | None = Query(None, min_length=1, max_length=80),
    source_type: str | None = Query(None, min_length=1, max_length=80),
    publish_state: Literal["pending", "published", "suppressed"] | None = Query(None),
    backfill_status: Literal["live", "backfilled", "pending", "failed"] | None = Query(None),
    q: str | None = Query(None, max_length=120),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Audit durable publication state for system-generated feed events."""

    query = db.query(SystemEvent)
    if feed_type == "votes":
        query = query.filter(SystemEvent.event_type.in_(("member_vote", "roll_call_vote")))
    elif feed_type == "legislation":
        query = query.filter(SystemEvent.event_type.notin_((
            "member_vote", "roll_call_vote", "political_donation", "donation_batch",
            "forecast_opened", "forecast_resolved", "forecast_movement",
            "promise_created", "promise_evidence_added", "promise_status_changed",
            "petition_launched", "petition_milestone", "petition_updated",
            "product_recall", "sanctions_match", "sec_filing_batch", "emissions_report", "fara_registration_batch",
            "congressional_trade_batch", "lobbying_filing", "government_contract_award", "enforcement_action",
            "regulatory_comment", "state_bill_update", "anomaly_detected", "closed_influence_loop",
        )))
    elif feed_type == "money":
        query = query.filter(SystemEvent.event_type.in_((
            "political_donation", "donation_batch", "congressional_trade_batch",
            "lobbying_filing", "government_contract_award", "enforcement_action",
        )))
    elif feed_type == "forecasts":
        query = query.filter(SystemEvent.event_type.in_(("forecast_opened", "forecast_resolved", "forecast_movement")))
    elif feed_type == "promises":
        query = query.filter(SystemEvent.event_type.in_(("promise_created", "promise_evidence_added", "promise_status_changed")))
    elif feed_type == "petitions":
        query = query.filter(SystemEvent.event_type.in_(("petition_launched", "petition_milestone", "petition_updated")))
    elif feed_type == "accountability":
        query = query.filter(SystemEvent.event_type.in_((
            "product_recall", "sanctions_match", "sec_filing_batch", "emissions_report",
            "fara_registration_batch", "regulatory_comment", "state_bill_update",
            "anomaly_detected", "closed_influence_loop", "major_insider_trade",
            "health_safety_alert", "consumer_complaint_spike", "major_court_event",
        )))
    if event_type:
        query = query.filter(SystemEvent.event_type == event_type)
    if source_type:
        query = query.filter(SystemEvent.source_type == source_type)
    if publish_state:
        query = query.filter(SystemEvent.publish_state == publish_state)
    if backfill_status:
        query = query.filter(SystemEvent.backfill_status == backfill_status)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(
            SystemEvent.event_key.ilike(pattern),
            SystemEvent.event_type.ilike(pattern),
            SystemEvent.source_type.ilike(pattern),
            SystemEvent.source_record_id.ilike(pattern),
            SystemEvent.payload_json.ilike(pattern),
        ))

    total = query.count()
    rows = query.order_by(
        SystemEvent.occurred_at.desc(),
        SystemEvent.importance.desc(),
        SystemEvent.event_key.desc(),
    ).offset(offset).limit(limit).all()
    items = []
    for row in rows:
        payload = _system_event_payload(row)
        items.append({
            "id": row.event_key,
            "event_type": row.event_type,
            "label": payload["label"],
            "headline": payload["headline"],
            "summary": payload["summary"],
            "occurred_at": _iso(row.occurred_at),
            "issue": payload.get("issue"),
            "bill_id": row.bill_id,
            "person": payload.get("person"),
            "source_type": row.source_type,
            "source_record_id": row.source_record_id,
            "source_label": row.source_label,
            "source_url": row.source_url,
            "publish_state": row.publish_state,
            "suppression_reason": row.suppression_reason,
            "backfill_status": row.backfill_status,
            "published_at": _iso(row.published_at) if row.published_at else None,
            "first_seen_at": _iso(row.first_seen_at),
            "last_seen_at": _iso(row.last_seen_at),
            "updated_at": _iso(row.updated_at),
        })

    counts = {
        status: count
        for status, count in db.query(SystemEvent.backfill_status, func.count(SystemEvent.id))
        .group_by(SystemEvent.backfill_status)
        .all()
    }
    ledger_total = sum(counts.values())
    return {
        "items": items,
        "total": total,
        "next_offset": offset + len(items) if offset + len(items) < total else None,
        "has_more": offset + len(items) < total,
        "backfill": {
            "total": ledger_total,
            "live": counts.get("live", 0),
            "backfilled": counts.get("backfilled", 0),
            "pending": counts.get("pending", 0),
            "failed": counts.get("failed", 0),
        },
        "sources": _admin_source_health(db),
    }


@router.put("/admin/sources/{source_type}", response_model=AdminSystemEventSource)
def update_admin_system_event_source(
    source_type: str,
    request: AdminSystemEventSourceUpdate,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Pause or cap new publications without removing existing public posts."""

    if re.fullmatch(r"[a-z0-9_-]{1,80}", source_type) is None:
        raise HTTPException(status_code=422, detail="Invalid system-event source type")
    latest = (
        db.query(SystemEvent)
        .filter(SystemEvent.source_type == source_type)
        .order_by(SystemEvent.last_seen_at.desc())
        .first()
    )
    row = db.get(SystemEventSourceControl, source_type)
    if row is None:
        row = SystemEventSourceControl(
            source_type=source_type,
            source_label=latest.source_label if latest else source_type.replace("_", " ").title(),
        )
        db.add(row)
    elif latest and latest.source_label:
        row.source_label = latest.source_label
    row.is_paused = request.is_paused
    row.daily_publish_cap = request.daily_publish_cap
    row.updated_by_user_id = admin.id
    db.commit()
    return next(
        item for item in _admin_source_health(db)
        if item["source_type"] == source_type
    )


@router.get("", response_model=GovernmentFeedResponse)
def list_government_feed(
    limit: int = Query(6, ge=1, le=24),
    offset: int = Query(0, ge=0),
    issue_slug: str | None = Query(None, min_length=1, max_length=100),
    feed_type: GovernmentFeedType = Query("all"),
    hidden_types: str | None = Query(None, max_length=800),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return published durable events, newest first."""
    try:
        ensure_recent_government_events(db)
    except Exception:
        # Reconciliation is best-effort on this read path.  A Congress sync may
        # temporarily own SQLite's writer lock; existing durable events must
        # remain readable while that importer finishes.
        db.rollback()
        logger.exception("Government event reconciliation deferred; serving the durable ledger")
    query = _published_system_event_query(
        db,
        user=user,
        issue_slug=issue_slug,
        feed_type=feed_type,
        guest_hidden_types=_normalize_hidden_types([value for value in (hidden_types or "").split(",") if value]) if user is None else None,
    ).order_by(
        SystemEvent.occurred_at.desc(),
        SystemEvent.importance.desc(),
        SystemEvent.event_key.desc(),
    )
    rows = query.offset(offset).limit(limit + 1).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    page = _hydrate_published_events(db, page_rows, user)
    return {
        "items": page,
        "next_offset": offset + len(page) if has_more else None,
        "has_more": has_more,
    }


@router.put("/{event_id}/reaction/{reaction}", response_model=EngagementResponse)
def set_government_feed_reaction(
    event_id: str,
    reaction: Literal["like", "disagree"],
    request: EngagementRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _validate_event_id(event_id)
    row = db.query(GovernmentFeedReaction).filter_by(user_id=user.id, event_id=event_id, reaction=reaction).first()
    if request.active and row is None:
        db.add(GovernmentFeedReaction(user_id=user.id, event_id=event_id, reaction=reaction))
        opposite = "disagree" if reaction == "like" else "like"
        db.query(GovernmentFeedReaction).filter_by(user_id=user.id, event_id=event_id, reaction=opposite).delete()
    elif not request.active and row is not None:
        db.delete(row)
    db.commit()
    return _engagement(db, event_id, user)


@router.put("/{event_id}/bookmark", response_model=EngagementResponse)
def set_government_feed_bookmark(
    event_id: str,
    request: EngagementRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _validate_event_id(event_id)
    row = db.query(GovernmentFeedBookmark).filter_by(user_id=user.id, event_id=event_id).first()
    if request.active and row is None:
        db.add(GovernmentFeedBookmark(user_id=user.id, event_id=event_id))
    elif not request.active and row is not None:
        db.delete(row)
    db.commit()
    return _engagement(db, event_id, user)


@router.get("/{event_id}/comments", response_model=list[GovernmentFeedCommentItem])
def list_government_feed_comments(
    event_id: str,
    limit: int | None = Query(None, ge=1, le=3),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    _validate_event_id(event_id)
    query = (
        db.query(GovernmentFeedComment)
        .options(joinedload(GovernmentFeedComment.author))
        .filter_by(event_id=event_id)
    )
    ordering = (GovernmentFeedComment.created_at.desc(), GovernmentFeedComment.id.desc()) if limit else (GovernmentFeedComment.created_at.asc(), GovernmentFeedComment.id.asc())
    rows = query.order_by(*ordering).limit(limit).all() if limit else query.order_by(*ordering).all()
    return [
        {
            "id": row.id,
            "body": row.body,
            "created_at": row.created_at,
            "author": {"display_name": row.author.display_name or row.author.email.split("@", 1)[0]},
            **_comment_engagement(db, row.id, user),
        }
        for row in rows
    ]


@router.post("/{event_id}/comments", response_model=GovernmentFeedCommentItem, status_code=201)
def create_government_feed_comment(
    event_id: str,
    request: GovernmentFeedCommentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _validate_event_id(event_id)
    body = request.body.strip()
    if not body or len(body) > 10000:
        raise HTTPException(status_code=422, detail="Comment must contain 1 to 10,000 characters")
    row = GovernmentFeedComment(event_id=event_id, author_id=user.id, body=body)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "body": row.body,
        "created_at": row.created_at,
        "author": {"display_name": user.display_name or user.email.split("@", 1)[0]},
        **_comment_engagement(db, row.id, user),
    }



def _comment_or_404(comment_id: int, db: Session) -> GovernmentFeedComment:
    row = db.get(GovernmentFeedComment, comment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    return row


def _government_comment_item(row: GovernmentFeedComment, db: Session, user: User | None) -> dict[str, Any]:
    return {
        "id": row.id,
        "body": row.body,
        "created_at": row.created_at,
        "author": {"display_name": row.author.display_name or row.author.email.split("@", 1)[0]},
        **_comment_engagement(db, row.id, user),
    }


@router.put("/comments/{comment_id}/reaction/{reaction}", response_model=GovernmentFeedCommentItem)
def set_government_feed_comment_reaction(
    comment_id: int,
    reaction: Literal["like", "disagree"],
    request: EngagementRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    comment = _comment_or_404(comment_id, db)
    row = db.query(GovernmentFeedCommentReaction).filter_by(
        user_id=user.id, comment_id=comment_id, reaction=reaction
    ).first()
    if request.active and row is None:
        db.add(GovernmentFeedCommentReaction(user_id=user.id, comment_id=comment_id, reaction=reaction))
        opposite = "disagree" if reaction == "like" else "like"
        db.query(GovernmentFeedCommentReaction).filter_by(
            user_id=user.id, comment_id=comment_id, reaction=opposite
        ).delete()
    elif not request.active and row is not None:
        db.delete(row)
    db.commit()
    return _government_comment_item(comment, db, user)


@router.put("/comments/{comment_id}/bookmark", response_model=GovernmentFeedCommentItem)
def set_government_feed_comment_bookmark(
    comment_id: int,
    request: EngagementRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    comment = _comment_or_404(comment_id, db)
    row = db.query(GovernmentFeedCommentBookmark).filter_by(user_id=user.id, comment_id=comment_id).first()
    if request.active and row is None:
        db.add(GovernmentFeedCommentBookmark(user_id=user.id, comment_id=comment_id))
    elif not request.active and row is not None:
        db.delete(row)
    db.commit()
    return _government_comment_item(comment, db, user)

