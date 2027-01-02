"""Durable official government events for the unified civic Feed.

Canonical Congress records publish idempotently into ``system_events``.  The
public event keys remain unchanged so all existing engagement survives the
move away from request-time projections.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from html import escape
import json
import logging
import math
import os
from pathlib import Path
import re
import textwrap
from typing import Any, Literal, get_args
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import JSON, and_, case, cast, exists, false, func, literal, or_
from sqlalchemy.orm import Session, aliased, joinedload

from models.auth_models import User
from models.database import Bill, MemberVote, TrackedMember, Vote, get_db
from models.feed_models import FeedImpression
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
from services.bill_ai_summary import cached_ai_summary
from services.government_system_events import (
    BILL_ACTION_SUMMARY_PREFIXES,
    classify_bill_action,
)
from services.government_share_cards import snapshot_card
from services.instagram_cards import render_portrait
from services.x_cards import render_landscape
from services.tiktok_cards import render_tiktok
from services.jwt_auth import get_current_user, get_optional_user
from services.rbac import require_role
from services.system_events import EVENT_DRIVEN_SOURCE_TYPES
from utils.bill_lifecycle import bill_lifecycle_context
from utils.normalization import normalize_bill_id
from utils.site_identity import PUBLIC_APP_MARK, PUBLIC_APP_NAME
from utils.vote_legislation import vote_bill_reference
from routers.og import _svg_to_png


router = APIRouter(prefix="/feed/government", tags=["feed"])
logger = logging.getLogger(__name__)
PUBLIC_WEB_ORIGIN = os.getenv("WTP_PUBLIC_WEB_ORIGIN", "https://wethepeople.place").rstrip("/")
PUBLIC_API_ORIGIN = os.getenv("WTP_PUBLIC_API_URL", "https://api.wethepeople.place").rstrip("/")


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
    published_at: str | None = None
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
    petition_id: int | None = None
    petition_path: str | None = None
    petition_status: str | None = None
    petition_signature_count: int | None = None
    petition_signature_goal: int | None = None
    petition_target_name: str | None = None
    petition_scope: str | None = None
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
    ranking_token: str | None = None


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
    last_event_seen_at: str | None = None
    last_reconciled_at: str | None = None
    hours_since_seen: float | None = None
    health: Literal["healthy", "delayed", "stale", "attention", "paused", "event_driven"]
    monitoring_mode: Literal["scheduled", "event_driven"]
    is_paused: bool
    daily_publish_cap: int | None = None
    control_updated_at: str | None = None
    suppression_reasons: dict[str, int] = Field(default_factory=dict)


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
    return _engagement_map(db, [event_id], user)[event_id]


def _engagement_map(db: Session, event_ids: list[str], user: User | None) -> dict[str, dict[str, Any]]:
    """Load card engagement in a bounded number of queries per page."""
    unique_ids = list(dict.fromkeys(event_ids))
    result = {
        event_id: {
            "like_count": 0,
            "dislike_count": 0,
            "comment_count": 0,
            "liked": False,
            "disliked": False,
            "saved": False,
        }
        for event_id in unique_ids
    }
    if not unique_ids:
        return result
    for event_id, reaction, count in (
        db.query(
            GovernmentFeedReaction.event_id,
            GovernmentFeedReaction.reaction,
            func.count(GovernmentFeedReaction.id),
        )
        .filter(GovernmentFeedReaction.event_id.in_(unique_ids))
        .group_by(GovernmentFeedReaction.event_id, GovernmentFeedReaction.reaction)
        .all()
    ):
        result[event_id]["like_count" if reaction == "like" else "dislike_count"] = count
    for event_id, count in (
        db.query(GovernmentFeedComment.event_id, func.count(GovernmentFeedComment.id))
        .filter(GovernmentFeedComment.event_id.in_(unique_ids))
        .group_by(GovernmentFeedComment.event_id)
        .all()
    ):
        result[event_id]["comment_count"] = count
    if user is not None:
        for event_id, reaction in db.query(
            GovernmentFeedReaction.event_id,
            GovernmentFeedReaction.reaction,
        ).filter(
            GovernmentFeedReaction.user_id == user.id,
            GovernmentFeedReaction.event_id.in_(unique_ids),
        ).all():
            result[event_id]["liked" if reaction == "like" else "disliked"] = True
        for event_id, in db.query(GovernmentFeedBookmark.event_id).filter(
            GovernmentFeedBookmark.user_id == user.id,
            GovernmentFeedBookmark.event_id.in_(unique_ids),
        ).all():
            result[event_id]["saved"] = True
    return result


def _comment_engagement_map(
    db: Session,
    comment_ids: list[int],
    user: User | None,
) -> dict[int, dict[str, Any]]:
    unique_ids = list(dict.fromkeys(comment_ids))
    result = {
        comment_id: {
            "reactions": {"like": 0, "disagree": 0},
            "viewer_reactions": [],
            "viewer_bookmarked": False,
        }
        for comment_id in unique_ids
    }
    if not unique_ids:
        return result
    for comment_id, reaction, count in db.query(
        GovernmentFeedCommentReaction.comment_id,
        GovernmentFeedCommentReaction.reaction,
        func.count(GovernmentFeedCommentReaction.id),
    ).filter(
        GovernmentFeedCommentReaction.comment_id.in_(unique_ids)
    ).group_by(
        GovernmentFeedCommentReaction.comment_id,
        GovernmentFeedCommentReaction.reaction,
    ).all():
        result[comment_id]["reactions"][reaction] = count
    if user is not None:
        for comment_id, reaction in db.query(
            GovernmentFeedCommentReaction.comment_id,
            GovernmentFeedCommentReaction.reaction,
        ).filter(
            GovernmentFeedCommentReaction.user_id == user.id,
            GovernmentFeedCommentReaction.comment_id.in_(unique_ids),
        ).order_by(
            GovernmentFeedCommentReaction.comment_id.asc(),
            GovernmentFeedCommentReaction.reaction.asc(),
        ).all():
            result[comment_id]["viewer_reactions"].append(reaction)
        for comment_id, in db.query(GovernmentFeedCommentBookmark.comment_id).filter(
            GovernmentFeedCommentBookmark.user_id == user.id,
            GovernmentFeedCommentBookmark.comment_id.in_(unique_ids),
        ).all():
            result[comment_id]["viewer_bookmarked"] = True
    return result


def _comment_engagement(db: Session, comment_id: int, user: User | None) -> dict[str, Any]:
    return _comment_engagement_map(db, [comment_id], user)[comment_id]


def _validate_event_id(event_id: str) -> None:
    prefix, separator, value = event_id.partition(":")
    numeric_event = prefix in {"bill-action", "member-action", "member-vote"} and (value.isdigit() or re.fullmatch(r"[0-9a-f]{64}", value) is not None)
    donation_event = prefix in {"donation", "donation-batch"} and re.fullmatch(r"[0-9a-f]{64}", value) is not None
    roll_call_event = prefix == "roll-call" and re.fullmatch(r"\d+:\d+:(?:house|senate|congress):\d+", value) is not None
    # Recall event keys retain the importer's 32- or 64-character dedupe hash.
    recall_event = prefix == "recall" and re.fullmatch(r"(?:fda|nhtsa):(?:[0-9a-f]{32}){1,2}", value) is not None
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


_NEWHOUSE_REPORT = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20034998.pdf"


def _newhouse_records() -> list[dict[str, str]]:
    # Verified against House PTR 20034998, pages 1–4. The imported rows
    # omitted transactions, including multi-line asset names.
    groups = {
        "purchase": "ACN AMCR APH ANET COST DUK FIS FE HON MU MS UBER",
        "sale": "ADBE FMC INTU HSY TMO UPS UNH",
        "sale_partial": "AMD GOOGL AMAT CSX DE LLY FTNT HONAV MGA MPC NVDA PANW",
    }
    names = {
        "ACN": "Accenture", "AMCR": "Amcor", "APH": "Amphenol", "ANET": "Arista Networks",
        "COST": "Costco Wholesale", "DUK": "Duke Energy", "FIS": "Fidelity National Information Services",
        "FE": "FirstEnergy", "HON": "Honeywell International", "MU": "Micron Technology",
        "MS": "Morgan Stanley", "UBER": "Uber Technologies", "ADBE": "Adobe", "FMC": "FMC",
        "INTU": "Intuit", "HSY": "Hershey", "TMO": "Thermo Fisher Scientific",
        "UPS": "United Parcel Service", "UNH": "UnitedHealth Group", "AMD": "Advanced Micro Devices",
        "GOOGL": "Alphabet", "AMAT": "Applied Materials", "CSX": "CSX", "DE": "Deere & Company",
        "LLY": "Eli Lilly", "FTNT": "Fortinet", "HONAV": "Honeywell Aerospace", "MGA": "Magna International",
        "MPC": "Marathon Petroleum", "NVDA": "Nvidia", "PANW": "Palo Alto Networks",
    }
    return sorted([
        dict(asset=names[ticker], ticker=ticker, transaction_type=kind, owner="Spouse",
             transaction_date="2026-07-10", reporting_gap="7 Days",
             amount_range="$1,001 - $15,000", source_url=_NEWHOUSE_REPORT)
        for kind, tickers in groups.items() for ticker in tickers.split()
    ], key=lambda row: row["ticker"])


_FLEETCOR_NOTICE = (
    "https://www.federalregister.gov/documents/2026/09/22/2026-19289/"
    "fleetcor-technologies-analysis-of-proposed-consent-order-to-aid-public-comment"
)
_FLEETCOR_ORDER = (
    "https://www.ftc.gov/news-events/news/press-releases/2026/12/"
    "ftc-gives-final-approval-order-requiring-fleetcor-pay-100-million-charging-unauthorized-fees"
)
_FLEETCOR_DETAIL = (
    "The FTC alleged that FleetCor charged businesses fuel card fees they "
    "never agreed to pay. Most customers were small businesses."
)


def _is_ethilon_notice(payload: dict[str, Any]) -> bool:
    return (payload.get("recall_agency") == "FDA"
            and payload.get("recall_number") == "Z-0284-2027"
            and payload.get("recall_product") == "ETHILON Nylon Suture, Product Code 697G")


_KIM_COMMITTEE_EVENT = "closed-loop:32e1299afcee4ad6ca25070c26b937e02a75ff0ee17e07edf2b469d8a08c8e6f"
_OMNIPAQUE_EVENT = "health-alert:15125e18608be3cf9211973455c07e31112e4780638ed47113fd5f8c505bb05b"
_OMNIPAQUE_SOURCE = (
    "https://api.fda.gov/drug/event.json?search=receivedate:20260916+AND+serious:1"
    "+AND+patient.drug.medicinalproduct:%22OMNIPAQUE%22&limit=10"
)
_FDA_DETAIL = ("Reports may be incomplete or duplicated. They cannot establish whether "
               "{drug} caused the reported events or how often those events occur.")


_LAWLER_STATUS_EVENT = "promise-status:a87a8ccaf487281de23c95e1:2c754eaabf46"
_NUNN_BATCH_EVENT = "promise-batch:c528f3bf89754c9224b87ceb:20261215"
_MURPHY_EVIDENCE_EVENT = "promise-evidence:79234cf4cd2e77d5c6b5307c:5ae278cfec0bd64e982d75ab"
_PROMISE_EVENTS = PREFERENCE_EVENT_TYPES["promises"]
_STEIL_SPONSORSHIP_EVENT = "member-action:7755e026461b2d89b31fbc5309cfcb10d5b321d26c18b77bf789fe8f77a5f3ac"
_BATTERY_LAW_EVENT = "bill-action:1349183a9053ccc333d35752c6fa24dca021dd482bd8a481fbfd57136d16b7ac"
_DENTAL_PRESENTATION_EVENT = "bill-action:f445c2c987450e394c15a12697f70c4807dc7d97680b037b3bbb1d59e903a86c"
_RAILCAR_PASSAGE_EVENT = "bill-action:fe416f5625da7f467436f15ebd71c383fad3de68a25ecf37aaeb5d6e81f0c676"
_HOUSE_FARM_EVENT = "bill-action:fcede5593c66aadeb4cfddbd74f55b96d34ac0f9432d880d8403afe5df583011"
_SENATE_RX_EVENT = "bill-action:e2aff9e7a1b74985ad1f983f444841ef443fcad09f21293dde18b4a212ac3fe0"
_GROUND_STOP_EVENT = "bill-action:da2bcb625e2611a3dd7d429971e39777759d5ac6825fb52eba347e49322b1a48"
_CREATE_AI_REFERRAL_EVENT = "bill-action:309c32e64b0608bca7f222998573c3b3a0fd1ae13389fb9adfcb873f0d15a063"
_PASSAGE_EVENTS = {"bill_passed_congress", "bill_passed_house", "bill_passed_senate"}


def _committee_referral_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    if (payload.get("id") != _CREATE_AI_REFERRAL_EVENT or payload.get("bill_id") != "hr2385-119"
            or payload.get("event_type") != "bill_committee"):
        return None
    return dict(
        title="CREATE AI Act goes to Senate Commerce Committee",
        issue="Committee referral", period="Dec 15, 2026",
        amount="H.R. 2385", first_label="Passed the House",
        second="NSF review", second_label="Pilot must first be judged successful",
        heading="What would the program offer?",
        detail="The National Science Foundation would give U.S. researchers and educators "
               "access to shared computing power, datasets, software and learning materials.",
        agency="GovInfo · Senate referral", filing="U.S. Senate · 119th Congress", footer="Read the bill",
    )


def _introduction_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # Section 2(a) covers nationwide orders. Regional orders have a separate schedule.
    if (payload.get("id") != _GROUND_STOP_EVENT or payload.get("bill_id") != "hr11617-119"
            or payload.get("event_type") != "bill_introduced"):
        return None
    return dict(
        title="House bill would require FAA ground stop briefings",
        issue="Bill introduced", period="Dec 24, 2026",
        amount="2 hours", first_label="Minimum nationwide ground stop",
        second="7 days", second_label="Briefing deadline after the stop ends",
        heading="What would the FAA have to explain?",
        detail="The FAA would brief Congress on how the halt in departures affected flights "
               "and any early findings on the cause. Weather-related stops would be excluded.",
        agency="GovInfo · H.R. 11617, Section 2", filing="U.S. House · 119th Congress", footer="Read the bill",
    )


def _passage_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # Preserve the passage event even when the bill's latest action changes.
    if (payload.get("id") == _SENATE_RX_EVENT and payload.get("bill_id") == "s527-119"
            and payload.get("event_type") == "bill_passed_senate"):
        return dict(
            title="Senate passes bill to study prescription drug prices",
            issue="Passed the Senate", period="Dec 18, 2026",
            amount="180 days", first_label="Interim report after enactment",
            second="1 year", second_label="Full report after enactment",
            heading="What would the FTC investigate?",
            detail="The FTC would examine whether pharmacy benefit managers steer patients "
                   "to pharmacies they own or favor higher-priced drugs in coverage plans.",
            agency="GovInfo · S. 527, Section 3", filing="Unanimous consent · 119th Congress", footer="Read the bill",
        )
    if (payload.get("id") == _HOUSE_FARM_EVENT and payload.get("bill_id") == "hr11270-119"
            and payload.get("event_type") == "bill_passed_house"):
        # Clerk roll call 355 and the House-engrossed text, not the later Senate vote.
        return dict(
            title="House passes farm bill with conservation grants", issue="Passed the House", period="Dec 11, 2026",
            amount="376–43", first_label="House vote · 12 did not vote",
            second="H.R. 11270", second_label="2026 farm bill",
            heading="What would the grants support?",
            detail="From fiscal year 2027 through 2031, eligible states and tribes could use "
                   "grants to improve soil health and wildlife habitat on farmland.",
            source_label="Sources", agency="House Clerk and GovInfo", filing="Roll call 355 · 119th Congress",
            footer="Read the bill",
        )
    if (payload.get("id") != _RAILCAR_PASSAGE_EVENT or payload.get("bill_id") != "s71-119"
            or payload.get("event_type") != "bill_passed_congress"):
        return None
    return dict(
        title="Congress passes bill for baby changing tables on trains",
        issue="Passed Congress", period="Dec 21, 2026",
        amount="S. 71", first_label="Baby Changing on Board Act",
        second="At least one", second_label="Restroom with a table per covered car",
        heading="Which trains would be covered?",
        detail="The bill would apply to new Amtrak and other eligible intercity railcars with "
               "public restrooms. Accessible public restrooms would need a table, too.",
        agency="Congressional Record · H8117", filing="House voice vote · 119th Congress", footer="Read the bill",
    )


def _presentation_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # Section 2 of the enrolled bill authorizes appropriations for FY 2027–2031.
    if (payload.get("id") != _DENTAL_PRESENTATION_EVENT or payload.get("bill_id") != "hr2001-119"
            or payload.get("event_type") != "bill_sent_to_president"):
        return None
    return dict(
        title="Congress sends dental workforce bill to the president",
        issue="Sent to the president", period="Dec 23, 2026",
        amount="H.R. 2001", first_label="Action for Dental Health Act",
        second="$15 million", second_label="Per year for fiscal years 2027–2031",
        heading="What would the bill do?",
        detail="It would renew a grant program to help states expand dental care in areas with "
               "too few providers. Congress approves funding separately.",
        agency="GovInfo · Enrolled bill", filing="Section 2 · 119th Congress", footer="Read the bill",
    )


def _enactment_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # Public Law 119-156 § 2(a) sets the agency's rulemaking deadline.
    if (payload.get("id") != _BATTERY_LAW_EVENT or payload.get("event_type") != "bill_enacted"
            or payload.get("bill_id") != "hr973-119"):
        return None
    return dict(
        title="New law requires e-bike battery safety standards", issue="Signed into law", period="Dec 9, 2026",
        amount="H.R. 973", first_label="Public Law 119-156",
        second="180 days", second_label="Agency deadline after enactment",
        heading="What must the agency do?",
        detail="The Consumer Product Safety Commission must adopt three safety standards "
               "for lithium-ion batteries and electrical systems in e-bikes and e-scooters.",
        agency="GovInfo · Public Law 119-156", filing="Section 2 · 119th Congress", footer="Read the law",
    )


def _sponsorship_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # The notice period is specific to H.R. 11142 as introduced (section 2).
    person = payload.get("person")
    if (payload.get("id") != _STEIL_SPONSORSHIP_EVENT or payload.get("event_type") != "member_sponsored"
            or payload.get("bill_id") != "hr11142-119" or not isinstance(person, dict)
            or person.get("person_id") != "bryan_steil"):
        return None
    return dict(
        title="Rep. Bryan Steil introduces stock trading bill", issue="Bill sponsorship", period="Nov 24, 2026",
        amount="H.R. 11142", first_label="Stop Insider Trading Act",
        second="7–14 days", second_label="Proposed notice before a covered sale",
        heading="What would the bill change?",
        detail="It would generally bar members of Congress, their spouses and dependent "
               "children from buying individual stocks and require public notice before sales.",
        agency="GovInfo · Bill as introduced", filing="U.S. House · 119th Congress", footer="Read the bill",
    )


def _petition_launch_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # The campaign goal and request belong to this launch, not later milestones.
    if (payload.get("id") != "petition:1:petition_launched"
            or payload.get("headline") != "Immediately reverse the hemp ban"
            or payload.get("petition_signature_goal") != 5_000_000
            or payload.get("petition_target_name") != "United States Congress"):
        return None
    return dict(
        title="Petition asks Congress to reverse hemp restrictions", issue="Community petition",
        period="Dec 17, 2026", amount="5 million", first_label="Signature goal",
        second="U.S. Congress", second_label="Petition recipient",
        heading="What the petition asks for",
        detail="The organizers want Congress to act immediately and publish an effective "
               "date and clear instructions. Signatures record community support.",
        agency="WeThePeople community petition", filing="Federal · Hemp & Cannabis", footer="Read the petition",
    )


def _promise_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    if payload.get("event_type") == "promise_evidence_added":
        person = payload.get("person")
        if (payload.get("id") != _MURPHY_EVIDENCE_EVENT or payload.get("promise_id") != 4281
                or not isinstance(person, dict) or person.get("person_id") != "gregory_f_murphy"
                or payload.get("promise_status") != "pending"
                or payload.get("source_url") != "https://murphy.house.gov/media/press-releases/"
                   "murphy-legislation-improve-medicare-reimbursement-stability-passes-ways-and"):
            return None
        # The rating is the saved pledge status, independent of the bill's progress.
        return dict(
            title="Rep. Murphy pledges to push for Medicare pay reform", issue="Pledge evidence",
            period="Dec 14, 2026", amount="H.R. 8163", first_label="Medicare payments to doctors",
            second="Pending", second_label="Pledge rating when evidence was added",
            heading="What did Greg Murphy say?",
            detail="After the House Ways and Means Committee approved his bill, Murphy said "
                   "he would urge the full House to pass it.",
            agency="Rep. Greg Murphy · May 21, 2026", filing="Evidence added Dec 14, 2026",
            footer="Review the evidence",
        )
    if payload.get("event_type") == "promise_created":
        items = payload.get("promise_items")
        if (payload.get("id") != _NUNN_BATCH_EVENT or payload.get("promise_person_id") != "zachary_nunn"
                or payload.get("promise_count") != 12 or not isinstance(items, list) or len(items) != 12):
            return None
        # These examples describe only the reviewed batch at entry.
        for item in items:
            if (not isinstance(item, dict) or not isinstance(item.get("id"), int)
                    or item.get("status") != "pending"
                    or not str(item.get("source_url")).startswith("https://nunn.house.gov/")):
                return None
        if ({item["id"] for item in items} != set(range(5561, 5573))
                or len({item["source_url"] for item in items}) != 8):
            return None
        return dict(
            title="PoliticsGram adds 12 pledges by Rep. Zach Nunn", issue="Promise tracker", period="Dec 15, 2026",
            amount="12 pledges", first_label="All marked pending at entry",
            second="8 sources", second_label="From Nunn’s House website",
            heading="What did Nunn pledge to do?",
            detail="His pledges include supporting term limits, banning stock trading by "
                   "members of Congress and protecting Social Security and Medicare benefits.",
            agency="Office of Rep. Zach Nunn", filing="U.S. House · Iowa’s 3rd District", footer="Explore the pledges",
        )
    # The reviewed evidence for this transition is H.R. 2577 and H.R. 18.
    # The separate action verdict does not determine the promise status.
    record = payload.get("promise_action_record")
    person = payload.get("person")
    if (payload.get("id") != _LAWLER_STATUS_EVENT or payload.get("promise_id") != 58
            or not isinstance(person, dict) or person.get("person_id") != "michael_lawler"
            or payload.get("promise_previous_status") != "pending"
            or payload.get("promise_status") != "in_progress"
            or not isinstance(record, dict) or record.get("supporting_actions") != 2
            or record.get("contradicting_actions") != 0):
        return None
    return dict(
        title="Mike Lawler’s gun policy pledge moves forward", issue="Promise tracker", period="Dec 16, 2026",
        amount="In progress", first_label="Previously rated pending",
        second="2 bills", second_label="Cosponsored by Lawler",
        heading="What the tracker reviewed",
        detail="Lawler cosponsored H.R. 2577 on school safety planning and H.R. 18 on "
               "expanded background checks. The rating reflects his actions on these bills.",
        agency="U.S. House cosponsor records", filing="119th Congress · NY-17", footer="Track the pledge",
    )


def _forecast_movement_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    options = payload.get("forecast_options")
    if (payload.get("forecast_provider") != "polymarket"
            or not str(payload.get("id")).startswith("forecast-move:f1e0919e064e22fb1f018ef3:")
            or payload.get("forecast_question") != "Will Michael Flynn announce a presidential run before 2028?"
            or not isinstance(options, list) or len(options) != 2):
        return None
    try:
        captured = datetime.fromisoformat(payload["occurred_at"])
        by_label = {option["label"]: option for option in options}
        yes, no = by_label["Yes"], by_label["No"]
        for field in ("probability_before", "probability_after"):
            pair = (yes[field], no[field])
            if (not all(type(p) in (float, int) and 0 <= p <= 1 for p in pair)
                    or not math.isclose(sum(pair), 1.0)):
                return None
    except (TypeError, KeyError, ValueError):
        return None
    if captured.tzinfo is None:
        return None
    captured = captured.astimezone(timezone.utc)
    before, after = (round(yes[field] * 100, 2) for field in ("probability_before", "probability_after"))
    delta = round(after - before, 2)
    if not delta:
        return None
    context = "These prices reflect the two observations shown."
    # The preceding 00:38 UTC observation recorded a drop from 41.5% to 27.5%.
    if (payload["id"] == "forecast-move:f1e0919e064e22fb1f018ef3:99e941a2eca8aaf1"
            and (before, after) == (27.5, 41.5)):
        context = "The price returned to its earlier level after a brief dip."
    return dict(
        title="Will Michael Flynn announce a 2028 run?", issue="Forecast change",
        period=f"{captured:%b} {captured.day}, {captured:%Y · %H:%M UTC}",
        amount=f"{before:g}% → {after:g}%", first_label="Market-implied probability",
        second=f"{delta:+g} percentage " + ("point" if abs(delta) == 1 else "points"),
        second_label="Since the previous snapshot", heading="What the market measures",
        detail="Traders are pricing whether Flynn will announce a U.S. presidential bid before 2028. " + context,
        agency="Polymarket", filing="Announcement deadline · Dec 31, 2027 at 11:59 p.m. ET",
        footer="Explore the forecast",
    )


def _forecast_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    """Use the published snapshot, never the latest trading price."""
    if payload.get("event_type") == "forecast_movement":
        return _forecast_movement_copy(payload)
    options = payload.get("forecast_options")
    if (payload.get("event_type") != "forecast_opened"
            or payload.get("forecast_provider") != "polymarket"
            or payload.get("id") != "external-forecast:9cb7b758c68544bee1528ca6"
            or payload.get("forecast_question") != "Miguel Díaz-Canel out as leader of Cuba by January 31, 2027?"
            or not isinstance(options, list) or len(options) != 2):
        return None
    try:
        captured = datetime.fromisoformat(payload["occurred_at"])
        close = datetime.fromisoformat(payload["forecast_closes_at"])
        prices = {option["key"]: option["probability"] for option in options}
    except (KeyError, TypeError, ValueError):
        return None
    if (captured.tzinfo is None or close != datetime(2027, 2, 1, 4, 59, tzinfo=timezone.utc)
            or captured >= close or set(prices) != {"yes", "no"}
            or not all(type(p) in (int, float) and 0 <= p <= 1 for p in prices.values())
            or not math.isclose(sum(prices.values()), 1.0)):
        return None
    captured = captured.astimezone(timezone.utc)

    def percent(key: str) -> str:
        return f"{prices[key] * 100:.2f}".rstrip("0").rstrip(".") + "%"

    return dict(
        title="Díaz-Canel out as Cuba’s president by Jan 31, 2027?", issue="Market forecast",
        period=f"{captured:%b} {captured.day}, {captured:%Y · %H:%M UTC}",
        amount=f'{percent("yes")} Yes', second=f'{percent("no")} No',
        first_label="Market-implied probability", second_label="Market-implied probability",
        heading="What counts as a Yes?",
        detail="An announced resignation or removal by the deadline counts even if it takes "
               "effect later. The percentages reflect market prices at the time shown.",
        agency="Polymarket", filing="Deadline · Jan 31, 2027 at 11:59 p.m. ET", footer="Explore the forecast",
    )


def _fda_report_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    count = payload.get("report_count")
    drug = str(payload.get("drug_name") or "").strip()
    if type(count) is not int or count < 1 or not drug or len(drug) > 20:
        return None
    try:
        received = date.fromisoformat(str(payload.get("occurred_at"))[:10])
    except ValueError:
        return None
    detail = _FDA_DETAIL.format(drug=drug)
    if len(textwrap.wrap(detail, width=73)) > 2:
        detail = _FDA_DETAIL.format(drug="the drug")
    return dict(
        title=f"{drug} appears in FDA safety reports", issue="Drug safety", period="FDA records",
        amount=f"{count:,} reports" if count != 1 else "1 report", first_label="Classified as serious",
        second=f"{received:%b} {received.day}, {received.year}", second_label="Date the FDA received them",
        heading="What these reports can tell us", detail=detail,
        agency="U.S. Food and Drug Administration", filing="openFDA · Adverse event reports",
        footer="Review the reports",
    )


# The importer caps rows before computing its weekly baseline. Keep this
# independently counted breakdown tied to the dated snapshot, not the ratio.
_BOFA_COMPLAINT_EVENT = "complaint-spike:9b6a845024226edb5e69cba0e75f39a7851fc58439d569201b4f0354deb29f62"
_BOFA_COMPLAINT_CARD = dict(
    title="Bank of America credit reporting complaints", issue="Consumer complaints",
    period="Dec 21–24, 2026", amount="45 complaints", first_label="In the PoliticsGram snapshot",
    second="29 of 45", second_label="Cited incorrect information",
    heading="What consumers reported",
    detail="Another nine complaints concerned how the company investigated a dispute. "
           "These reports describe consumer experiences and do not establish fault.",
    agency="Consumer Financial Protection Bureau", filing="Consumer Complaint Database",
    footer="Explore the complaints",
)


_KIM_TIMELINE = dict(
    title="H.R. 2040 predates Young Kim’s committee seat", issue="Committee records", period="U.S. House",
    amount="March 2021", first_label="Bill referred to Financial Services",
    second="January 2023", second_label="Kim joined the committee",
    heading="Why the dates matter",
    detail="The bill would have changed when banks must report certain transactions. "
           "It went no further in that Congress. Kim joined the committee in the next one.",
    agency="U.S. House of Representatives", filing="H.R. 2040 · 117th Congress", footer="Compare the records",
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
        "published_at": _iso(row.published_at) if row.published_at else None,
        "importance": row.importance,
        "bill_id": row.bill_id,
        "source_label": row.source_label,
        "source_url": row.source_url,
    })
    payload.setdefault("label", row.event_type.replace("_", " ").title())
    payload.setdefault("headline", row.event_key)
    payload.setdefault("summary", "Official source-backed update.")
    if row.event_type.startswith("petition_"):
        match = re.fullmatch(r"petition:(\d+):petition_(?:launched|updated|milestone:\d+)", row.event_key)
        if match:
            petition_id = int(match[1])
            payload.update(petition_id=petition_id, petition_path=f"/act/petitions/{petition_id}")
            if PUBLIC_APP_NAME == "PoliticsGram":
                payload["source_url"] = PUBLIC_WEB_ORIGIN + payload["petition_path"]
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "consumer_complaint_spike"
            and row.event_key == _BOFA_COMPLAINT_EVENT):
        payload.update(
            label="Consumer complaints", headline=_BOFA_COMPLAINT_CARD["title"],
            summary="Dec 21–24, 2026 · Of 45 complaints in the PoliticsGram snapshot, 29 cited incorrect "
                    "information. Another nine complaints concerned dispute investigations. "
                    "These reports do not establish fault.",
            current_count=45, baseline_weekly=None, spike_ratio=None,
        )
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "health_safety_alert"
            and row.event_key == _OMNIPAQUE_EVENT):
        # The product-wide openFDA query includes 27266081 in addition to
        # company-linked reports 27265070, 27265076 and 27269274.
        payload.update(
            label="Drug safety", headline="Omnipaque appears in FDA safety reports",
            summary="On Sep 16, 2026, the FDA received 4 reports classified as serious that mention Omnipaque. "
                    + _FDA_DETAIL.format(drug="Omnipaque"),
            report_count=4, drug_name="Omnipaque", entity_id=None, entity_type=None,
            accountability_path=None, outcomes=[], reactions=[],
            source_url=_OMNIPAQUE_SOURCE, source_label="openFDA adverse event reports",
        )
    # Preserve the shared event ID and discussion while replacing the invalid
    # committee match with the contemporaneous House records.
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "closed_influence_loop"
            and row.event_key == _KIM_COMMITTEE_EVENT):
        records = [
            dict(title="March 2021 · H.R. 2040 referred to House Financial Services",
                 source_url="https://www.govinfo.gov/app/details/BILLS-117hr2040ih"),
            dict(title="117th Congress · Financial Services committee roster",
                 source_url="https://www.govinfo.gov/content/pkg/CRPT-117hrpt701/html/CRPT-117hrpt701.htm"),
            dict(title="January 2023 · Young Kim joined Financial Services in the 118th Congress",
                 source_url="https://www.govinfo.gov/content/pkg/CRPT-118hrpt969/html/CRPT-118hrpt969.htm"),
        ]
        payload.update(
            label="Committee timeline correction", headline=_KIM_TIMELINE["title"],
            summary="The earlier post incorrectly linked Young Kim to H.R. 2040 through House Financial Services. "
                    "The referral was in March 2021. Kim joined in January 2023, after that Congress ended.",
            influence_type="No committee overlap", influence_amount=None, influence_period="2021–2023",
            influence_records=records, influence_record_count=len(records), influence_disclaimer=None,
            accountability_entity_name=None, accountability_path=None,
            source_label="U.S. House of Representatives", source_url=records[0]["source_url"],
        )
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "product_recall"
            and _is_ethilon_notice(payload)):
        payload["source_url"] = "https://www.accessdata.fda.gov/SCRIPTs/cdrh/cfdocs/cfRes/res.cfm?id=222959"
        payload["source_label"] = "FDA recall Z-0284-2027"
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "congressional_trade_batch"
            and row.source_url == _NEWHOUSE_REPORT
            and all(isinstance(r, dict) and r.get("source_url") == _NEWHOUSE_REPORT
                    for r in payload.get("influence_records") or [])):
        records = _newhouse_records()
        payload.update(
            headline="Rep. Dan Newhouse reports spouse’s trades",
            summary="The July 17 House filing lists 12 purchases and 19 sales in his spouse’s IRA on July 10, 2026.",
            influence_records=records, influence_record_count=len(records),
        )
    # Keep the original dated proposal in the records, with the subsequent FTC
    # decision as the primary source. The importer matched an unrelated company.
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "enforcement_action"
            and row.source_url == _FLEETCOR_NOTICE):
        payload.update(
            headline="FTC settles FleetCor fuel card case",
            summary=("In December 2026, the FTC finalized an order requiring FleetCor and Ronald Clarke "
                     "to pay $100 million for affected business customers. " + _FLEETCOR_DETAIL),
            source_label="Federal Trade Commission", source_url=_FLEETCOR_ORDER,
            label="FTC settlement", influence_type="Final order", influence_entity_name="FleetCor",
            influence_path=None, entity_id=None, entity_type=None,
            issue={"slug": "consumer-protection", "title": "Consumer protection"},
        )
    if not payload.get("issue"):
        issue_slug = (row.issue_slug or "").strip() or LEGISLATION_ISSUE.slug
        payload["issue"] = {
            "slug": issue_slug,
            "title": issue_slug.replace("-", " ").title(),
        }
    return payload


def _published_event_or_404(db: Session, event_id: str) -> SystemEvent:
    _validate_event_id(event_id)
    row = db.query(SystemEvent).filter(
        SystemEvent.event_key == event_id,
        SystemEvent.publish_state == "published",
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Official feed event not found")
    return row


def _share_entity_name(payload: dict[str, Any]) -> str:
    person = payload.get("person")
    if isinstance(person, dict) and person.get("display_name"):
        return str(person["display_name"])
    for key in (
        "petition_target_name", "accountability_entity_name", "influence_entity_name",
        "money_entity_name", "forecast_provider",
    ):
        if payload.get(key):
            return str(payload[key])
    return "Official public record"


def _share_money(value: Any) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        return ""
    if amount <= 0:
        return ""
    for threshold, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if amount >= threshold:
            scaled = amount / threshold
            precision = 0 if scaled >= 100 else 1 if scaled >= 10 else 2
            return f"${scaled:.{precision}f}".rstrip("0").rstrip(".") + suffix
    return f"${amount:,.0f}"


def _share_period(value: Any) -> str:
    period = " ".join(str(value or "").split())
    quarter = re.search(r"\b([1-4])(?:st|nd|rd|th)?\s+Quarter\b.*?\b(20\d{2})\b", period, re.IGNORECASE)
    if quarter:
        return f"Q{quarter.group(1)} {quarter.group(2)}"
    iso_date = re.fullmatch(r"(20\d{2})-(\d{2})-(\d{2})", period)
    if iso_date:
        parsed = datetime.strptime(period, "%Y-%m-%d")
        return parsed.strftime("%b %d, %Y").upper()
    return textwrap.shorten(period, width=42, placeholder="…")


def _share_is_legislation(payload: dict[str, Any]) -> bool:
    return bool(payload.get("bill_display") and payload.get("bill_title")) and str(payload.get("event_type") or "") in {
        *LEGISLATION_EVENT_TYPES,
        "bill_action", "member_vote", "roll_call_vote",
    }


def _share_legislation_action(payload: dict[str, Any]) -> str:
    action = " ".join(str(payload.get("bill_latest_action") or payload.get("summary") or "").split())
    committee = re.fullmatch(
        r"(?:Read twice and )?[Rr]eferred to the Committee on (.+?)\.?",
        action,
    )
    if committee:
        chamber = "Senate" if str(payload.get("bill_display") or "").startswith("S.") else "House"
        return f"The {chamber} sent the bill to its {committee.group(1)} Committee."
    return action or "Congress recorded an official update for this bill."


def _share_legislation_points(payload: dict[str, Any]) -> list[str]:
    summary = str(payload.get("bill_summary") or "").strip()
    if not summary:
        return ["A plain-language bill summary is not available yet."]
    raw_points = [point.strip() for point in summary.splitlines() if point.strip()]
    if len(raw_points) < 2:
        raw_points = [point.strip() for point in re.split(r"(?<=[.!?])\s+", summary) if point.strip()]
    points: list[str] = []
    for point in raw_points[:3]:
        clean = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", point).strip()
        points.append(textwrap.shorten(clean, width=70, placeholder="…"))
    return points


def _share_svg_text_width(value: str) -> float:
    """Estimate proportional serif width in ems closely enough for SVG layout."""
    narrow = sum(value.count(character) for character in " ilI.,:;'|")
    wide = sum(value.count(character) for character in "MWQG@%&")
    return max(1.0, len(value) * 0.52 - narrow * 0.25 + wide * 0.22)


def _share_title_layout(title: str) -> tuple[list[str], int]:
    available_width = 1072
    for size in range(52, 37, -2):
        if _share_svg_text_width(title) * size <= available_width:
            return [title], size
    lines = textwrap.wrap(title, width=48, break_on_hyphens=False, max_lines=2, placeholder="…")
    return lines, 39


def _legislation_share_svg(payload: dict[str, Any]) -> str:
    title = " ".join(str(payload.get("bill_title") or payload.get("headline") or "Federal legislation").split())
    title_lines, title_size = _share_title_layout(title)
    title_text = "".join(
        f'<text x="64" y="{170 + index * 45}" fill="#111827" font-size="{min(title_size, int(844 / _share_svg_text_width(line)))}" '
        f'font-family="Georgia, Times New Roman, serif">{escape(line)}</text>'
        for index, line in enumerate(title_lines)
    )
    block_top = 203 + (len(title_lines) - 1) * 45
    block_bottom = block_top + 116
    action = textwrap.shorten(_share_legislation_action(payload), width=62, placeholder="…")
    status = textwrap.shorten(str(payload.get("bill_current_status") or payload.get("label") or "Official update"), width=28, placeholder="…")
    issue = payload.get("issue")
    issue_title = str(issue.get("title") if isinstance(issue, dict) else "Legislation")
    issue_title = textwrap.shorten(issue_title, width=34, placeholder="…")
    bill_display = textwrap.shorten(str(payload.get("bill_display") or "Congress"), width=18, placeholder="…")
    badge_width = max(170, 40 + len(status) * 15)
    badge_x = 1110 - badge_width
    # Keep the status on the heading line. Cairo uses wider bold glyphs
    # than the browser's Arial fallback on the production host.
    action_size = min(32, int(745 / _share_svg_text_width(action)))
    compact = len(title_lines) > 1
    section_y = block_bottom + (35 if compact else 47)
    bullet_y = section_y + (36 if compact else 42)
    bullet_step = 32 if compact else 39
    points = _share_legislation_points(payload)
    bullet_size = min(24 if compact else 26, int(820 / max((_share_svg_text_width(p) for p in points), default=1)))
    bullets = "".join(
        f'<circle cx="71" cy="{bullet_y + index * bullet_step - 9}" r="4.5" fill="#9A7410"/>'
        f'<text x="90" y="{bullet_y + index * bullet_step}" fill="#202733" font-size="{bullet_size}" '
        f'font-family="Arial, Helvetica, sans-serif">{escape(point)}</text>'
        for index, point in enumerate(points)
    )
    source = escape(textwrap.shorten(str(payload.get("source_label") or "Official source"), width=42, placeholder="…"))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <rect width="1200" height="630" fill="#F8F6F0"/>
  <rect width="1200" height="10" fill="#E4B62F"/>
  <rect x="64" y="36" width="50" height="51" fill="#F2C84F"/>
  <text x="89" y="68" text-anchor="middle" fill="#111827" font-size="24" font-family="Georgia, serif" font-weight="700">{escape(PUBLIC_APP_MARK)}</text>
  <text x="130" y="74" fill="#111827" font-size="29" font-family="Arial, Helvetica, sans-serif" font-weight="700">{escape(PUBLIC_APP_NAME)}</text>
  <rect x="430" y="36" width="440" height="51" fill="#EEEAE0"/>
  <text x="650" y="69" text-anchor="middle" fill="#38404A" font-size="22" font-family="Arial, Helvetica, sans-serif">{escape(issue_title)}</text>
  <text x="1122" y="73" text-anchor="end" fill="#424A55" font-size="23" font-family="Arial, Helvetica, sans-serif">{escape(bill_display)}</text>
  <line x1="64" y1="107" x2="1136" y2="107" stroke="#E5E1D8" stroke-width="2"/>
  {title_text}
  <rect x="64" y="{block_top}" width="1072" height="116" fill="#F6E7B3"/>
  <rect x="64" y="{block_top}" width="7" height="116" fill="#E7B72F"/>
  <text x="93" y="{block_top + 42}" fill="#53441F" font-size="24" font-family="Arial, Helvetica, sans-serif" font-weight="700">What happened</text>
  <text x="93" y="{block_top + 84}" fill="#111827" font-size="{action_size}" font-family="Arial, Helvetica, sans-serif" font-weight="600">{escape(action)}</text>
  <rect x="{badge_x}" y="{block_top + 9}" width="{badge_width}" height="39" fill="#EBD793"/>
  <text x="{badge_x + badge_width / 2}" y="{block_top + 36}" text-anchor="middle" fill="#483A19" font-size="22" font-family="Arial, Helvetica, sans-serif">{escape(status)}</text>
  <text x="64" y="{section_y}" fill="#151B24" font-size="29" font-family="Arial, Helvetica, sans-serif" font-weight="700">What this bill would do</text>
  {bullets}
  <text x="64" y="521" fill="#39414C" font-size="20" font-family="Arial, Helvetica, sans-serif">Source: {source}</text>
  <rect x="0" y="536" width="1200" height="94" fill="#151D2A"/>
  <text x="64" y="594" fill="#F8FAFC" font-size="36" font-family="Arial, Helvetica, sans-serif" font-weight="600">ACT and make a difference</text>
  <rect x="725" y="553" width="411" height="60" fill="#F1CA59"/>
  <text x="755" y="591" fill="#111827" font-size="27" font-family="Arial, Helvetica, sans-serif" font-weight="600">Visit {escape(urlsplit(PUBLIC_WEB_ORIGIN).netloc)}  →</text>
</svg>'''


def _share_poster_content(payload: dict[str, Any]) -> dict[str, str]:
    event_type = str(payload.get("event_type") or "")
    entity = _share_entity_name(payload)
    label = " ".join(str(payload.get("label") or "Official update").split()).upper()
    headline = " ".join(str(payload.get("headline") or "Official civic update").split())
    issue = payload.get("issue")
    issue_title = str(issue.get("title") if isinstance(issue, dict) else "Civic evidence")
    source = str(payload.get("source_label") or "Official source")
    amount = _share_money(payload.get("influence_amount") or payload.get("money_amount"))
    period = _share_period(payload.get("influence_period"))
    agency = " ".join(str(payload.get("influence_agency") or "").split())
    accent = "#E2B714"

    if event_type == "lobbying_filing":
        hero = amount or "LOBBYING"
        descriptor = "FEDERAL LOBBYING"
        detail = period or "Lobbying Disclosure Act filing"
    elif event_type == "government_contract_award":
        accent = "#34D399"
        hero = amount or "FEDERAL AWARD"
        descriptor = "FEDERAL AWARD"
        detail = " · ".join(value for value in (agency, period) if value) or headline
    elif event_type == "enforcement_action":
        accent = "#FB7185"
        hero = amount or "ENFORCEMENT"
        descriptor = "PENALTY / ENFORCEMENT" if amount else str(payload.get("influence_type") or "OFFICIAL ACTION").upper()
        detail = " · ".join(value for value in (agency, period) if value) or headline
    elif event_type == "congressional_trade_batch":
        accent = "#38BDF8"
        try:
            count = int(payload.get("influence_record_count") or 0)
        except (TypeError, ValueError):
            count = 0
        hero = str(count) if count else "STOCK ACT"
        descriptor = f"STOCK TRANSACTION{'S' if count != 1 else ''} DISCLOSED"
        detail = period or "Official financial disclosure"
    elif event_type in {"bill_action", "member_sponsored", "member_vote", "roll_call_vote"}:
        accent = "#60A5FA"
        hero = str(payload.get("bill_display") or "CONGRESS")
        descriptor = label
        detail = str(payload.get("bill_title") or headline)
        if entity == "Official public record":
            entity = "United States Congress"
    else:
        hero = label
        descriptor = "SOURCE-LINKED PUBLIC RECORD"
        detail = headline

    return {
        "accent": accent,
        "entity": entity,
        "eyebrow": label,
        "hero": hero,
        "descriptor": descriptor,
        "detail": detail,
        "issue": issue_title,
        "source": source,
    }


@dataclass(frozen=True)
class _HouseVoteCard:
    version: int
    bill_id: str
    bill: str
    tally: tuple[int, int, int]  # Yea, nay, not voting
    issue: str
    title: str
    heading: str
    detail: str


_HOUSE_VOTE_CARDS = {
    # House engrossed H.Con.Res. 126, December 10, 2026.
    "roll-call:119:2:house:354": _HouseVoteCard(
        version=39, bill_id="hconres126-119", bill="H.Con.Res. 126", tally=(213, 208, 11),
        issue="War powers", title="House backs limits on U.S. military action against Iran",
        heading="What does the resolution call for?",
        detail="End U.S. fighting against Iran unless Congress authorizes it, with a "
               "limited exception for defense against imminent attack.",
    ),
    # House roll call 379 and Senate vote 316, December 17, 2026.
    "roll-call:119:2:house:379": _HouseVoteCard(
        version=37, bill_id="hr185-119", bill="H.R. 185", tally=(415, 5, 12),
        issue="Veto override", title="House votes to override veto of Epstein files bill",
        heading="What happened next?",
        detail="The Senate also voted to override the veto, 98–1. The Epstein Files "
               "Transparency Act II became law that day.",
    ),
    # S. 4668, House engrossed amendments, item 8 (limited buyouts).
    "roll-call:119:2:house:364": _HouseVoteCard(
        version=38, bill_id="s4668-119", bill="S. 4668", tally=(218, 205, 9),
        issue="College sports", title="House passes Protect College Sports Act",
        heading="What would change for coaches?",
        detail="At schools covered by the bill, a coach’s contract buyout would have "
               "to be less than the coach’s average annual base salary.",
    ),
}


def _house_vote_card(payload: dict[str, Any]) -> _HouseVoteCard | None:
    card = _HOUSE_VOTE_CARDS.get(payload.get("id", ""))
    tally = (payload.get("vote_yea_count"), payload.get("vote_nay_count"), payload.get("vote_not_voting_count"))
    if (card and payload.get("bill_id") == card.bill_id and payload.get("vote_chamber") == "house"
            and payload.get("vote_result") == "Passed" and not payload.get("vote_present_count")
            and tally == card.tally):
        return card
    return None


def _roll_call_copy(payload: dict[str, Any]) -> dict[str, Any] | None:
    chamber = str(payload.get("vote_chamber") or "Congress").capitalize()
    bill = payload.get("bill_display") or ""
    result = payload.get("vote_result") or "Roll call"
    question = payload.get("vote_question") or payload.get("headline") or result
    counts = [
        ("Yea", payload.get("vote_yea_count"), "#09675E"),
        ("Nay", payload.get("vote_nay_count"), "#A43927"),
        ("Not voting", payload.get("vote_not_voting_count"), "#171E2A"),
        ("Present", payload.get("vote_present_count"), "#625399"),
    ]
    counts = [(label, n, color) for label, n, color in counts
              if isinstance(n, int) and 0 <= n <= 535 and (label != "Present" or n)]
    total = sum(n for _, n, _ in counts)
    if len(counts) < 2 or counts[0][0] != "Yea" or counts[1][0] != "Nay" or not 0 < total <= 535:
        return None

    tally = f"{counts[0][1]}–{counts[1][1]}"
    title = f"{chamber} · {result} · {tally}"
    heading = "What came to a vote"
    detail = str(question)
    if str(question).lower().startswith("on passage") and bill:
        if str(result).lower() in {"passed", "bill passed", "failed", "bill failed", "rejected"}:
            verb = "passes" if "passed" in result.lower() else "rejects"
            title = f"{chamber} {verb} {bill}, {tally}"
        detail = payload.get("bill_title") or detail
        summary = str(payload.get("bill_summary") or "").removeprefix(detail).strip()
        if summary and not summary.startswith("There is one summary"):
            heading = "What the bill would change"
            detail = summary
        # Approved editorial copy for this bill, shared by both chambers.
        if payload.get("bill_id") == "hr11270-119" and "FY2031" in summary and "SNAP" in summary:
            title = title.replace("H.R. 11270", "the farm bill")
            heading = "What the bill would change"
            detail = ("It would extend farm programs through 2031 and delay by two years "
                      "the requirement for some states to pay part of SNAP benefit costs.")
    issue = (payload.get("issue") or {}).get("title") or "Roll call"
    title_limit = 44
    if card := _house_vote_card(payload):
        issue, bill, title = card.issue, card.bill, card.title
        title_limit = len(title)
        heading, detail = card.heading, card.detail
    return dict(title=title, issue=issue, bill=bill, chamber=chamber, counts=counts,
                title_limit=title_limit, heading=heading, detail=detail)


def _roll_call_share_svg(payload: dict[str, Any]) -> str:
    vote = _roll_call_copy(payload)
    if not vote:
        return _legislation_share_svg(payload)
    title, issue, bill = vote["title"], vote["issue"], vote["bill"]
    chamber, counts = vote["chamber"], vote["counts"]
    title_limit, heading, detail = vote["title_limit"], vote["heading"], vote["detail"]
    total = sum(n for _, n, _ in counts)
    source = f"Source: U.S. {chamber}"
    if payload.get("vote_roll_number"):
        source += f" · Roll call {payload['vote_roll_number']}"
    if payload.get("occurred_at"):
        day = date.fromisoformat(str(payload["occurred_at"])[:10])
        source += f" · {day:%B} {day.day}, {day.year}"
    members = {"Senate": "senators", "House": "representative"}.get(chamber, "members")
    columns = 20 if total <= 100 else 44 if total <= 440 else 54
    rows = (total + columns - 1) // columns
    pitch = min(500 / columns, 104 / rows)
    chart = []
    index = 0
    for x, (label, n, color) in zip((95, 224, 349, 495), counts):
        chart.append(f'<text x="{x}" y="293" font-size="49" font-weight="bold" fill="{color}">{n}</text>'
                     f'<text x="{x}" y="331" font-size="24">{label}</text>')
        style = 'fill="none" stroke="#525866" stroke-width="1.6"' if label == "Not voting" else f'fill="{color}"'
        for _ in range(n):
            cx = 610 + (index % columns + 0.5) * 500 / columns
            cy = 238 + (index // columns + 0.5) * 104 / rows
            chart.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{pitch * 0.38:.1f}" {style}/>')
            index += 1

    def fit(value: str, limit: int) -> str:
        return escape(textwrap.shorten(value, width=limit, placeholder="…"))

    lines = textwrap.wrap(detail, width=69)
    if len(lines) > 2:
        lines[1] = lines[1].rstrip(" .,") + "…"
    body = "".join(
        f'<text x="60" y="{444 + i * 36}" font-size="27">{escape(line)}</text>'
        for i, line in enumerate(lines[:2])
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" font-family="DejaVu Sans" fill="#171E2A">
  <rect width="1200" height="630" fill="#F9F6EF"/>
  <rect width="1200" height="10" fill="#DFB33F"/>
  <rect x="60" y="33" width="52" height="50" fill="#EDC457"/>
  <text x="86" y="67" text-anchor="middle" font-size="24" font-weight="bold">{escape(PUBLIC_APP_MARK)}</text>
  <text x="130" y="68" font-size="28" font-weight="bold">{escape(PUBLIC_APP_NAME)}</text>
  <rect x="529" y="33" width="400" height="50" fill="#EDE8DD"/>
  <text x="729" y="66" text-anchor="middle" font-size="22">{fit(issue, 30)}</text>
  <text x="1140" y="66" text-anchor="end" font-size="23">{fit(bill, 15)}</text>
  <path d="M60 104H1140" stroke="#E6E0D4" stroke-width="2"/>
  <text x="60" y="182" font-size="{min(62, 1800 // min(len(title), title_limit))}" font-family="DejaVu Serif">{fit(title, title_limit)}</text>
  <rect x="60" y="221" width="1080" height="139" fill="#F6E8B8"/>
  <rect x="60" y="221" width="8" height="139" fill="#DEB03D"/>
  {"".join(chart)}
  <text x="60" y="405" font-size="29" font-weight="bold">{heading}</text>
  {body}
  <text x="60" y="518" font-size="21" fill="#4A5360">{escape(source)}</text>
  <rect y="536" width="1200" height="94" fill="#171F2C"/>
  <text x="60" y="594" font-size="31" font-weight="bold" fill="#FAF7F0">See how your {members} voted</text>
  <rect x="735" y="554" width="405" height="58" fill="#EDC65D"/>
  <text x="937" y="592" text-anchor="middle" font-size="26">Visit politicsgram.com →</text>
</svg>'''


def _lobbying_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    records = payload.get("influence_records") or []
    if not records or not isinstance(records[0], dict):
        return None
    record = records[0]
    client = str(record.get("client") or payload.get("influence_entity_name") or "").strip()
    amount = record.get("amount") or payload.get("influence_amount")
    if not client or not isinstance(amount, (int, float)) or not amount > 0:
        return None
    entity = str(payload.get("influence_entity_name") or "")
    matches = re.sub(r"\W", "", client.casefold()) == re.sub(r"\W", "", entity.casefold())
    name = entity if matches else client
    issue = (payload.get("issue") or {}).get("title") if matches else None
    period = _share_period(payload.get("influence_period"))
    dates = period
    quarter = re.fullmatch(r"Q([1-4]) (20\d{2})", period)
    if quarter:
        ranges = ("January 1 – March 31", "April 1 – June 30", "July 1 – September 30", "October 1 – December 31")
        dates = f"{ranges[int(quarter[1]) - 1]}, {quarter[2]}"
    topics = record.get("specific_issues") or record.get("issues")
    agencies = record.get("government_entities")
    detail = str(topics or agencies or "See the federal filing for details.")
    heading = "Topics listed in the filing" if topics else "Government entities contacted" if agencies else "Filing details"
    label = "Reported lobbying amount"
    title = f"Federal lobbying for {name}"
    # This verified in-house filing reports expenses. Other records can report income.
    if (payload.get("source_url") == "https://lda.gov/api/v1/filings/fcd997b2-493a-4b22-9807-e550ba7f743a/"
            and amount == 1_320_000 and period == "Q1 2026" and client.upper() == "CARDINAL HEALTH INC"):
        title = "Cardinal Health reports federal lobbying"
        label = "Reported lobbying expenses"
        heading = "What Cardinal Health lobbied on"
        detail = ("Topics included drug prices, Medicare and Medicaid, and access to cancer treatments. "
                  "The filing lists the House, Senate, FDA and other agencies.")
    return dict(title=title, amount=f"${amount:,.0f}", label=label, heading=heading, detail=detail,
                period=period, dates=dates, issue=issue or "Federal lobbying", client=name)


def _contract_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    records = payload.get("influence_records") or []
    if not records or not isinstance(records[0], dict):
        return None
    record = records[0]
    recipient = str(payload.get("influence_entity_name") or "").strip()
    amount = payload.get("influence_amount")
    if not recipient or not isinstance(amount, (int, float)) or amount <= 0:
        return None
    award = str(record.get("award_id") or "")
    agency = record.get("agency") or payload.get("influence_agency") or "See award record"
    purpose = record.get("description") or record.get("contract_type") or "See award record"
    # Some DoD commodity descriptions begin with a procurement identifier.
    # Keep the original record intact and remove only an unambiguous prefix.
    purpose = re.sub(r"^[0-9]{10}!\s*(?=[A-Za-z])", "", str(purpose).strip())
    if re.fullmatch(r"TURBINE FUEL,\s*AVIATION", purpose, re.IGNORECASE):
        purpose = "Aviation turbine fuel"
    title = f"Federal contract for {recipient}"
    if award == "N5523626F8064" and recipient == "Austal USA LLC" and "USS OAKLAND" in purpose.upper():
        title = "Austal USA to repair USS Oakland"
        purpose = "Urgent dry dock repairs"

    def parse_day(value: Any) -> date | None:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None

    start = parse_day(record.get("start_date") or payload.get("influence_period"))
    end = parse_day(record.get("end_date"))
    dates = "See award record"
    if len(records) > 1:
        dates = f"{len(records)} records / modifications"
    elif start and end and end >= start:
        first = f"{start:%B} {start.day}" if start.year == end.year else f"{start:%b} {start.day}, {start.year}"
        dates = f"{first} – {end:%B} {end.day}, {end.year}"
    elif start:
        dates = f"Start date: {start:%B} {start.day}, {start.year}"
    return dict(title=title, amount=f"${amount:,.0f}", issue="Federal contracts",
                period=start.strftime("%B %Y") if start else "", dates=dates, agency=agency,
                purpose=purpose, award=award, recipient=recipient,
                date_label="Award history" if len(records) > 1 else "Contract period")


def _enforcement_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    if payload.get("source_url") == _FLEETCOR_ORDER:
        return dict(title="FTC settles FleetCor fuel card case", issue="Consumer protection",
                    period="December 2026", amount="$100 million", label="Settlement funds for",
                    beneficiary="Affected business customers", heading="Why the FTC brought the case",
                    detail=_FLEETCOR_DETAIL, agency="Federal Trade Commission", status="Final order",
                    footer="Explore the FTC settlement")
    records = payload.get("influence_records") or []
    if not records or not isinstance(records[0], dict):
        return None
    record = records[0]
    title = str(record.get("title") or "").strip()
    if not title:
        return None
    agency = str(record.get("agency") or payload.get("source_label") or "Official record")
    proposed = "proposed" in title.lower()
    amount = record.get("penalty_amount")
    return dict(title=title, issue="Enforcement", period=str(record.get("case_date") or ""),
                amount=f"${amount:,.0f}" if isinstance(amount, (float, int)) and amount > 0 else "See record",
                label="Proposed amount" if proposed else "Reported amount", beneficiary=agency,
                heading="From the official record", detail=str(record.get("description") or title),
                agency=agency, status="Proposed order" if "proposed consent order" in title.lower()
                else "Proposal" if proposed else "Agency record", footer="Explore the case")


def _trade_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    rows = payload.get("influence_records") or []
    if not rows or not all(isinstance(r, dict) for r in rows):
        return None

    def day(value: Any) -> str:
        try:
            d = date.fromisoformat(str(value))
            return f"{d:%b} {d.day}, {d.year}"
        except ValueError:
            return ""

    purchases = sum(r.get("transaction_type") == "purchase" for r in rows)
    sales = sum(r.get("transaction_type") in ("sale", "sale_partial") for r in rows)
    counts = " · ".join(f"{n} {label}{'s' if n != 1 and label != 'other' else ''}" for n, label in (
        (purchases, "purchase"), (sales, "sale"), (len(rows) - purchases - sales, "other")
    ) if n)
    dates = {day(r.get("transaction_date")) for r in rows}
    amounts = {str(r.get("amount_range") or "") for r in rows}
    amount = next(iter(amounts)) if len(amounts) == 1 else "Varies"
    name = str(payload.get("influence_entity_name") or "Congress")
    copy = dict(title=f"{name} · Trade disclosure", amount=f"{len(rows)} trade{'s' if len(rows) != 1 else ''}",
                issue="Congressional trades", period=day(payload.get("influence_period")),
                trade_date=(next(iter(dates)) or "Trade activity") if len(dates) == 1 else "Multiple dates",
                counts=counts, price=amount.replace(" - ", " – ") or "See filing",
                heading="About this disclosure", detail=payload.get("influence_disclaimer") or
                "The amounts are reported as ranges. See the filing for ownership and individual transactions.",
                agency="STOCK Act disclosure", filing="")
    if payload.get("source_url") == _NEWHOUSE_REPORT and rows == _newhouse_records():
        copy.update(title="Rep. Dan Newhouse reports spouse’s trades", period="July 17, 2026",
                    trade_date="July 10, 2026", heading="Inside the spouse’s retirement account",
                    detail="The filing lists purchases of Costco and Uber shares, a sale of Adobe shares "
                           "and a partial sale of Nvidia shares.",
                    agency="Clerk of the U.S. House of Representatives", filing="Filing #20034998")
    return copy


def _fara_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    rows = payload.get("fara_foreign_principals")
    number = str(payload.get("fara_registration_number") or "").strip()
    name = str(payload.get("fara_registrant_name") or "").strip()
    if (not name or not number or not isinstance(rows, list) or not rows
            or len(rows) != payload.get("fara_foreign_principal_count")
            or any(not isinstance(r, dict) or not r.get("name") for r in rows)):
        return None
    try:
        day = date.fromisoformat(str(payload.get("fara_registration_date")))
    except ValueError:
        return None
    count = len(rows)
    clients = [str(r["name"]).strip() for r in rows]
    copy = dict(
        title=name, issue="FARA disclosures", period=f"{day:%b} {day.day}, {day.year}",
        amount=str(count), first_label="Foreign principal" if count == 1 else "Foreign principals",
        second=number, second_label="Registration number", heading="Who is listed?",
        detail=", ".join(clients), agency="U.S. Department of Justice", filing=f"Registration #{number}",
        footer="Explore the filings", description=f"{name} · FARA #{number} · " + ", ".join(clients),
    )
    # Service descriptions come from the two September exhibits, not the
    # registrant's name or the countries in other disclosure batches.
    if (number == "6212" and name == "Finn Partners, Inc." and day == date(2026, 9, 30)
            and sorted(clients) == ["Belize Tourism Board", "Enterprise Singapore"]):
        copy.update(
            title="Finn Partners discloses two foreign clients", date_prefix="Filed ",
            amount="Belize Tourism Board", first_label="Tourism marketing",
            second="Enterprise Singapore", second_label="U.S. communications",
            heading="What do these filings tell us?",
            detail="Under the Foreign Agents Registration Act, Finn Partners disclosed who "
                   "it represents and what services it agreed to provide in the United States.",
            description="Belize Tourism Board · Tourism marketing. Enterprise Singapore · U.S. communications.",
        )
    return copy


def _trade_timing_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    records = payload.get("influence_records")
    name = str(payload.get("accountability_entity_name") or "").strip()
    if (payload.get("influence_type") != "late_trade_disclosure" or not name
            or not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict)):
        return None
    record = records[0]
    asset = str(record.get("asset") or "").strip()
    price = str(record.get("amount_range") or "").replace(" - ", " – ")
    if not asset or not price:
        return None
    try:
        trade = date.fromisoformat(record["transaction_date"])
        disclosure = date.fromisoformat(record["disclosure_date"])
    except (KeyError, TypeError, ValueError):
        return None
    days = (disclosure - trade).days
    if days <= 0 or days != record.get("days_between_reported_dates"):
        return None
    copy = dict(
        title=f"{name} · {asset} trade disclosure", issue="Trade disclosure", period=str(disclosure.year),
        amount=f"{days} days" if days != 1 else "1 day", first_label="From trade to disclosure",
        second=price, second_label="Reported transaction range", heading="What the dates show",
        detail=f"The record lists a trade on {trade:%b %d, %Y} and disclosure on {disclosure:%b %d, %Y}. "
               "The gap alone doesn’t establish a violation.",
        agency="Congressional financial disclosure", filing="Transaction dates",
        footer="Read the disclosure",
    )
    # Only this House report supplies the verified notification and signature dates.
    if (payload.get("source_url") == "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20030977.pdf"
            and name == "Julia Letlow" and asset == "MMM" and record.get("transaction_type") == "purchase"
            and trade == date(2025, 1, 17) and disclosure == date(2026, 1, 13)
            and price == "$1,001 – $15,000"):
        copy.update(
            title="Julia Letlow’s report lists a 3M stock purchase", period="U.S. House",
            first_label="From purchase to signature", second_label="Reported purchase range",
            detail="The report lists a Jan 17, 2025 purchase and an Aug 11, 2025 notification. "
                   "Letlow signed on Jan 13, 2026. The gap alone doesn’t establish a violation.",
            agency="Clerk of the U.S. House of Representatives", filing="Transaction report #20030977",
        )
    return copy


def _emissions_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    name = str(payload.get("accountability_entity_name") or "").strip()
    if name == "ExxonMobil Corporation":
        name = "ExxonMobil"
    rows = payload.get("emission_facilities")
    year = payload.get("emission_reporting_year")
    if (not name or not isinstance(year, int) or payload.get("emission_previous_year") != year - 1
            or not isinstance(rows, list) or not rows or len(rows) != payload.get("emission_facility_count")
            or not all(isinstance(r, dict) and r.get("facility_id") for r in rows)
            or len({str(r["facility_id"]) for r in rows}) != len(rows)):
        return None
    try:
        total = float(payload["emission_total_co2e"])
        previous = float(payload["emission_previous_total_co2e"])
        subtotal = sum(float(r["total_co2e"]) for r in rows)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if (not math.isfinite(total) or not math.isfinite(previous) or total < 0 or previous <= 0
            or not math.isclose(total, subtotal, abs_tol=0.001 * len(rows))):
        return None
    pct = (total - previous) / previous * 100
    change = "Unchanged" if not pct else ("Up " if pct > 0 else "Down ") + (
        "<0.1%" if abs(pct) < 0.05 else f"{abs(pct):,.1f}%")
    amount = f"{total / 1e6:.2f} million" if total >= 1e6 else f"{total:,.0f}"
    count = len(rows)
    sites = "site" if count == 1 else "sites"
    states = [str(r.get("state") or "").upper() for r in rows]
    scope = "The total counts each site’s full emissions regardless of ownership share."
    if len(set(states)) > 1 and all(re.fullmatch("[A-Z]{2}", s) for s in states):
        where = f"The {count} facilities span {len(set(states))} states"
        if states.count("TX") > 1:
            where += f', including {states.count("TX")} sites in Texas'
        scope = f"{where}. The total counts each site’s full emissions regardless of {name}’s ownership share."
        if len(textwrap.wrap(scope, width=73)) > 2:
            scope = f"{where}. Totals include full site emissions regardless of ownership share."
    return dict(
        title=f"Emissions at {count} {sites} linked to {name}", issue="Greenhouse gas emissions",
        period=f"{year} reporting year", amount=amount, first_label="Metric tons of CO₂ equivalent",
        second=change, second_label=f"Compared with the {year - 1} total",
        heading="What the total includes", detail=scope, agency="U.S. Environmental Protection Agency",
        filing="Greenhouse Gas Reporting Program", footer="Explore the facilities",
        description=f"{year} · {amount} metric tons of CO₂ equivalent · {change} vs. {year - 1}. {scope}",
    )


def _recall_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    if _is_ethilon_notice(payload):
        return dict(
            title="Ethicon recalls one lot of ETHILON sutures", issue="FDA · Class II recall",
            period="Sep 23, 2026", amount="697G", first_label="Product code · Nylon suture",
            second="10B3QS", second_label="Affected lot number",
            heading="Why Ethicon issued the recall",
            detail="Misshapen needles could break or injure tissue during surgery. Ethicon "
                   "asked customers to isolate and return the affected sutures.",
            agency="U.S. Food and Drug Administration", filing="Recall #Z-0284-2027",
            footer="Read the recall notice", description="Product 697G · Lot 10B3QS · FDA recall Z-0284-2027",
        )
    agency = payload.get("recall_agency")
    number = str(payload.get("recall_number") or "").strip()
    product = str(payload.get("recall_product") or "").strip()
    if agency not in ("FDA", "NHTSA") or not product or not number or len(number) > 27:
        return None
    try:
        day = date.fromisoformat(str(payload.get("occurred_at"))[:10])
    except ValueError:
        return None
    period = f"{day:%b} {day.day}, {day.year}"
    classification = str(payload.get("recall_classification") or "").strip()
    return dict(
        title=product, issue=f"{agency} recall", period=period, amount=number,
        first_label="Recall number", second=classification or agency,
        second_label="Classification" if classification else "Reporting agency",
        heading="Reason for recall", detail=str(payload.get("recall_reason") or "See the official recall notice."),
        agency=agency, filing="", footer="Read the recall notice", description=f"{agency} recall {number}",
    )


def _donation_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    rows = payload.get("money_recipients")
    if not isinstance(rows, list) or not rows or payload.get("money_recipient_count") != len(rows):
        return None
    if any(not isinstance(r, dict) or not isinstance(r.get("amount"), (float, int))
           or not 0 < r["amount"] < float("inf") for r in rows):
        return None
    total = sum(r["amount"] for r in rows)
    reported = payload.get("money_amount")
    if not isinstance(reported, (float, int)) or round(total, 2) != round(reported, 2):
        return None

    def dollars(value: float) -> str:
        return f"${value:,.2f}".removesuffix(".00")

    count = len(rows)
    committee = str(payload.get("money_committee_name") or payload.get("money_entity_name") or "PAC")
    match = re.search(r"[?&]committee_id=(C[0-9]{8})(?:&|$)", str(payload.get("source_url") or ""))
    committee_id = match.group(1) if match else ""
    if committee_id == "C00364778":
        committee = "Bank of America PAC"
    cycle = str(payload.get("money_cycle") or "")
    title = f"{committee} backed {count} campaign{'s' if count != 1 else ''}"
    first, first_label = dollars(total), "Tracked contributions"
    second, second_label = str(count), "Campaign" if count == 1 else "Campaigns"
    # Only display a two-party split when it accounts for every recipient.
    if {str(r.get("party")) for r in rows} == {"R", "D"}:
        def group(code: str, name: str) -> tuple[str, str]:
            values = [r["amount"] for r in rows if r["party"] == code]
            return dollars(sum(values)), f"{len(values)} {name} candidate{'s' if len(values) != 1 else ''}"

        first, first_label = group("R", "Republican")
        second, second_label = group("D", "Democratic")
    top = max(rows, key=lambda r: r["amount"])
    name = top.get("display_name")
    detail = "This total covers only the campaigns tracked here and excludes other committee spending."
    if count > 1 and name and sum(r["amount"] == top["amount"] for r in rows) == 1:
        detail = (f"{name}’s campaign received the most among the {count} tracked here, "
                  f"with {dollars(top['amount'])}. The total excludes the PAC’s other spending.")
    return dict(
        title=title, issue="Campaign finance", period=f"{cycle} election cycle" if cycle else "",
        amount=first, first_label=first_label, second=second, second_label=second_label,
        heading=f"{dollars(total)} in tracked contributions", detail=detail,
        agency="Federal Election Commission", filing=f"Committee ID {committee_id}" if committee_id else "",
        footer="Explore the contributions",
    )


def _state_bill_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    records = payload.get("influence_records")
    if not isinstance(records, list) or not records or not isinstance(records[0], dict):
        return None
    record = records[0]
    try:
        day = date.fromisoformat(str(payload.get("influence_period")))
    except ValueError:
        return None
    # State identifiers recur across sessions. The verified vote and
    # outcome belong only to this specific action on the boating bill.
    if (record.get("bill_id") == "al--SB326" and day == date(2026, 4, 7)
            and record.get("description") == "Carried Over to the Call of the Chair"
            and "anchoring and rafting" in str(record.get("title")).lower()):
        return dict(
            title="Alabama boating bill stalls in the House", issue="Alabama · SB 326",
            period="2026 session", amount="35–0", first_label="Senate vote · March 10",
            second="Did not become law", second_label="House delayed action on April 7",
            heading="What would have changed for boaters?",
            detail="The bill would have let state officials set rules for anchoring boats and "
                   "tying them together on the water. Violations could have drawn fines.",
            agency="Alabama Legislature", filing="Sponsor: Sen. Chris Elliott",
            footer="Explore the bill’s history",
            description="SB 326 passed the Alabama Senate 35–0. The House delayed action on April 7, "
                        "and the proposal to regulate anchoring and rafting did not become law.",
        )
    identifier = str(record.get("identifier") or "").strip()
    title = str(record.get("title") or "").strip()
    if not identifier or not title:
        return None
    chamber = str(payload.get("accountability_entity_name") or "State legislature")
    action = str(record.get("description") or payload.get("influence_type") or "See bill history")
    sponsor = str(record.get("sponsor") or "").strip()
    period = f"{day:%b} {day.day}, {day.year}"
    return dict(
        title=title, issue="State legislation", period="", amount=identifier, first_label=chamber,
        second=period, second_label="Action date", heading="Legislative action", detail=action,
        agency=str(payload.get("source_label") or "OpenStates"), filing=f"Sponsor: {sponsor}" if sponsor else "",
        footer="Explore the bill’s history", description=f"{chamber} · {identifier} · {period} · {action}",
    )


def _insider_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    try:
        day = date.fromisoformat(str(payload.get("transaction_date")))
    except ValueError:
        return None
    count = payload.get("record_count")
    total = payload.get("total_value")
    if not isinstance(count, int) or count < 1 or not isinstance(total, (int, float)) or total <= 0:
        return None
    # Only the footnote to this Form 4 establishes the reason for withholding.
    # A grouped event can contain several transactions from different filings.
    if (payload.get("source_url") == "https://www.sec.gov/Archives/edgar/data/40729/000173825526000006/"
            and day == date(2026, 10, 20) and count == 1 and round(total) == 3_733_552):
        return dict(
            title="Ally Financial withholds shares for taxes", issue="Insider disclosure · Form 4",
            period="Oct 20, 2026", amount="98,329 shares", first_label="Withheld at $37.97 per share",
            second="$3.73 million", second_label="Value of shares withheld",
            heading="Why Ally withheld the shares",
            detail="When Douglas Timmerman’s stock award vested, Ally kept some shares "
                   "to cover his taxes. He still held 379,830 Ally shares directly.",
            agency="SEC Form 4 · Douglas R. Timmerman", filing="Filed Oct 22, 2026",
            footer="Explore the disclosure", headline="Ally Financial withholds 98,329 shares for taxes",
        )
    headline = str(payload.get("headline") or "Insider disclosure")
    filer, _, company = headline.partition(" reported ")
    company = company.partition(" in ")[2].removesuffix(" transactions")
    return dict(
        title=company or headline, issue="Insider disclosure · Form 4",
        period=f"{day:%b} {day.day}, {day.year}", amount=f"${total:,.0f}", first_label="Reported value",
        second=f"{count:,}", second_label="Transaction" if count == 1 else "Transactions",
        heading="Reporting person", detail=filer if company else str(payload.get("summary") or headline),
        agency="SEC Form 4", filing="", footer="Explore the disclosure", headline=headline,
    )


def _court_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    # A docket can have multiple decisions. Only this order supports the
    # 48-hour deadline and stay, even if a later document has the same number.
    if payload.get("source_url") == "https://www.supremecourt.gov/opinions/26pdf/26a476_k537.pdf":
        return dict(
            title="Supreme Court pauses FCC’s 48-hour deadline", issue="U.S. Supreme Court",
            period="Oct 14, 2026", amount="FCC v. Brown", first_label="Campaign advertising rates",
            second="Stay granted", second_label="Fourth Circuit order paused",
            heading="Who gets the lowest TV and radio ad rates?",
            detail="The Court gave the FCC more time to review a challenge. It did not decide "
                   "whether political parties qualify for the same low rates as candidates.",
            agency="Supreme Court of the United States", filing="Case No. 26A476",
            footer="Read the Court’s order",
        )
    case = str(payload.get("case_name") or "").strip()
    court = str(payload.get("court_name") or "").strip()
    if not case or not court:
        return None
    try:
        day = date.fromisoformat(str(payload.get("occurred_at"))[:10])
    except ValueError:
        return None
    return dict(
        title=case, issue="Court record", period=f"{day:%b} {day.day}, {day.year}",
        amount=str(payload.get("label") or "Court update"), first_label="Court activity",
        second=str(payload.get("docket_number") or "See record"), second_label="Docket number",
        heading="From the court record", detail=str(payload.get("summary") or case),
        agency=court, filing="", footer="Read the court record",
    )


def _sec_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    records = payload.get("sec_filings") or []
    if not records or not all(isinstance(row, dict) for row in records):
        return None
    try:
        day = date.fromisoformat(str(payload.get("sec_filing_date")))
    except ValueError:
        return None
    forms = list(dict.fromkeys(str(r["form_type"]) for r in records if r.get("form_type")))
    if not forms:
        return None
    company = str(payload.get("accountability_entity_name") or "Public company")
    count = len(records)
    kinds = ", ".join(forms)
    copy = dict(title=company, issue="SEC disclosure", period=f"{day:%b} {day.day}, {day.year}", date_prefix="Filed ",
                amount=str(count), first_label="Filing" if count == 1 else "Filings",
                second=kinds, second_label="Form type" if len(forms) == 1 else "Form types",
                heading="What was filed", detail=str(payload.get("summary") or f"{company} filed {kinds} with the SEC."),
                agency="U.S. Securities and Exchange Commission", filing="EDGAR",
                footer="Explore the SEC filing" if count == 1 else "Explore the SEC filings",
                headline=f"{company} · SEC {kinds}")
    # Amounts and purpose are verified for this accession only. Never infer
    # bond terms from a form type or apply them to an entire mixed batch.
    if (count == 1 and records[0].get("accession_number") == "0000885725-26-000076"
            and kinds == "8-K" and day == date(2026, 11, 20)):
        copy.update(title="Boston Scientific prices two bond offerings", issue="SEC filing · Form 8-K",
                    amount="$3 billion", first_label="Boston Scientific", second="€4.25 billion",
                    second_label="AMS Europe, its finance subsidiary", heading="What the money is for",
                    detail="Boston Scientific plans to use the proceeds to help pay for its acquisition "
                           "of Penumbra. It also agreed to guarantee the euro bonds.",
                    filing="NYSE · BSX", headline="Boston Scientific prices $3 billion and €4.25 billion in bonds")
    return copy


def _financial_share_svg(copy: dict[str, str]) -> str:
    def fit(key: str, limit: int) -> str:
        value = " ".join(copy[key].split())
        if len(value) > limit:
            value = value[:limit - 1].rsplit(" ", 1)[0] + "…"
        return escape(value)

    snapshot = copy.get("layout") == "snapshot"
    divider = 480
    paired = "first_label" in copy
    forecast = copy["issue"] in {"Market forecast", "Forecast change"}
    if "status" in copy or "counts" in copy or paired:
        footer = copy.get("footer", "Explore the full disclosure")
        width = 70 if copy["issue"].startswith("SEC ") or copy["issue"] == "Passed the Senate" else 73
        if copy["issue"] in {"Trade disclosure", "Promise tracker", "Signed into law"}:
            width = 75
        if copy["issue"] in {"Committee records", "Committee referral"} or forecast:
            width = 77
        if copy["issue"] in {"Bill sponsorship", "Sent to the president", "Passed Congress", "Bill introduced"}:
            width = 78
        lines = textwrap.wrap(copy["detail"], width=width if paired else 67)
        if len(lines) > 2:
            lines[1] = lines[1].rstrip(" .,") + "…"
        detail = "".join(
            f'<text x="60" y="{412 + i * 34}" font-size="{25 if len(line) > 70 else 26}">{escape(line)}</text>'
            for i, line in enumerate(lines[:2])
        )
        if paired:
            divider = 570
            right = fit("filing", 24 if snapshot else 58 if forecast else 34)
            second_size = min(49, (640 if snapshot else 700) // min(27, len(copy["second"])))
            band = f'''
  <text x="94" y="302" font-size="24" fill="#5D4C24">{fit("first_label", 36)}</text>
  <text x="610" y="259" font-size="{second_size}" font-weight="bold">{fit("second", 27)}</text>
  <text x="610" y="302" font-size="{22 if len(copy['second_label']) > 36 else 24}" fill="#5D4C24">{fit("second_label", 38)}</text>'''
        elif "counts" in copy:
            divider = 355
            right = fit("filing", 20)
            band = f'''
  <text x="385" y="249" font-size="23" fill="#5D4C24">{fit("trade_date", 20)}</text>
  <text x="385" y="292" font-size="{min(27, 600 // len(copy["counts"]))}" font-weight="bold">{escape(copy["counts"])}</text>
  <path d="M777 230V301" stroke="#D7BC69" stroke-width="2"/>
  <text x="806" y="249" font-size="23" fill="#5D4C24">Amount per trade</text>
  <text x="806" y="292" font-size="{min(27, 465 // max(1, len(copy["price"])))}" font-weight="bold">{fit("price", 28)}</text>'''
        else:
            right = fit("status", 20)
            band = f'''
  <text x="515" y="249" font-size="24" fill="#5D4C24">{fit("label", 30)}</text>
  <text x="515" y="292" font-size="28" font-weight="bold">{fit("beneficiary", 31)}</text>'''
        body = f'''{band}
  <text x="60" y="373" font-size="29" font-weight="bold">{fit("heading", 45)}</text>
  {detail}
  <path d="M60 472H1140" stroke="#E6E0D4" stroke-width="2"/>
  <text x="60" y="511" font-size="22" fill="#4A5360">{escape(copy.get("source_label", "Source"))}: {fit("agency", 51)}</text>
  <text x="1140" y="511" text-anchor="end" font-size="22">{right}</text>'''
    elif "award" in copy:
        footer = "Explore the contract details"
        purpose = textwrap.wrap(copy["purpose"], width=29)
        if len(purpose) > 2:
            purpose[1] = purpose[1].rstrip(" .,") + "…"
        purpose_text = "".join(
            f'<text x="515" y="{287 if len(purpose) == 1 else 269 + i * 31}" font-size="{29 if len(purpose) == 1 and len(line) < 25 else 24}" font-weight="bold">{escape(line)}</text>'
            for i, line in enumerate(purpose[:2])
        )
        body = f'''
  <text x="515" y="237" font-size="23" fill="#5D4C24">What the contract covers</text>
  {purpose_text}
  <text x="60" y="375" font-size="23" fill="#4A5360">Awarding agency</text>
  <text x="60" y="417" font-size="26" font-weight="bold">{fit("agency", 29)}</text>
  <text x="610" y="375" font-size="23" fill="#4A5360">{copy["date_label"]}</text>
  <text x="610" y="417" font-size="{24 if len(copy["dates"]) > 30 else 26}" font-weight="bold">{fit("dates", 36)}</text>
  <path d="M60 449H1140" stroke="#E6E0D4" stroke-width="2"/>
  <text x="60" y="490" font-size="22" fill="#4A5360">Source: USAspending.gov</text>
  <text x="1140" y="490" text-anchor="end" font-size="22" fill="#4A5360">{"Award ID  " if copy["award"] else ""}{fit("award", 40)}</text>'''
    else:
        footer = "Explore the full disclosure"
        lines = textwrap.wrap(copy["detail"], width=66)
        if len(lines) > 3:
            lines[2] = lines[2].rstrip(" .;,") + "…"
        detail = "".join(
            f'<text x="60" y="{412 + i * 34}" font-size="26">{escape(line)}</text>'
            for i, line in enumerate(lines[:3])
        )
        body = f'''
  <text x="518" y="259" font-size="29" font-weight="bold">{escape(copy["label"])}</text>
  <text x="518" y="296" font-size="25" fill="#5D4C24">{fit("dates", 36)}</text>
  <text x="60" y="373" font-size="29" font-weight="bold">{escape(copy["heading"])}</text>
  {detail}
  <text x="60" y="517" font-size="21" fill="#4A5360">Source: Federal Lobbying Disclosure Act filing · {fit("client", 36)}</text>'''
    title_limit = {"Sent to the president": 54, "Passed Congress": 55}.get(copy["issue"], 52)
    title_size = min(55, 1860 // min(len(copy["title"]), title_limit))
    if (copy.get("client") or copy.get("recipient") or "").isupper():
        title_size = min(title_size, 1520 // min(len(copy["title"]), 52))
    amount_size = min(60, (380 if "counts" in copy else 535) // len(copy["amount"]))
    filed = "counts" in copy or "date_prefix" in copy
    if paired:
        amount_size = min(49, 650 // min(27, len(copy["amount"])))
    period = (copy.get("date_prefix", "Filed ") if filed and copy["period"] else "") + fit("period", 26 if forecast else 19)
    title_svg = f'<text x="60" y="172" font-family="DejaVu Serif" font-size="{title_size}">{fit("title", title_limit)}</text>'
    if snapshot and len(copy["title"]) > 49:
        rows = textwrap.wrap(copy["title"], width=51, max_lines=2, placeholder="…")
        title_svg = "".join(
            f'<text x="60" y="{144 + i * 40}" font-family="DejaVu Serif" font-size="35">{escape(line)}</text>'
            for i, line in enumerate(rows)
        )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" font-family="DejaVu Sans" fill="#171E2A">
  <rect width="1200" height="630" fill="#F9F6EF"/>
  <rect width="1200" height="10" fill="#DFB33F"/>
  <rect x="60" y="33" width="52" height="50" fill="#EDC457"/>
  <text x="86" y="67" text-anchor="middle" font-size="24" font-weight="bold">{escape(PUBLIC_APP_MARK)}</text>
  <text x="130" y="68" font-size="28" font-weight="bold">{escape(PUBLIC_APP_NAME)}</text>
  <rect x="530" y="33" width="{260 if forecast else 380}" height="50" fill="#EDE8DD"/>
  <text x="{660 if forecast else 720}" y="66" text-anchor="middle" font-size="22">{fit("issue", 28)}</text>
  <text x="1140" y="66" text-anchor="end" font-size="{20 if filed or len(period) > 15 else 23}">{period}</text>
  <path d="M60 104H1140" stroke="#E6E0D4" stroke-width="2"/>
  {title_svg}
  <rect x="60" y="205" width="1080" height="121" fill="#F6E8B8"/>
  <rect x="60" y="205" width="8" height="121" fill="#DEB03D"/>
  <text x="94" y="{259 if paired else 286}" font-size="{amount_size}" font-weight="bold">{fit("amount", 27)}</text>
  <path d="M{divider} 230V301" stroke="#D7BC69" stroke-width="2"/>
  {body}
  <rect y="536" width="1200" height="94" fill="#171F2C"/>
  <text x="60" y="594" font-size="33" font-weight="bold" fill="#FAF7F0">{footer}</text>
  <rect x="735" y="554" width="405" height="58" fill="#EDC65D"/>
  <text x="937" y="592" text-anchor="middle" font-size="26">Visit politicsgram.com →</text>
</svg>'''


def _snapshot_share_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    kind = payload.get("event_type")
    if kind in _PROMISE_EVENTS and _promise_share_copy(payload):
        return None
    if kind in {"forecast_opened", "forecast_movement"} and _forecast_share_copy(payload):
        return None
    if kind == "petition_launched" and _petition_launch_copy(payload):
        return None
    if payload.get("id") in {_KIM_COMMITTEE_EVENT, _BOFA_COMPLAINT_EVENT}:
        return None
    if kind == "anomaly_detected" and _trade_timing_share_copy(payload):
        return None
    if kind in {
        *_PROMISE_EVENTS, *PREFERENCE_EVENT_TYPES["forecasts"], *PREFERENCE_EVENT_TYPES["petitions"],
        "sanctions_match", "regulatory_comment", "closed_influence_loop", "consumer_complaint_spike",
        "anomaly_detected", "member_vote", "political_donation", "bill_vetoed",
    }:
        return snapshot_card(payload)
    return None


_SHARE_WRITERS = {
    "petition_launched": _petition_launch_copy,
    **dict.fromkeys(_PROMISE_EVENTS, _promise_share_copy),
    **dict.fromkeys(("forecast_opened", "forecast_movement"), _forecast_share_copy),
    "health_safety_alert": _fda_report_copy,
    "anomaly_detected": _trade_timing_share_copy,
    "emissions_report": _emissions_share_copy,
    "fara_registration_batch": _fara_share_copy,
    "product_recall": _recall_share_copy,
    "donation_batch": _donation_share_copy,
    "state_bill_update": _state_bill_share_copy,
    "major_insider_trade": _insider_share_copy,
    "major_court_event": _court_share_copy,
    "sec_filing_batch": _sec_share_copy,
    "congressional_trade_batch": _trade_share_copy,
    "enforcement_action": _enforcement_share_copy,
    "lobbying_filing": _lobbying_share_copy,
    "government_contract_award": _contract_share_copy,
    "bill_committee": _committee_referral_share_copy,
    "bill_introduced": _introduction_share_copy,
    **dict.fromkeys(_PASSAGE_EVENTS, _passage_share_copy),
    "bill_sent_to_president": _presentation_share_copy,
    "bill_enacted": _enactment_share_copy,
    "member_sponsored": _sponsorship_share_copy,
}


def _share_card_copy(payload: dict[str, Any]) -> dict[str, str] | None:
    """Both formats use the same editorial overrides and snapshot safeguards."""
    if payload.get("id") == _BOFA_COMPLAINT_EVENT:
        return _BOFA_COMPLAINT_CARD
    if payload.get("id") == _KIM_COMMITTEE_EVENT:
        return _KIM_TIMELINE
    writer = _SHARE_WRITERS.get(payload.get("event_type"))
    if writer and (copy := writer(payload)):
        return copy
    if payload.get("event_type") not in {"bill_vetoed", "member_vote"} and _share_is_legislation(payload):
        return None
    return snapshot_card(payload)


def _instagram_copy(payload: dict[str, Any]) -> dict[str, Any]:
    if payload["event_type"] == "roll_call_vote" and (vote := _roll_call_copy(payload)):
        chamber = vote["chamber"]
        roll = payload.get("vote_roll_number")
        return dict(vote, issue=f"{chamber} vote", period=vote["bill"],
                    agency=f"U.S. {chamber}" if chamber in {"Senate", "House"} else "U.S. Congress",
                    filing=f"Roll call {roll}" if roll else "", footer="Explore the vote")
    if copy := _share_card_copy(payload):
        return copy
    return dict(issue=payload.get("label") or "Legislation", title=payload["bill_title"],
                amount=payload["bill_display"], first_label="Bill",
                second=payload.get("bill_current_status") or "See record", second_label="Current status",
                heading="Latest action", detail=_share_legislation_action(payload),
                agency=payload.get("source_label") or "Congress.gov", footer="Read the bill")


def _system_event_share_svg(payload: dict[str, Any]) -> str:
    """Build an event-specific data poster that stays legible in social previews."""
    if PUBLIC_APP_NAME == "PoliticsGram":
        if payload.get("event_type") == "roll_call_vote":
            return _roll_call_share_svg(payload)
        if copy := _share_card_copy(payload):
            return _financial_share_svg(copy)
        return _legislation_share_svg(payload)
    content = _share_poster_content(payload)
    accent = content["accent"]
    entity = escape(textwrap.shorten(content["entity"], width=54, placeholder="…"))
    eyebrow = escape(textwrap.shorten(content["eyebrow"], width=44, placeholder="…"))
    hero = escape(textwrap.shorten(content["hero"], width=30, placeholder="…"))
    descriptor = escape(textwrap.shorten(content["descriptor"], width=54, placeholder="…"))
    hero_size = 106 if len(content["hero"]) <= 8 else 82 if len(content["hero"]) <= 15 else 62
    detail_lines = textwrap.wrap(content["detail"], width=65, break_long_words=True, break_on_hyphens=False)
    if len(detail_lines) > 2:
        detail_lines = detail_lines[:2]
        detail_lines[-1] = detail_lines[-1].rstrip(" .") + "…"
    detail_text = "".join(
        f'<text x="72" y="{468 + index * 35}" fill="#CBD5E1" font-size="27" '
        f'font-family="Arial, Helvetica, sans-serif" font-weight="600">{escape(line)}</text>'
        for index, line in enumerate(detail_lines)
    )
    issue_title = escape(textwrap.shorten(content["issue"], width=34, placeholder="…"))
    source = escape(textwrap.shorten(content["source"], width=34, placeholder="…"))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <defs>
    <linearGradient id="background" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#080C13"/><stop offset="1" stop-color="#141C2A"/>
    </linearGradient>
    <radialGradient id="glow" cx="78%" cy="28%" r="58%">
      <stop offset="0" stop-color="{accent}" stop-opacity="0.18"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="1200" height="630" fill="url(#background)"/>
  <rect width="1200" height="630" fill="url(#glow)"/>
  <rect width="1200" height="9" fill="{accent}"/>
  <rect x="72" y="55" width="66" height="66" rx="12" fill="{accent}"/>
  <text x="107" y="108" text-anchor="middle" fill="#090D14" font-size="24" font-family="Georgia, serif" font-weight="700">{escape(PUBLIC_APP_MARK)}</text>
  <text x="158" y="82" fill="#F8FAFC" font-size="27" font-family="Arial, Helvetica, sans-serif" font-weight="700">{escape(PUBLIC_APP_NAME)}</text>
  <text x="158" y="111" fill="#94A3B8" font-size="17" font-family="Arial, Helvetica, sans-serif">Official data · linked to the public record</text>
  <rect x="782" y="66" width="346" height="40" rx="20" fill="{accent}" fill-opacity="0.13" stroke="{accent}" stroke-opacity="0.55"/>
  <text x="955" y="92" text-anchor="middle" fill="{accent}" font-size="14" font-family="Arial, Helvetica, sans-serif" font-weight="700" letter-spacing="1.4">{eyebrow}</text>
  <text x="72" y="194" fill="#E2E8F0" font-size="32" font-family="Arial, Helvetica, sans-serif" font-weight="700">{entity}</text>
  <text x="72" y="340" fill="#F8FAFC" font-size="{hero_size}" font-family="Arial, Helvetica, sans-serif" font-weight="800" letter-spacing="-2">{hero}</text>
  <text x="76" y="392" fill="{accent}" font-size="25" font-family="Arial, Helvetica, sans-serif" font-weight="800" letter-spacing="2.2">{descriptor}</text>
  {detail_text}
  <line x1="72" y1="546" x2="1128" y2="546" stroke="#334155"/>
  <text x="72" y="584" fill="#94A3B8" font-size="18" font-family="Arial, Helvetica, sans-serif">{issue_title} · Source: {source}</text>
  <text x="1128" y="584" text-anchor="end" fill="{accent}" font-size="20" font-family="Arial, Helvetica, sans-serif" font-weight="700">{escape(urlsplit(PUBLIC_WEB_ORIGIN).netloc)}</text>
</svg>'''


def _system_event_share_urls(row: SystemEvent, *, snapshot: bool = False) -> tuple[str, str, str]:
    encoded_id = quote(row.event_key, safe="")
    share_url = f"{PUBLIC_API_ORIGIN}/feed/government/{encoded_id}/preview"
    destination_url = f"{PUBLIC_WEB_ORIGIN}/?system={encoded_id}"
    version = int((row.published_at or row.updated_at or row.occurred_at).timestamp())
    card_version = 40 if PUBLIC_APP_NAME == "PoliticsGram" else 3
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "roll_call_vote":
        card = _HOUSE_VOTE_CARDS.get(row.event_key)
        card_version = card.version if card else 6
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "lobbying_filing":
        card_version = 7
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "government_contract_award":
        card_version = 8
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "enforcement_action":
        card_version = 9
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "congressional_trade_batch":
        card_version = 10
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "sec_filing_batch":
        card_version = 11
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "major_court_event":
        card_version = 12
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "major_insider_trade":
        card_version = 13
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "state_bill_update":
        card_version = 14
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "donation_batch":
        card_version = 15
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "product_recall":
        card_version = 16
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "fara_registration_batch":
        card_version = 17
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "emissions_report":
        card_version = 18
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "anomaly_detected":
        card_version = 19
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _KIM_COMMITTEE_EVENT:
        card_version = 20
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "health_safety_alert":
        card_version = 21
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _BOFA_COMPLAINT_EVENT:
        card_version = 22
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "forecast_opened":
        card_version = 23
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _LAWLER_STATUS_EVENT:
        card_version = 24
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "petition_launched":
        card_version = 25
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "forecast_movement":
        card_version = 26
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _NUNN_BATCH_EVENT:
        card_version = 27
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _MURPHY_EVIDENCE_EVENT:
        card_version = 28
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _STEIL_SPONSORSHIP_EVENT:
        card_version = 29
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _BATTERY_LAW_EVENT:
        card_version = 30
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _DENTAL_PRESENTATION_EVENT:
        card_version = 31
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _RAILCAR_PASSAGE_EVENT:
        card_version = 32
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _HOUSE_FARM_EVENT:
        card_version = 33
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _SENATE_RX_EVENT:
        card_version = 34
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _GROUND_STOP_EVENT:
        card_version = 35
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_key == _CREATE_AI_REFERRAL_EVENT:
        card_version = 36
    if PUBLIC_APP_NAME == "PoliticsGram" and card_version == 40 and row.event_type in LEGISLATION_EVENT_TYPES:
        card_version = 41
    if snapshot and PUBLIC_APP_NAME == "PoliticsGram":
        card_version = 40
    image_url = f"{PUBLIC_API_ORIGIN}/feed/government/{encoded_id}/image.png?v={version}&card={card_version}"
    return share_url, destination_url, image_url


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
    roll_call_items: list[tuple[tuple[int, int, str, int], dict[str, Any]]] = []
    for row, item in zip(rows, items):
        if row.source_type == "roll_call_vote":
            match = re.fullmatch(
                r"(\d+):(\d+):(house|senate|congress):(\d+)",
                str(row.source_record_id or ""),
            )
            if match is not None:
                congress, session, chamber, roll_number = match.groups()
                roll_call_items.append(((int(congress), int(session), chamber, int(roll_number)), item))
    roll_call_filters = []
    for congress, session, chamber, roll_number in {identity for identity, _ in roll_call_items}:
        session_filter = (
            or_(Vote.vote_session == 0, Vote.vote_session.is_(None))
            if session == 0
            else Vote.vote_session == session
        )
        roll_call_filters.append(and_(
            Vote.congress == congress,
            Vote.chamber == chamber,
            Vote.roll_number == roll_number,
            session_filter,
        ))
    votes_by_identity: dict[tuple[int, int, str, int], Vote] = {}
    if roll_call_filters:
        for vote in db.query(Vote).filter(or_(*roll_call_filters)).all():
            identity = (
                vote.congress,
                int(vote.vote_session or 0),
                vote.chamber,
                vote.roll_number,
            )
            votes_by_identity[identity] = vote
    for identity, item in roll_call_items:
        vote = votes_by_identity.get(identity)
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
    engagement = _engagement_map(db, [item["id"] for item in items], user)
    for item in items:
        item.update(engagement[item["id"]])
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
    suppression_reasons: dict[str, dict[str, int]] = {}
    for source_type, reason, count in (
        db.query(SystemEvent.source_type, SystemEvent.suppression_reason, func.count(SystemEvent.id))
        .filter(
            SystemEvent.publish_state == "suppressed",
            SystemEvent.suppression_reason.isnot(None),
        )
        .group_by(SystemEvent.source_type, SystemEvent.suppression_reason)
        .all()
    ):
        suppression_reasons.setdefault(source_type, {})[str(reason)] = int(count or 0)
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
        event_last_seen = metrics.pop("last_seen")
        reconciled_at = _aware(control.last_reconciled_at) if control and control.last_reconciled_at else None
        effective_last_seen = reconciled_at or event_last_seen
        event_driven = source_type in EVENT_DRIVEN_SOURCE_TYPES
        hours = round(max(0.0, (now - effective_last_seen).total_seconds() / 3600), 1) if effective_last_seen else None
        if control and control.is_paused:
            health = "paused"
        elif metrics["failed"]:
            health = "attention"
        elif event_driven:
            health = "event_driven"
        elif hours is None or hours > 168:
            health = "stale"
        elif hours > 48:
            health = "delayed"
        else:
            health = "healthy"
        result.append({
            **metrics,
            "suppression_reasons": suppression_reasons.get(source_type, {}),
            # ``last_seen_at`` remains the effective freshness timestamp for
            # compatibility with older admin clients.
            "last_seen_at": _iso(effective_last_seen) if effective_last_seen else None,
            "last_event_seen_at": _iso(event_last_seen) if event_last_seen else None,
            "last_reconciled_at": _iso(reconciled_at) if reconciled_at else None,
            "hours_since_seen": hours,
            "health": health,
            "monitoring_mode": "event_driven" if event_driven else "scheduled",
            "is_paused": bool(control.is_paused) if control else False,
            "daily_publish_cap": control.daily_publish_cap if control else None,
            "control_updated_at": _iso(control.updated_at) if control and control.updated_at else None,
        })
    priority = {"attention": 0, "stale": 1, "delayed": 2, "paused": 3, "healthy": 4, "event_driven": 5}
    return sorted(result, key=lambda row: (priority[row["health"]], row["source_label"].lower()))


def _bill_action_summary_expression(db: Session, row):
    if db.get_bind().dialect.name == "sqlite":
        summary = func.json_extract(row.payload_json, "$.summary")
    else:
        summary = cast(row.payload_json, JSON)["summary"].as_string()
    normalized = func.lower(func.trim(summary))
    return case(
        *((normalized.startswith(prefix), func.trim(func.substr(normalized, len(prefix) + 1)))
          for prefix in BILL_ACTION_SUMMARY_PREFIXES),
        else_=normalized,
    )


def _published_system_event_query(
    db: Session,
    *,
    user: User | None,
    issue_slug: str | None,
    feed_type: GovernmentFeedType,
    guest_hidden_types: list[str] | None = None,
):
    query = db.query(SystemEvent).filter(SystemEvent.publish_state == "published")
    # Keep legacy public IDs addressable. Only the earliest published copy of
    # an identical bill action participates in feed pagination.
    duplicate = aliased(SystemEvent)
    earlier_copy = exists().where(and_(
        duplicate.source_type == "bill_action",
        duplicate.publish_state == "published",
        duplicate.bill_id == SystemEvent.bill_id,
        duplicate.event_type == SystemEvent.event_type,
        duplicate.occurred_at == SystemEvent.occurred_at,
        duplicate.id < SystemEvent.id,
        _bill_action_summary_expression(db, duplicate) == _bill_action_summary_expression(db, SystemEvent),
    ))
    query = query.filter(or_(SystemEvent.source_type != "bill_action", ~earlier_copy))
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
            "major_insider_trade", "health_safety_alert", "consumer_complaint_spike", "major_court_event",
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
    ranking_token: datetime | None = Query(None),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return published durable events, unseen first and publication-newest first.

    Authenticated pagination uses a fixed ranking token so impressions written
    during the visit cannot reshuffle later offset pages and skip events.
    """
    effective_ranking_token = ranking_token or (datetime.now(timezone.utc) if user is not None else None)
    query = _published_system_event_query(
        db,
        user=user,
        issue_slug=issue_slug,
        feed_type=feed_type,
        guest_hidden_types=_normalize_hidden_types([value for value in (hidden_types or "").split(",") if value]) if user is None else None,
    )
    order_columns = []
    if user is not None and effective_ranking_token is not None:
        previously_seen = exists().where(and_(
            FeedImpression.user_id == user.id,
            FeedImpression.item_key == literal("government:") + SystemEvent.event_key,
            FeedImpression.first_seen_at <= effective_ranking_token,
        ))
        order_columns.append(case((previously_seen, 1), else_=0).asc())
    query = query.order_by(
        *order_columns,
        func.coalesce(SystemEvent.published_at, SystemEvent.occurred_at).desc(),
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
        "ranking_token": _iso(effective_ranking_token) if effective_ranking_token else None,
    }


