"""Congress adapters that publish durable system events for the civic feed."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session, joinedload

from models.database import Action, Bill, BillAction, MemberVote, TrackedMember, Vote
from models.issue_models import Issue, IssueBill
from models.social_models import (
    GovernmentFeedBookmark,
    GovernmentFeedComment,
    GovernmentFeedReaction,
    SystemEvent,
)
from services.issue_connections import BILL_RULES
from services.system_events import SystemEventDraft, publish_system_events
from utils.congress_urls import congress_bill_url
from utils.normalization import normalize_bill_id
from utils.vote_legislation import vote_bill_reference


LEGISLATION_ISSUE = {"slug": "legislation", "title": "Legislation"}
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


@dataclass(frozen=True)
class GovernmentBackfillResult:
    scanned: int
    published: int
    suppressed: int


def _bill_display(bill_type: str, bill_number: int) -> str:
    normalized = (bill_type or "").lower().replace(".", "").replace(" ", "")
    return f"{_BILL_TYPE_LABELS.get(normalized, normalized.upper())} {bill_number}"


def _datetime(value: datetime | date) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def _iso(value: datetime | date) -> str:
    return _datetime(value).isoformat()


def _person(member: TrackedMember) -> dict[str, Any]:
    return {
        "person_id": member.person_id,
        "display_name": member.display_name,
        "party": member.party,
        "state": member.state,
        "chamber": member.chamber,
        "photo_url": member.photo_url,
    }


def _vote_person(member_vote: MemberVote, member: TrackedMember | None, chamber: str | None) -> dict[str, Any]:
    if member is not None:
        return _person(member)
    return {
        "person_id": member_vote.person_id or member_vote.bioguide_id or f"roll-call-member-{member_vote.id}",
        "display_name": member_vote.member_name or "Unmatched representative",
        "party": member_vote.party,
        "state": member_vote.state,
        "chamber": chamber,
        "photo_url": None,
    }


def _https_source(candidate: str | None, fallback: str) -> str:
    value = (candidate or "").strip()
    return value if value.startswith("https://") else fallback


def _roll_call_identity(vote: Vote) -> str:
    chamber = (vote.chamber or "congress").strip().lower()
    session = vote.vote_session if vote.vote_session is not None else 0
    return f"{vote.congress}:{session}:{chamber}:{vote.roll_number}"


def _event_digest(*parts: Any) -> str:
    canonical = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


BILL_ACTION_SUMMARY_PREFIXES = (
    "passed/agreed to in senate:",
    "passed/agreed to in house:",
)


def normalize_bill_action_summary(text: str | None) -> str:
    """Congress sometimes repeats an action with a redundant status prefix."""
    normalized = (text or "").strip().lower()
    for prefix in BILL_ACTION_SUMMARY_PREFIXES:
        if normalized.startswith(prefix):
            return normalized[len(prefix):].strip()
    return normalized


def _bill_action_event_key(action: BillAction) -> str:
    return f"bill-action:{_event_digest(action.bill_id, _iso(action.action_date), normalize_bill_action_summary(action.action_text))}"


def _sponsorship_event_key(action: Action, member: TrackedMember, bill_id: str | None) -> str:
    return f"member-action:{_event_digest(member.person_id, bill_id, action.action_type or 'Sponsored')}"


def _member_vote_event_key(member_vote: MemberVote, vote: Vote, person: dict[str, Any]) -> str:
    identity = person.get("person_id") or member_vote.bioguide_id or member_vote.member_name
    return f"member-vote:{_event_digest(_roll_call_identity(vote), identity)}"


def _stable_key_from_legacy_payload(row: SystemEvent) -> str | None:
    try:
        payload = json.loads(row.payload_json or "{}")
    except (TypeError, ValueError):
        return None
    if row.event_key.startswith("bill-action:"):
        return f"bill-action:{_event_digest(payload.get('bill_id'), payload.get('occurred_at'), normalize_bill_action_summary(payload.get('summary')))}"
    if row.event_key.startswith("member-action:"):
        person = payload.get("person") or {}
        return f"member-action:{_event_digest(person.get('person_id'), payload.get('bill_id'), 'Sponsored')}"
    if row.event_key.startswith("member-vote:"):
        person = payload.get("person") or {}
        roll_call = f"{payload.get('vote_congress')}:{payload.get('vote_session') or 0}:{str(payload.get('vote_chamber') or 'congress').lower()}:{payload.get('vote_roll_number')}"
        return f"member-vote:{_event_digest(roll_call, person.get('person_id'))}"
    return None


def _move_event_engagement_group(db: Session, old_keys: list[str], new_key: str) -> None:
    """Consolidate engagement from duplicate legacy events without unique-key races."""
    old_keys = list(dict.fromkeys(key for key in old_keys if key != new_key))
    if not old_keys:
        return
    event_ids = [new_key, *old_keys]

    reactions = (
        db.query(GovernmentFeedReaction)
        .filter(GovernmentFeedReaction.event_id.in_(event_ids))
        .order_by(GovernmentFeedReaction.id.asc())
        .all()
    )
    seen_reactions: set[tuple[int, str]] = set()
    for row in sorted(reactions, key=lambda item: (item.event_id != new_key, item.id)):
        identity = (row.user_id, row.reaction)
        if identity in seen_reactions:
            db.delete(row)
            continue
        seen_reactions.add(identity)
        row.event_id = new_key

    bookmarks = (
        db.query(GovernmentFeedBookmark)
        .filter(GovernmentFeedBookmark.event_id.in_(event_ids))
        .order_by(GovernmentFeedBookmark.id.asc())
        .all()
    )
    seen_bookmarks: set[int] = set()
    for row in sorted(bookmarks, key=lambda item: (item.event_id != new_key, item.id)):
        if row.user_id in seen_bookmarks:
            db.delete(row)
            continue
        seen_bookmarks.add(row.user_id)
        row.event_id = new_key

    (
        db.query(GovernmentFeedComment)
        .filter(GovernmentFeedComment.event_id.in_(old_keys))
        .update({"event_id": new_key}, synchronize_session=False)
    )


def _move_event_engagement(db: Session, old_key: str, new_key: str) -> None:
    _move_event_engagement_group(db, [old_key], new_key)


def migrate_legacy_government_event_ids(db: Session) -> int:
    """Move local-row event IDs and their engagement to source-stable IDs."""
    event_types = {
        "bill_action", "bill_introduced", "bill_committee", "bill_passed_house",
        "bill_passed_senate", "bill_passed_congress", "bill_sent_to_president",
        "bill_enacted", "bill_vetoed", "member_sponsored", "member_vote",
    }
    all_rows = db.query(SystemEvent).all()
    relevant_rows = [row for row in all_rows if row.event_type in event_types]
    legacy_groups: dict[str, list[SystemEvent]] = defaultdict(list)
    for row in relevant_rows:
        if not row.event_key.rpartition(":")[2].isdigit():
            continue
        new_key = _stable_key_from_legacy_payload(row)
        if new_key and new_key != row.event_key:
            legacy_groups[new_key].append(row)

    # Event keys are globally unique. Reuse any existing stable target even if
    # an older row carries an unexpected event_type. Filtering in Python avoids
    # SQLite's parameter ceiling when tens of thousands of legacy keys migrate.
    stable_by_key = {
        row.event_key: row for row in all_rows if row.event_key in legacy_groups
    }
    # Most historical events have no engagement. Load that small identity set
    # once instead of issuing two queries for every legacy event group.
    engaged_event_keys = {
        event_id for (event_id,) in db.query(GovernmentFeedReaction.event_id).distinct().all()
    }
    engaged_event_keys.update(
        event_id for (event_id,) in db.query(GovernmentFeedBookmark.event_id).distinct().all()
    )
    engaged_event_keys.update(
        event_id for (event_id,) in db.query(GovernmentFeedComment.event_id).distinct().all()
    )

    migrated = 0
    for new_key, rows in legacy_groups.items():
        old_keys = [row.event_key for row in rows]
        if new_key in engaged_event_keys or any(key in engaged_event_keys for key in old_keys):
            _move_event_engagement_group(db, old_keys, new_key)
        target = stable_by_key.get(new_key)
        if target is None:
            target = rows[0]
            stable_by_key[new_key] = target
            duplicate_rows = rows[1:]
            target.event_key = new_key
            target.source_record_id = new_key.partition(":")[2]
        else:
            duplicate_rows = rows
        for row in duplicate_rows:
            db.delete(row)
        migrated += len(rows)
    db.flush()
    return migrated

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


def _issue_map(db: Session, bills: dict[str, Bill]) -> dict[str, dict[str, str]]:
    if not bills:
        return {}
    rows = (
        db.query(IssueBill.bill_id, Issue.slug, Issue.title)
        .join(Issue, Issue.slug == IssueBill.issue_slug)
        .filter(IssueBill.bill_id.in_(tuple(bills)))
        .order_by(IssueBill.bill_id.asc(), Issue.title.asc())
        .all()
    )
    result: dict[str, dict[str, str]] = {}
    for bill_id, slug, title in rows:
        result.setdefault(bill_id, {"slug": slug, "title": title})

    available = {
        issue.slug: {"slug": issue.slug, "title": issue.title}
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
            if rule.title_terms and not term_match:
                continue
            score = 3 if rule.title_terms else 2
            candidates.append((score, slug))
        if candidates:
            _, slug = max(candidates, key=lambda item: (item[0], item[1]))
            result[bill_id] = available[slug]
    return result


def build_government_event_drafts(
    db: Session,
    *,
    candidate_limit: int = 2500,
    backfill_status: str = "backfilled",
    vote_ids: set[int] | None = None,
) -> list[SystemEventDraft]:
    """Project canonical bill, sponsorship, and vote rows into event drafts."""

    migrate_legacy_government_event_ids(db)

    targeted_votes = vote_ids is not None
    if targeted_votes and not vote_ids:
        return []

    bill_rows = [] if targeted_votes else (
        db.query(BillAction, Bill)
        .join(Bill, Bill.bill_id == BillAction.bill_id)
        .order_by(BillAction.action_date.desc(), BillAction.id.desc())
        .limit(candidate_limit)
        .all()
    )
    sponsorship_rows = [] if targeted_votes else (
        db.query(Action, TrackedMember)
        .join(TrackedMember, TrackedMember.person_id == Action.person_id)
        .options(joinedload(Action.source))
        .filter(Action.action_type == "Sponsored", Action.date.isnot(None), TrackedMember.is_active == 1)
        .order_by(Action.date.desc(), Action.id.desc())
        .limit(candidate_limit)
        .all()
    )
    if targeted_votes:
        selected_vote_ids = set(vote_ids or ())
    else:
        # Preserve the old bounded member-row window, then complete every roll
        # call represented in it so a grouped card never omits representatives.
        seed_vote_ids = (
            db.query(MemberVote.vote_id)
            .join(Vote, Vote.id == MemberVote.vote_id)
            .filter(Vote.vote_date.isnot(None))
            .order_by(Vote.vote_date.desc(), MemberVote.id.desc())
            .limit(candidate_limit)
            .all()
        )
        selected_vote_ids = {vote_id for vote_id, in seed_vote_ids}
    vote_rows = (
        db.query(MemberVote, Vote, TrackedMember)
        .join(Vote, Vote.id == MemberVote.vote_id)
        .outerjoin(TrackedMember, TrackedMember.person_id == MemberVote.person_id)
        .filter(
            Vote.vote_date.isnot(None),
            Vote.id.in_(tuple(selected_vote_ids)),
        )
        .order_by(Vote.vote_date.desc(), Vote.id.desc(), MemberVote.id.asc())
        .all()
    ) if selected_vote_ids else []

    bill_ids = {bill.bill_id for _, bill in bill_rows}
    sponsorship_bill_ids: dict[int, str] = {}
    for action, _ in sponsorship_rows:
        if action.bill_congress is not None and action.bill_type and action.bill_number is not None:
            bill_id = normalize_bill_id(action.bill_congress, action.bill_type, action.bill_number)
            sponsorship_bill_ids[action.id] = bill_id
            bill_ids.add(bill_id)
    vote_bill_ids: dict[int, str] = {}
    vote_displays: dict[int, str] = {}
    for member_vote, vote, _ in vote_rows:
        reference = vote_bill_reference(vote)
        if reference:
            congress, bill_type, number = reference
            bill_id = normalize_bill_id(congress, bill_type, number)
            vote_bill_ids[vote.id] = bill_id
            vote_displays[vote.id] = _bill_display(bill_type, number)
            bill_ids.add(bill_id)

    known_bills = {
        bill.bill_id: bill
        for bill in db.query(Bill).filter(Bill.bill_id.in_(tuple(bill_ids))).all()
    } if bill_ids else {}
    issues = _issue_map(db, known_bills)
    drafts: list[SystemEventDraft] = []

    for action, bill in bill_rows:
        classified = classify_bill_action(action, bill)
        publish_state = "published" if classified else "suppressed"
        event_type, label, importance = classified or ("bill_action", "Suppressed bill action", 0)
        display = _bill_display(bill.bill_type, bill.bill_number)
        issue = issues.get(bill.bill_id, LEGISLATION_ISSUE)
        source_url = _https_source(
            congress_bill_url(bill.congress, bill.bill_type, bill.bill_number),
            "https://www.congress.gov/",
        )
        event_key = _bill_action_event_key(action)
        payload = {
            "id": event_key,
            "event_type": event_type,
            "label": label,
            "headline": f"{display}: {bill.title or 'Untitled bill'}",
            "summary": action.action_text,
            "occurred_at": _iso(action.action_date),
            "importance": importance,
            "bill_id": bill.bill_id,
            "bill_display": display,
            "bill_title": bill.title,
            "person": None,
            "issue": issue,
            "source_label": "Congress.gov",
            "source_url": source_url,
        }
        drafts.append(SystemEventDraft(
            event_key=payload["id"], event_type=event_type,
            source_type="bill_action", source_record_id=event_key.partition(":")[2],
            source_label="Congress.gov", source_url=source_url,
            occurred_at=_datetime(action.action_date), payload=payload,
            publish_state=publish_state,
            suppression_reason=None if classified else "clerical_bill_action",
            backfill_status=backfill_status, importance=importance,
            issue_slug=issue["slug"], bill_id=bill.bill_id,
        ))

    for action, member in sponsorship_rows:
        bill_id = sponsorship_bill_ids.get(action.id)
        valid_reference = bill_id is not None
        display = _bill_display(action.bill_type, action.bill_number) if valid_reference else "unknown legislation"
        bill = known_bills.get(bill_id) if bill_id else None
        issue = issues.get(bill_id, LEGISLATION_ISSUE)
        candidate_source_url = action.source.url if action.source and action.source.url else (
            congress_bill_url(action.bill_congress, action.bill_type, action.bill_number)
            if valid_reference else "https://www.congress.gov/"
        )
        source_url = _https_source(candidate_source_url, "https://www.congress.gov/")
        source_label = action.source.publisher if action.source and action.source.publisher else "Congress.gov"
        event_key = _sponsorship_event_key(action, member, bill_id)
        payload = {
            "id": event_key,
            "event_type": "member_sponsored",
            "label": "Member sponsored a bill",
            "headline": f"{member.display_name} sponsored {display}",
            "summary": action.title or f"Federal legislation sponsored by {member.display_name}.",
            "occurred_at": _iso(action.date),
            "importance": 45,
            "bill_id": bill_id,
            "bill_display": display if valid_reference else None,
            "bill_title": bill.title if bill else action.title,
            "person": _person(member),
            "issue": issue,
            "source_label": source_label,
            "source_url": source_url,
        }
        drafts.append(SystemEventDraft(
            event_key=payload["id"], event_type="member_sponsored",
            source_type="sponsorship_action", source_record_id=event_key.partition(":")[2],
            source_label=source_label, source_url=source_url,
            occurred_at=_datetime(action.date), payload=payload,
            publish_state="published" if valid_reference else "suppressed",
            suppression_reason=None if valid_reference else "missing_bill_reference",
            backfill_status=backfill_status, importance=45,
            issue_slug=issue["slug"], bill_id=bill_id, person_id=member.person_id,
        ))

    grouped_vote_rows: dict[int, list[tuple[MemberVote, Vote, TrackedMember | None]]] = defaultdict(list)
    for member_vote, vote, member in vote_rows:
        grouped_vote_rows[vote.id].append((member_vote, vote, member))

    for vote_id, roll_call_rows in grouped_vote_rows.items():
        vote = roll_call_rows[0][1]
        legislative = any(
            term in (vote.question or "").lower()
            for term in ("passage", "agreeing", "concurrence", "override")
        )
        bill_id = vote_bill_ids.get(vote_id)
        display = vote_displays.get(vote_id)
        bill = known_bills.get(bill_id) if bill_id else None
        issue = issues.get(bill_id, LEGISLATION_ISSUE)
        subject = display or (vote.question or "a congressional question")
        result = f" Result: {vote.result}." if vote.result else ""
        source_url = _https_source(vote.source_url, "https://www.congress.gov/roll-call-votes")
        unique_positions: dict[str, dict] = {}
        for member_vote, _, member in roll_call_rows:
            person = _vote_person(member_vote, member, vote.chamber)
            identity = person.get("person_id") or member_vote.bioguide_id or str(member_vote.id)
            unique_positions[identity] = {
                **person,
                "position": member_vote.position,
            }
        member_positions = sorted(
            unique_positions.values(),
            key=lambda entry: (entry["display_name"] or "").lower(),
        )

        # Individual member rows remain durable and auditable, but the public
        # feed receives one roll-call post instead of hundreds of duplicates.
        for member_vote, _, member in roll_call_rows:
            person = _vote_person(member_vote, member, vote.chamber)
            event_key = _member_vote_event_key(member_vote, vote, person)
            child_payload = {
                "id": event_key,
                "event_type": "member_vote",
                "label": f"Voted {member_vote.position}",
                "headline": f"{person['display_name']} voted {member_vote.position} on {subject}",
                "summary": f"{vote.question or 'Recorded vote.'}{result}",
                "occurred_at": _iso(vote.vote_date),
                "importance": 52,
                "bill_id": bill_id,
                "bill_display": display,
                "bill_title": bill.title if bill else None,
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
                "person": person,
                "issue": issue,
                "source_label": "Official roll call",
                "source_url": source_url,
            }
            drafts.append(SystemEventDraft(
                event_key=child_payload["id"], event_type="member_vote",
                source_type="member_vote", source_record_id=event_key.partition(":")[2],
                source_label="Official roll call", source_url=source_url,
                occurred_at=_datetime(vote.vote_date), payload=child_payload,
                publish_state="suppressed",
                suppression_reason="grouped_roll_call" if legislative else "non_legislative_roll_call",
                backfill_status=backfill_status, importance=52,
                issue_slug=issue["slug"], bill_id=bill_id, person_id=member_vote.person_id,
            ))

        identity = _roll_call_identity(vote)
        chamber = (vote.chamber or "Congress").capitalize()
        aggregate_payload = {
            "id": f"roll-call:{identity}",
            "event_type": "roll_call_vote",
            "label": f"{chamber} roll call",
            "headline": f"{chamber} roll call on {subject}: {vote.result or 'result recorded'}",
            "summary": f"{vote.question or 'Recorded vote.'}{result}",
            "occurred_at": _iso(vote.vote_date),
            "importance": 58,
            "bill_id": bill_id,
            "bill_display": display,
            "bill_title": bill.title if bill else None,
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
            "vote_members": member_positions,
            "person": None,
            "issue": issue,
            "source_label": "Official roll call",
            "source_url": source_url,
        }
        drafts.append(SystemEventDraft(
            event_key=aggregate_payload["id"], event_type="roll_call_vote",
            source_type="roll_call_vote", source_record_id=identity,
            source_label="Official roll call", source_url=source_url,
            occurred_at=_datetime(vote.vote_date), payload=aggregate_payload,
            publish_state="published" if legislative else "suppressed",
            suppression_reason=None if legislative else "non_legislative_roll_call",
            backfill_status=backfill_status, importance=58,
            issue_slug=issue["slug"], bill_id=bill_id,
        ))

    return drafts


def backfill_government_events(
    db: Session,
    *,
    candidate_limit: int = 2500,
    backfill_status: str = "backfilled",
    commit: bool = True,
) -> GovernmentBackfillResult:
    drafts = build_government_event_drafts(
        db,
        candidate_limit=candidate_limit,
        backfill_status=backfill_status,
    )
    publish_system_events(db, drafts)
    if commit:
        db.commit()
    return GovernmentBackfillResult(
        scanned=len(drafts),
        published=sum(draft.publish_state == "published" for draft in drafts),
        suppressed=sum(draft.publish_state == "suppressed" for draft in drafts),
    )


def refresh_vote_system_events(
    db: Session,
    vote_ids: set[int],
    *,
    backfill_status: str = "live",
    commit: bool = True,
) -> GovernmentBackfillResult:
    """Refresh durable member rows and one public event per roll call."""

    drafts = build_government_event_drafts(
        db,
        backfill_status=backfill_status,
        vote_ids=vote_ids,
    )
    publish_system_events(db, drafts)
    if commit:
        db.commit()
    return GovernmentBackfillResult(
        scanned=len(drafts),
        published=sum(draft.publish_state == "published" for draft in drafts),
        suppressed=sum(draft.publish_state == "suppressed" for draft in drafts),
    )


def ensure_recent_government_events(db: Session, *, candidate_limit: int = 600) -> None:
    """Refresh only when a newest canonical source row has no ledger entry."""

    latest_keys: list[str] = []
    latest_bill_action = db.query(BillAction).order_by(BillAction.action_date.desc(), BillAction.id.desc()).first()
    if latest_bill_action:
        latest_keys.append(_bill_action_event_key(latest_bill_action))
    latest_sponsorship = (
        db.query(Action, TrackedMember)
        .join(TrackedMember, TrackedMember.person_id == Action.person_id)
        .filter(Action.action_type == "Sponsored", Action.date.isnot(None), TrackedMember.is_active == 1)
        .order_by(Action.date.desc(), Action.id.desc())
        .first()
    )
    if latest_sponsorship:
        action, member = latest_sponsorship
        bill_id = normalize_bill_id(action.bill_congress, action.bill_type, action.bill_number) if action.bill_congress is not None and action.bill_type and action.bill_number is not None else None
        latest_keys.append(_sponsorship_event_key(action, member, bill_id))
    latest_vote = (
        db.query(Vote)
        .filter(Vote.vote_date.isnot(None))
        .order_by(Vote.vote_date.desc(), Vote.id.desc())
        .first()
    )
    if latest_vote:
        latest_keys.append(f"roll-call:{_roll_call_identity(latest_vote)}")
    if not latest_keys:
        return
    present = {
        key for key, in db.query(SystemEvent.event_key).filter(SystemEvent.event_key.in_(tuple(latest_keys))).all()
    }
    if len(present) != len(latest_keys):
        backfill_government_events(db, candidate_limit=candidate_limit, backfill_status="backfilled")

