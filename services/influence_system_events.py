"""Money-and-influence adapters for the durable system-event ledger."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from models.database import CompanyDonation, TrackedMember
from services.system_events import SystemEventDraft, publish_system_events


MIN_PUBLIC_DONATION_AMOUNT = 5_000.0
MAX_PUBLISHED_DONATION_BATCHES = 2
FEC_FALLBACK_URL = "https://www.fec.gov/data/disbursements/"

_SECTOR_ISSUES: dict[str, dict[str, str]] = {
    "finance": {"slug": "economy", "title": "Economy"},
    "health": {"slug": "health-care-reform", "title": "Health Care Reform"},
    "tech": {"slug": "ai-safety", "title": "AI Safety"},
    "energy": {"slug": "climate-environment", "title": "Climate & Environment"},
    "transportation": {"slug": "economy", "title": "Economy"},
    "defense": {"slug": "wars", "title": "Wars"},
    "chemicals": {"slug": "climate-environment", "title": "Climate & Environment"},
    "agriculture": {"slug": "food-costs-security", "title": "Food Costs & Food Security"},
    "telecom": {"slug": "ai-safety", "title": "AI Safety"},
    "education": {"slug": "education-student-debt", "title": "Education & Student Debt"},
}


@dataclass(frozen=True)
class InfluenceBackfillResult:
    scanned: int
    published: int
    suppressed: int


def _datetime(value: datetime | date) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def _source_url(candidate: str | None) -> str:
    value = (candidate or "").strip()
    return value if value.startswith("https://") else FEC_FALLBACK_URL


def _entity_name(row: CompanyDonation) -> str:
    committee = (row.committee_name or "").strip()
    if committee:
        return committee
    return (row.entity_id or "Unknown committee").replace("-", " ").replace("_", " ").title()


def _person(member: TrackedMember) -> dict[str, Any]:
    return {
        "person_id": member.person_id,
        "display_name": member.display_name,
        "party": member.party,
        "state": member.state,
        "chamber": member.chamber,
        "photo_url": member.photo_url,
    }


def _importance(amount: float) -> int:
    if amount >= 100_000:
        return 88
    if amount >= 50_000:
        return 82
    if amount >= 10_000:
        return 74
    return 66


def _batch_components(row: CompanyDonation) -> tuple[str, str, str]:
    committee = (row.committee_id or row.entity_id or "unknown").strip().lower()
    cycle = (row.cycle or "unknown-cycle").strip().lower()
    entity_type = (row.entity_type or "unknown").strip().lower()
    return committee, cycle, entity_type


def _batch_hash(row: CompanyDonation) -> str:
    identity = "|".join(_batch_components(row))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _individual_draft(
    donation: CompanyDonation,
    member: TrackedMember | None,
    *,
    minimum_amount: float,
    backfill_status: str,
) -> tuple[SystemEventDraft, bool]:
    amount = float(donation.amount or 0)
    if donation.donation_date is None:
        suppression_reason = "missing_donation_date"
    elif amount < minimum_amount:
        suppression_reason = "below_materiality_threshold"
    elif not donation.person_id or member is None:
        suppression_reason = "unmatched_recipient"
    else:
        suppression_reason = "grouped_donation_batch"

    event_key = f"donation:{donation.dedupe_hash}"
    payer = _entity_name(donation)
    recipient = member.display_name if member else ((donation.candidate_name or "").strip() or "Unmatched candidate")
    issue = _SECTOR_ISSUES.get(donation.entity_type, _SECTOR_ISSUES["finance"])
    source_url = _source_url(donation.source_url)
    amount_label = f"${amount:,.0f}"
    occurred_at = _datetime(donation.donation_date or donation.created_at)
    summary = (
        f"Federal Election Commission records show {payer} reported a {amount_label} "
        f"disbursement to {recipient}"
        f"{f' for the {donation.cycle} election cycle' if donation.cycle else ''}. "
        "This record is grouped with the donor's other recipients in the public feed."
    )
    payload = {
        "id": event_key,
        "event_type": "political_donation",
        "label": "Individual donation record",
        "headline": f"{payer} reported {amount_label} to {recipient}",
        "summary": summary,
        "occurred_at": occurred_at.isoformat(),
        "importance": _importance(amount),
        "person": _person(member) if member else None,
        "issue": issue,
        "money_amount": amount,
        "money_entity_name": payer,
        "money_recipient_name": recipient,
        "money_committee_name": donation.committee_name,
        "money_cycle": donation.cycle,
        "entity_type": donation.entity_type,
        "entity_id": donation.entity_id,
        "source_label": "FEC filing",
        "source_url": source_url,
    }
    return SystemEventDraft(
        event_key=event_key,
        event_type="political_donation",
        source_type="fec_disbursement",
        source_record_id=donation.dedupe_hash,
        source_label="FEC filing",
        source_url=source_url,
        occurred_at=occurred_at,
        payload=payload,
        publish_state="suppressed",
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=_importance(amount),
        issue_slug=issue["slug"],
        person_id=member.person_id if member else donation.person_id,
    ), suppression_reason == "grouped_donation_batch"


def _complete_batch_rows(
    db: Session,
    initial_rows: list[tuple[CompanyDonation, TrackedMember | None]],
    batch_hashes: set[str],
) -> dict[str, list[tuple[CompanyDonation, TrackedMember]]]:
    if not batch_hashes:
        return {}
    examples: dict[str, CompanyDonation] = {}
    for donation, _ in initial_rows:
        digest = _batch_hash(donation)
        if digest in batch_hashes:
            examples.setdefault(digest, donation)

    conditions = []
    for donation in examples.values():
        if donation.committee_id:
            conditions.append(and_(
                CompanyDonation.committee_id == donation.committee_id,
                CompanyDonation.cycle == donation.cycle,
                CompanyDonation.entity_type == donation.entity_type,
                CompanyDonation.donation_date.is_not(None),
            ))
        else:
            conditions.append(and_(
                CompanyDonation.committee_id.is_(None),
                CompanyDonation.entity_id == donation.entity_id,
                CompanyDonation.cycle == donation.cycle,
                CompanyDonation.entity_type == donation.entity_type,
                CompanyDonation.donation_date.is_not(None),
            ))

    rows = (
        db.query(CompanyDonation, TrackedMember)
        .join(TrackedMember, TrackedMember.person_id == CompanyDonation.person_id)
        .filter(or_(*conditions))
        .order_by(CompanyDonation.amount.desc(), CompanyDonation.id.asc())
        .all()
    ) if conditions else []
    grouped: dict[str, list[tuple[CompanyDonation, TrackedMember]]] = defaultdict(list)
    for donation, member in rows:
        digest = _batch_hash(donation)
        if digest in batch_hashes:
            grouped[digest].append((donation, member))
    return grouped


def _batch_draft(
    digest: str,
    rows: list[tuple[CompanyDonation, TrackedMember]],
    *,
    publish: bool,
    backfill_status: str,
) -> SystemEventDraft:
    first, _ = rows[0]
    payer = _entity_name(first)
    total = sum(float(donation.amount or 0) for donation, _ in rows)
    recipient_totals: dict[str, dict] = {}
    for donation, member in rows:
        key = member.person_id or member.bioguide_id or donation.candidate_id or donation.dedupe_hash
        existing = recipient_totals.get(key)
        if existing is None:
            recipient_totals[key] = {
                **_person(member),
                "amount": float(donation.amount or 0),
                "candidate_id": donation.candidate_id,
            }
        else:
            existing["amount"] += float(donation.amount or 0)
    recipients = sorted(
        recipient_totals.values(),
        key=lambda recipient: (-recipient["amount"], recipient["display_name"].lower()),
    )
    recipient_count = len(recipients)
    amount_label = f"${total:,.0f}"
    occurred_at = max(_datetime(donation.donation_date or donation.created_at) for donation, _ in rows)
    issue = _SECTOR_ISSUES.get(first.entity_type, _SECTOR_ISSUES["finance"])
    source_url = _source_url(first.source_url)
    if recipient_count == 1:
        headline = f"{payer} reported {amount_label} to {recipients[0]['display_name']}"
    else:
        headline = f"{payer} reported {amount_label} across {recipient_count} recipients"
    summary = (
        f"Federal Election Commission records show {payer} reported {amount_label} in contributions "
        f"to {recipient_count} tracked recipient{'s' if recipient_count != 1 else ''}"
        f"{f' for the {first.cycle} election cycle' if first.cycle else ''}. "
        "A contribution alone does not prove influence or wrongdoing."
    )
    event_key = f"donation-batch:{digest}"
    payload = {
        "id": event_key,
        "event_type": "donation_batch",
        "label": "PAC contribution report",
        "headline": headline,
        "summary": summary,
        "occurred_at": occurred_at.isoformat(),
        "importance": _importance(total),
        "person": None,
        "issue": issue,
        "money_amount": total,
        "money_entity_name": payer,
        "money_recipient_count": recipient_count,
        "money_recipients": recipients,
        "money_committee_name": first.committee_name,
        "money_cycle": first.cycle,
        "entity_type": first.entity_type,
        "entity_id": first.entity_id,
        "source_label": "FEC filing",
        "source_url": source_url,
    }
    return SystemEventDraft(
        event_key=event_key,
        event_type="donation_batch",
        source_type="fec_disbursement_batch",
        source_record_id=digest,
        source_label="FEC filing",
        source_url=source_url,
        occurred_at=occurred_at,
        payload=payload,
        publish_state="published" if publish else "suppressed",
        suppression_reason=None if publish else "feed_batch_limit",
        backfill_status=backfill_status,
        importance=_importance(total),
        issue_slug=issue["slug"],
    )


def build_donation_event_drafts(
    db: Session,
    *,
    candidate_limit: int = 1_000,
    minimum_amount: float = MIN_PUBLIC_DONATION_AMOUNT,
    max_published_batches: int = MAX_PUBLISHED_DONATION_BATCHES,
    backfill_status: str = "backfilled",
    dedupe_hashes: set[str] | None = None,
) -> list[SystemEventDraft]:
    """Keep every FEC record durable while publishing one post per donor batch."""

    if dedupe_hashes is not None and not dedupe_hashes:
        return []
    query = (
        db.query(CompanyDonation, TrackedMember)
        .outerjoin(TrackedMember, TrackedMember.person_id == CompanyDonation.person_id)
    )
    if dedupe_hashes is not None:
        query = query.filter(CompanyDonation.dedupe_hash.in_(tuple(dedupe_hashes)))
    initial_rows = (
        query
        .order_by(
            CompanyDonation.donation_date.desc(),
            CompanyDonation.amount.desc(),
            CompanyDonation.id.desc(),
        )
        .limit(candidate_limit)
        .all()
    )

    child_drafts: list[SystemEventDraft] = []
    valid_batch_hashes: set[str] = set()
    for donation, member in initial_rows:
        draft, valid = _individual_draft(
            donation,
            member,
            minimum_amount=minimum_amount,
            backfill_status=backfill_status,
        )
        child_drafts.append(draft)
        if valid:
            valid_batch_hashes.add(_batch_hash(donation))

    completed = _complete_batch_rows(db, initial_rows, valid_batch_hashes)
    ordered_batches = sorted(
        completed.items(),
        key=lambda item: (
            max(row.donation_date or date.min for row, _ in item[1]),
            sum(float(row.amount or 0) for row, _ in item[1]),
            item[0],
        ),
        reverse=True,
    )
    batch_drafts = [
        _batch_draft(
            digest,
            rows,
            publish=index < max_published_batches,
            backfill_status=backfill_status,
        )
        for index, (digest, rows) in enumerate(ordered_batches)
    ]
    return [*child_drafts, *batch_drafts]


def backfill_donation_events(
    db: Session,
    *,
    candidate_limit: int = 1_000,
    minimum_amount: float = MIN_PUBLIC_DONATION_AMOUNT,
    max_published_batches: int = MAX_PUBLISHED_DONATION_BATCHES,
    backfill_status: str = "backfilled",
    dedupe_hashes: set[str] | None = None,
    commit: bool = True,
) -> InfluenceBackfillResult:
    drafts = build_donation_event_drafts(
        db,
        candidate_limit=candidate_limit,
        minimum_amount=minimum_amount,
        max_published_batches=max_published_batches,
        backfill_status=backfill_status,
        dedupe_hashes=dedupe_hashes,
    )
    publish_system_events(db, drafts)
    if commit:
        db.commit()
    return InfluenceBackfillResult(
        scanned=len(drafts),
        published=sum(draft.publish_state == "published" for draft in drafts),
        suppressed=sum(draft.publish_state == "suppressed" for draft in drafts),
    )