@router.get("/{event_id}", response_model=GovernmentFeedEvent)
def get_government_feed_event(
    event_id: str,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return one published update for stable permalinks and focused views."""
    row = _published_event_or_404(db, event_id)
    return _hydrate_published_events(db, [row], user)[0]


def _share_image_payload(db: Session, row: SystemEvent) -> dict[str, Any]:
    is_roll_call = PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "roll_call_vote"
    payload = _hydrate_published_events(db, [row], None)[0] if is_roll_call else _system_event_payload(row)
    if row.bill_id and not is_roll_call:
        bill = db.query(Bill).filter(Bill.bill_id == row.bill_id).first()
        if bill is not None:
            payload["bill_title"] = bill.title or payload.get("bill_title")
            payload["bill_summary"] = _feed_bill_summary(bill)
            current_status, _ = bill_lifecycle_context(bill.status_bucket, bill.bill_type)
            payload["bill_current_status"] = current_status
            payload["bill_latest_action"] = bill.latest_action_text or payload.get("summary")
    return payload


@router.get("/{event_id}/instagram.jpg", include_in_schema=False)
def get_government_feed_instagram_image(event_id: str, db: Session = Depends(get_db)):
    """Render a public feed portrait on demand. This endpoint never publishes."""
    return _native_card(event_id, db, "instagram")


@router.get("/{event_id}/x.png", include_in_schema=False)
def get_government_feed_x_image(event_id: str, db: Session = Depends(get_db)):
    """Return the native X attachment without publishing or changing link previews."""
    return _native_card(event_id, db, "x")


@router.get("/{event_id}/tiktok.jpg", include_in_schema=False)
def get_government_feed_tiktok_image(event_id: str, db: Session = Depends(get_db)):
    """Return a public photo attachment. No publication or scheduling side effects."""
    return _native_card(event_id, db, "tiktok")


def _native_card(event_id: str, db: Session, platform: Literal["instagram", "x", "tiktok"]):
    if PUBLIC_APP_NAME != "PoliticsGram":
        raise HTTPException(status_code=404, detail="Card not found")
    row = _published_event_or_404(db, event_id)
    if row.event_type not in get_args(GovernmentFeedEvent.model_fields["event_type"].annotation):
        raise HTTPException(status_code=404, detail="Card not found")
    if event_id == "roll-call:119:2:senate:317" and row.event_type == "roll_call_vote":
        asset = {
            "instagram": "senate-317.jpg",
            "x": "roll-call-317-x.png",
            "tiktok": "roll-call-317-tiktok.jpg",
        }[platform]
        content = (Path(__file__).with_name("share_assets") / asset).read_bytes()
    else:
        payload = _share_image_payload(db, row)
        render = {"instagram": render_portrait, "x": render_landscape, "tiktok": render_tiktok}[platform]
        content = render(_instagram_copy(payload), payload)
    media_type = "image/png" if platform == "x" else "image/jpeg"
    return Response(content, media_type=media_type, headers={
        "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex, nofollow",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/{event_id}/image.png", include_in_schema=False)
def get_government_feed_share_image(event_id: str, db: Session = Depends(get_db)):
    row = _published_event_or_404(db, event_id)
    payload = _share_image_payload(db, row)
    content, media_type = _svg_to_png(_system_event_share_svg(payload))
    return Response(content=content, media_type=media_type, headers={
        "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/{event_id}/preview", response_class=HTMLResponse, include_in_schema=False)
def get_government_feed_share_preview(event_id: str, db: Session = Depends(get_db)):
    """Serve crawler-readable metadata, then send browsers to the exact update."""
    row = _published_event_or_404(db, event_id)
    payload = _system_event_payload(row)
    snapshot = _snapshot_share_copy(payload) if PUBLIC_APP_NAME == "PoliticsGram" else None
    share_url, destination_url, image_url = _system_event_share_urls(row, snapshot=bool(snapshot))
    if snapshot:
        payload["headline"] = snapshot["title"]
        payload["summary"] = (
            f'{snapshot["amount"]} · {snapshot["first_label"]} · '
            f'{snapshot["second"]} · {snapshot["second_label"]}. {snapshot["detail"]}'
        )
    if (PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "roll_call_vote"
            and row.event_key in _HOUSE_VOTE_CARDS):
        payload = _hydrate_published_events(db, [row], None)[0]
        if card := _house_vote_card(payload):
            yea, nay, absent = card.tally
            payload["headline"] = card.title
            payload["summary"] = f"{card.bill} · House vote {yea}–{nay} · {absent} not voting. {card.detail}"
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "bill_committee":
        copy = _committee_referral_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'{copy["amount"]} · {copy["period"]} · {copy["first_label"]}. '
                                  f'{copy["second_label"]}. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "bill_introduced":
        copy = _introduction_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'H.R. 11617 · {copy["period"]} · The FAA would brief Congress within '
                                  f'{copy["second"]} after a nationwide ground stop lasting at least '
                                  f'{copy["amount"]} ends. Weather-related stops would be excluded.')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "bill_passed_senate":
        copy = _passage_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'S. 527 · {copy["period"]} · Reports due within {copy["amount"]} and '
                                  f'{copy["second"]} of enactment. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "bill_passed_house":
        copy = _passage_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'{copy["second"]} · {copy["period"]} · {copy["amount"]} '
                                  f'{copy["first_label"]}. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type in {"bill_passed_congress", "bill_sent_to_president"}:
        copy = _passage_share_copy(payload) if row.event_type == "bill_passed_congress" else _presentation_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'{copy["amount"]} · {copy["period"]} · {copy["second"]} '
                                  f'{copy["second_label"].lower()}. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "bill_enacted":
        copy = _enactment_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'{copy["amount"]} · {copy["first_label"]} · {copy["period"]} · '
                                  f'{copy["second_label"]}: {copy["second"]}. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "member_sponsored":
        copy = _sponsorship_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = (f'{copy["amount"]} · {copy["first_label"]} · '
                                  f'{copy["second"]} advance notice proposed. {copy["detail"]}')
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type in PREFERENCE_EVENT_TYPES["petitions"]:
        if payload.get("petition_path") and re.fullmatch(r"/act/petitions/\d+", payload["petition_path"]):
            destination_url = PUBLIC_WEB_ORIGIN + payload["petition_path"]
        copy = _petition_launch_copy(payload) if row.event_type == "petition_launched" else None
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = f'{copy["period"]} · Signature goal: {copy["amount"]}. {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type in _PROMISE_EVENTS:
        copy = _promise_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            metric = copy["second"] if row.event_type == "promise_created" else copy["amount"]
            if row.event_type == "promise_evidence_added":
                metric += f' · Pledge rating at entry: {copy["second"]}'
            payload["summary"] = f'{copy["period"]} · {metric} · {copy["first_label"]}. {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type in {"forecast_opened", "forecast_movement"}:
        copy = _forecast_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = f'{copy["amount"]} · {copy["second"]} · {copy["period"]} · Polymarket. {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "anomaly_detected":
        copy = _trade_timing_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = f'{copy["amount"]} · {copy["second"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "emissions_report":
        copy = _emissions_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = copy["description"]
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "fara_registration_batch":
        copy = _fara_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = copy["description"]
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "product_recall":
        copy = _recall_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = f'{copy["description"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "donation_batch":
        copy = _donation_share_copy(payload)
        if copy:
            payload["headline"] = f'{copy["title"]} · {copy["heading"]}'
            payload["summary"] = f'{copy["period"]} · {copy["detail"]}'.lstrip(" ·")
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "state_bill_update":
        copy = _state_bill_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = copy["description"]
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "major_insider_trade":
        copy = _insider_share_copy(payload)
        if copy:
            payload["headline"] = copy["headline"]
            payload["summary"] = f'{copy["amount"]} · {copy["second"]} {copy["second_label"].lower()} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "major_court_event":
        copy = _court_share_copy(payload)
        if copy:
            payload["headline"] = copy["title"]
            payload["summary"] = f'{copy["amount"]} · {copy["second"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "sec_filing_batch":
        copy = _sec_share_copy(payload)
        if copy:
            payload["headline"] = copy["headline"]
            payload["summary"] = f'{copy["issue"]} · {copy["period"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "congressional_trade_batch":
        copy = _trade_share_copy(payload)
        if copy:
            payload["headline"] = f'{copy["title"]} · {copy["amount"]}'
            payload["summary"] = f'{copy["counts"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "enforcement_action":
        copy = _enforcement_share_copy(payload)
        if copy:
            suffix = f' · {copy["amount"]}' if copy["amount"].startswith("$") else ""
            payload["headline"] = copy["title"] + suffix
            payload["summary"] = f'{copy["agency"]} · {copy["status"]} · {copy["detail"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "government_contract_award":
        copy = _contract_share_copy(payload)
        if copy:
            payload["headline"] = f'{copy["title"]} · {copy["amount"]}'
            payload["summary"] = f'{copy["agency"]} · {copy["purpose"]} · {copy["dates"]}'
    if PUBLIC_APP_NAME == "PoliticsGram" and row.event_type == "lobbying_filing":
        copy = _lobbying_share_copy(payload)
        if copy:
            payload["headline"] = f'{copy["title"]} · {copy["amount"]}'
            payload["summary"] = f'{copy["period"]} · {copy["detail"]}' if copy["period"] else copy["detail"]
    title = escape(" ".join(str(payload.get("headline") or "Official civic update").split()), quote=True)
    raw_summary = " ".join(str(payload.get("summary") or "Source-linked official update.").split())
    description = escape(textwrap.shorten(raw_summary, width=240, placeholder="…"), quote=True)
    source_label = escape(str(payload.get("source_label") or row.source_label), quote=True)
    source_url = escape(str(payload.get("source_url") or row.source_url), quote=True)
    escaped_share_url = escape(share_url, quote=True)
    escaped_destination = escape(destination_url, quote=True)
    escaped_image_url = escape(image_url, quote=True)
    brand = escape(PUBLIC_APP_NAME, quote=True)
    redirect_script = json.dumps(destination_url)
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,follow">
<title>{title} | {brand}</title><link rel="canonical" href="{escaped_share_url}">
<meta property="og:type" content="article"><meta property="og:site_name" content="{brand}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{description}">
<meta property="og:url" content="{escaped_share_url}"><meta property="og:image" content="{escaped_image_url}">
<meta property="og:image:secure_url" content="{escaped_image_url}"><meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{brand} preview card for {title}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}"><meta name="twitter:image" content="{escaped_image_url}">
<script>window.location.replace({redirect_script});</script></head>
<body style="margin:0;background:#090d14;color:#f8fafc;font:16px/1.6 system-ui,sans-serif">
<main style="max-width:760px;margin:8vh auto;padding:32px"><p style="color:#e2b714;font-weight:700">Official civic update</p>
<h1>{title}</h1><p>{description}</p><p>Source: <a style="color:#f4d34a" href="{source_url}">{source_label}</a></p>
<p><a style="color:#f4d34a;font-weight:700" href="{escaped_destination}">Continue to this update on {brand}</a></p></main>
</body></html>''', headers={
        "Cache-Control": "public, max-age=300, stale-while-revalidate=3600",
        "X-Content-Type-Options": "nosniff",
    })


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
    engagement = _comment_engagement_map(db, [row.id for row in rows], user)
    return [
        {
            "id": row.id,
            "body": row.body,
            "created_at": row.created_at,
            "author": {"display_name": row.author.display_name or row.author.email.split("@", 1)[0]},
            **engagement[row.id],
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

