"""Read-only official government events for the unified civic Feed.

The feed is projected from canonical Congress records instead of copying rows
into a second "post" table. BillAction, Action, and MemberVote already have
stable natural identities, so their IDs provide deterministic deduplication and
new sync results become visible without another publishing job.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from models.auth_models import User, UserWatchlistItem
from models.database import Action, Bill, BillAction, MemberVote, TrackedMember, Vote, get_db
from models.issue_models import Issue, IssueBill
from models.social_models import GovernmentFeedBookmark, GovernmentFeedComment, GovernmentFeedReaction
from services.bill_ai_summary import cached_ai_summary, schedule_summary_generation
from services.issue_connections import BILL_RULES
from services.jwt_auth import get_current_user, get_optional_user
from utils.bill_lifecycle import bill_lifecycle_context
from utils.congress_urls import congress_bill_url
from utils.normalization import normalize_bill_id
from utils.vote_legislation import vote_bill_reference


router = APIRouter(prefix="/feed/government", tags=["feed"])


class FeedIssue(BaseModel):
    slug: str
    title: str


LEGISLATION_ISSUE = FeedIssue(slug="legislation", title="Legislation")


class FeedPerson(BaseModel):
    person_id: str
    display_name: str
    party: str | None = None
    state: str | None = None
    chamber: str | None = None
    photo_url: str | None = None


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


def _timestamp(value: str) -> float:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _feed_bill_summary(bill: Bill) -> str | None:
    """Return the best already-grounded summary available for feed cards."""
    if bill.summary_text and bill.summary_text.strip():
        return bill.summary_text.strip()
    return cached_ai_summary(bill)


def classify_bill_action(action: BillAction, bill: Bill) -> tuple[str, str, int] | None:
    """Return a meaningful public milestone, excluding clerical actions."""
    text = (action.action_text or "").lower()
    code = (action.action_code or "").lower()

    if "became public law" in text or "became law" in text:
        return "bill_enacted", "Signed into law", 100
    if "vetoed by the president" in text or text.startswith("vetoed"):
        return "bill_vetoed", "Vetoed", 95
    if "presented to president" in text or "presented to the president" in text:
        return "bill_sent_to_president", "Sent to the President", 90

    passed_house = "passed house" in text or "agreed to in house" in text
    passed_senate = "passed senate" in text or "agreed to in senate" in text
    if passed_house or passed_senate:
        if bill.status_bucket == "passed_both":
            return "bill_passed_congress", "Passed Congress", 88
        if passed_house:
            return "bill_passed_house", "Passed the House", 82
        return "bill_passed_senate", "Passed the Senate", 82

    committee_patterns = (
        "referred to the committee",
        "referred to committee",
        "ordered to be reported",
        "reported by the committee",
        "reported to senate",
        "reported to house",
    )
    if any(pattern in text for pattern in committee_patterns):
        return "bill_committee", "Committee action", 62
    if code.startswith("intro-") or "introduced in house" in text or "introduced in senate" in text:
        return "bill_introduced", "Bill introduced", 55
    return None


def _issue_map(db: Session, bills: dict[str, Bill]) -> dict[str, FeedIssue]:
    bill_ids = set(bills)
    if not bill_ids:
        return {}
    rows = (
        db.query(IssueBill.bill_id, Issue.slug, Issue.title)
        .join(Issue, Issue.slug == IssueBill.issue_slug)
        .filter(IssueBill.bill_id.in_(bill_ids))
        .order_by(IssueBill.bill_id.asc(), Issue.title.asc())
        .all()
    )
    result: dict[str, FeedIssue] = {}
    for bill_id, slug, title in rows:
        result.setdefault(bill_id, FeedIssue(slug=slug, title=title))

    available = {
        issue.slug: FeedIssue(slug=issue.slug, title=issue.title)
        for issue in db.query(Issue).filter(Issue.slug.in_(tuple(BILL_RULES))).all()
    }
    for bill_id, bill in bills.items():
        if bill_id in result:
            continue
        policy_area = (bill.policy_area or "").strip()
        searchable = f"{bill.title or ''} {bill.summary_text or ''}".lower()
        candidates: list[tuple[int, str]] = []
        for slug, rule in BILL_RULES.items():
            if slug not in available or policy_area not in rule.policy_areas:
                continue
            term_match = any(term.lower() in searchable for term in rule.title_terms)
            score = 3 if rule.title_terms and term_match else 2 if not rule.title_terms else 1
            candidates.append((score, slug))
        if candidates:
            _, slug = max(candidates, key=lambda item: (item[0], item[1]))
            result[bill_id] = available[slug]
    return result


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


def _validate_event_id(event_id: str) -> None:
    prefix, separator, value = event_id.partition(":")
    if separator != ":" or prefix not in {"bill-action", "member-action", "member-vote"} or not value.isdigit():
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


def _preferred_person_ids(db: Session, user: User | None) -> set[str]:
    if user is None:
        return set()
    watched = {
        value
        for value, in db.query(UserWatchlistItem.entity_id).filter(
            UserWatchlistItem.user_id == user.id,
            UserWatchlistItem.entity_type == "politician",
        )
    }
    state = user.verified_state or user.home_state
    if state:
        watched.update(
            value
            for value, in db.query(TrackedMember.person_id).filter(
                TrackedMember.is_active == 1,
                TrackedMember.state == state,
            )
        )
    return watched


def _bill_events(db: Session, candidate_limit: int, issue_slug: str | None) -> list[dict[str, Any]]:
    query = db.query(BillAction, Bill).join(Bill, Bill.bill_id == BillAction.bill_id)
    if issue_slug:
        query = query.join(IssueBill, IssueBill.bill_id == Bill.bill_id).filter(IssueBill.issue_slug == issue_slug)
    rows = query.order_by(BillAction.action_date.desc(), BillAction.id.desc()).limit(candidate_limit).all()
    events: list[dict[str, Any]] = []
    for action, bill in rows:
        classified = classify_bill_action(action, bill)
        if classified is None:
            continue
        event_type, label, importance = classified
        source_url = congress_bill_url(bill.congress, bill.bill_type, bill.bill_number) or "https://www.congress.gov/"
        events.append({
            "id": f"bill-action:{action.id}",
            "event_type": event_type,
            "label": label,
            "headline": f"{_bill_display(bill.bill_type, bill.bill_number)}: {bill.title or 'Untitled bill'}",
            "summary": action.action_text,
            "occurred_at": _iso(action.action_date),
            "importance": importance,
            "bill_id": bill.bill_id,
            "bill_display": _bill_display(bill.bill_type, bill.bill_number),
            "bill_title": bill.title,
            "source_url": source_url,
        })
    return events


def _sponsorship_events(db: Session, candidate_limit: int, issue_slug: str | None) -> list[dict[str, Any]]:
    rows = (
        db.query(Action, TrackedMember)
        .join(TrackedMember, TrackedMember.person_id == Action.person_id)
        .options(joinedload(Action.source))
        .filter(Action.action_type == "Sponsored", Action.date.isnot(None), TrackedMember.is_active == 1)
        .order_by(Action.date.desc(), Action.id.desc())
        .limit(candidate_limit)
        .all()
    )
    issue_bill_ids = None
    if issue_slug:
        issue_bill_ids = {
            value for value, in db.query(IssueBill.bill_id).filter(IssueBill.issue_slug == issue_slug).all()
        }
    events: list[dict[str, Any]] = []
    for action, member in rows:
        if action.bill_congress is None or action.bill_type is None or action.bill_number is None:
            continue
        bill_id = normalize_bill_id(action.bill_congress, action.bill_type, action.bill_number)
        if issue_bill_ids is not None and bill_id not in issue_bill_ids:
            continue
        display = _bill_display(action.bill_type, action.bill_number)
        source_url = action.source.url if action.source and action.source.url else (
            congress_bill_url(action.bill_congress, action.bill_type, action.bill_number) or "https://www.congress.gov/"
        )
        events.append({
            "id": f"member-action:{action.id}",
            "event_type": "member_sponsored",
            "label": "Member sponsored a bill",
            "headline": f"{member.display_name} sponsored {display}",
            "summary": action.title or f"Federal legislation sponsored by {member.display_name}.",
            "occurred_at": _iso(action.date),
            "importance": 45,
            "bill_id": bill_id,
            "bill_display": display,
            "bill_title": action.title,
            "person": _person(member),
            "source_url": source_url,
        })
    return events


def _vote_events(db: Session, candidate_limit: int, preferred_ids: set[str], issue_slug: str | None) -> list[dict[str, Any]]:
    if not preferred_ids:
        return []
    query = (
        db.query(MemberVote, Vote, TrackedMember)
        .join(Vote, Vote.id == MemberVote.vote_id)
        .join(TrackedMember, TrackedMember.person_id == MemberVote.person_id)
        .filter(MemberVote.person_id.in_(preferred_ids), Vote.vote_date.isnot(None))
    )
    rows = query.order_by(Vote.vote_date.desc(), MemberVote.id.desc()).limit(candidate_limit).all()
    events: list[dict[str, Any]] = []
    for member_vote, vote, member in rows:
        question = (vote.question or "").lower()
        if not any(term in question for term in ("passage", "agreeing", "concurrence", "override")):
            continue
        bill_id = None
        display = None
        bill_title = None
        bill_reference = vote_bill_reference(vote)
        if bill_reference:
            bill_congress, bill_type, bill_number = bill_reference
            bill_id = normalize_bill_id(bill_congress, bill_type, bill_number)
            if issue_slug and db.query(IssueBill).filter_by(issue_slug=issue_slug, bill_id=bill_id).first() is None:
                continue
            display = _bill_display(bill_type, bill_number)
            bill = db.get(Bill, bill_id)
            bill_title = bill.title if bill else None
        elif issue_slug:
            continue
        subject = display or "a congressional vote"
        result = f" Result: {vote.result}." if vote.result else ""
        events.append({
            "id": f"member-vote:{member_vote.id}",
            "event_type": "member_vote",
            "label": f"Voted {member_vote.position}",
            "headline": f"{member.display_name} voted {member_vote.position} on {subject}",
            "summary": f"{vote.question or 'Recorded vote.'}{result}",
            "occurred_at": _iso(vote.vote_date),
            "importance": 52,
            "bill_id": bill_id,
            "bill_display": display,
            "bill_title": bill_title,
            "person": _person(member),
            "source_label": "Official roll call",
            "source_url": vote.source_url or "https://www.congress.gov/roll-call-votes",
        })
    return events


@router.get("", response_model=GovernmentFeedResponse)
def list_government_feed(
    limit: int = Query(6, ge=1, le=24),
    offset: int = Query(0, ge=0),
    issue_slug: str | None = Query(None, min_length=1, max_length=100),
    feed_type: Literal["all", "legislation", "votes"] = Query("all"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return meaningful official milestones, newest first.

    Routine clerical bill actions are intentionally excluded. Individual vote
    cards are limited to a signed-in reader's watched or home-state members so
    one roll call cannot flood the public Feed with hundreds of near-identical
    entries.
    """
    target = offset + limit + 1
    candidate_limit = min(500, max(80, target * 10))
    preferred_ids = _preferred_person_ids(db, user)
    linked_issue_slug = None if issue_slug == LEGISLATION_ISSUE.slug else issue_slug
    raw = [
        *_bill_events(db, candidate_limit, linked_issue_slug),
        *_sponsorship_events(db, candidate_limit, linked_issue_slug),
        *_vote_events(db, candidate_limit, preferred_ids, linked_issue_slug),
    ]
    if feed_type == "votes":
        raw = [item for item in raw if item["event_type"] == "member_vote"]
    elif feed_type == "legislation":
        raw = [item for item in raw if item["event_type"] != "member_vote"]

    bill_ids = {item["bill_id"] for item in raw if item.get("bill_id")}
    bills = {bill.bill_id: bill for bill in db.query(Bill).filter(Bill.bill_id.in_(bill_ids)).all()} if bill_ids else {}
    issues = _issue_map(db, bills)
    bill_summaries = {
        bill_id: summary
        for bill_id, bill in bills.items()
        if (summary := _feed_bill_summary(bill))
    }
    for item in raw:
        item["issue"] = issues.get(item.get("bill_id"), LEGISLATION_ISSUE)
        item["bill_summary"] = bill_summaries.get(item.get("bill_id"))
        bill = bills.get(item.get("bill_id"))
        if bill is not None:
            current_status, next_step = bill_lifecycle_context(bill.status_bucket, bill.bill_type)
            item["bill_current_status"] = current_status
            item["bill_next_step"] = next_step
            item["bill_latest_action"] = bill.latest_action_text
            item["bill_latest_action_date"] = _iso(bill.latest_action_date) if bill.latest_action_date else None

    # Stable event IDs are the final safety net against any legacy duplicate
    # rows. Time remains the primary ordering signal; importance breaks ties.
    unique: dict[str, dict[str, Any]] = {}
    for item in raw:
        unique.setdefault(item["id"], item)
    ordered = sorted(
        unique.values(),
        key=lambda item: (_timestamp(item["occurred_at"]), item["importance"], item["id"]),
        reverse=True,
    )
    page = ordered[offset:offset + limit]
    scheduled_summaries = 0
    for item in page:
        bill_id = item.get("bill_id")
        if bill_id and not item.get("bill_summary") and scheduled_summaries < 2:
            if schedule_summary_generation(bill_id):
                scheduled_summaries += 1
        item.update(_engagement(db, item["id"], user))
    has_more = offset + len(page) < len(ordered)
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
def list_government_feed_comments(event_id: str, db: Session = Depends(get_db)):
    _validate_event_id(event_id)
    rows = (
        db.query(GovernmentFeedComment)
        .options(joinedload(GovernmentFeedComment.author))
        .filter_by(event_id=event_id)
        .order_by(GovernmentFeedComment.created_at.asc(), GovernmentFeedComment.id.asc())
        .all()
    )
    return [
        {
            "id": row.id,
            "body": row.body,
            "created_at": row.created_at,
            "author": {"display_name": row.author.display_name or row.author.email.split("@", 1)[0]},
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
    }



