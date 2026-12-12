"""Money-and-influence adapters for the durable system-event ledger."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Any

from sqlalchemy.orm import Session

from models.database import CompanyDonation, TrackedMember
from services.system_events import SystemEventDraft, publish_system_events


MIN_PUBLIC_DONATION_AMOUNT = 5_000.0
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


def build_donation_event_drafts(
    db: Session,
    *,
    candidate_limit: int = 1_000,
    minimum_amount: float = MIN_PUBLIC_DONATION_AMOUNT,
    backfill_status: str = "backfilled",
    dedupe_hashes: set[str] | None = None,
) -> list[SystemEventDraft]:
    """Project recent FEC PAC disbursements into auditable event drafts.

    The FEC import's SHA-256 ``dedupe_hash`` is derived from upstream identity
    fields and remains stable across database rebuilds. It is therefore the
    public event identity; local integer row IDs are deliberately excluded.
    """

    if dedupe_hashes is not None and not dedupe_hashes:
        return []
    query = (
        db.query(CompanyDonation, TrackedMember)
        .outerjoin(TrackedMember, TrackedMember.person_id == CompanyDonation.person_id)
    )
    if dedupe_hashes is not None:
        query = query.filter(CompanyDonation.dedupe_hash.in_(tuple(dedupe_hashes)))
    rows = (
        query
        .order_by(
            CompanyDonation.donation_date.desc(),
            CompanyDonation.amount.desc(),
            CompanyDonation.id.desc(),
        )
        .limit(candidate_limit)
        .all()
    )
    drafts: list[SystemEventDraft] = []
    for donation, member in rows:
        amount = float(donation.amount or 0)
        if donation.donation_date is None:
            suppression_reason = "missing_donation_date"
        elif amount < minimum_amount:
            suppression_reason = "below_materiality_threshold"
        elif not donation.person_id or member is None:
            suppression_reason = "unmatched_recipient"
        else:
            suppression_reason = None

        publish_state = "suppressed" if suppression_reason else "published"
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
            "This is a disclosed political contribution and does not by itself prove influence."
        )
        payload = {
            "id": event_key,
            "event_type": "political_donation",
            "label": "PAC donation",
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
        drafts.append(SystemEventDraft(
            event_key=event_key,
            event_type="political_donation",
            source_type="fec_disbursement",
            source_record_id=donation.dedupe_hash,
            source_label="FEC filing",
            source_url=source_url,
            occurred_at=occurred_at,
            payload=payload,
            publish_state=publish_state,
            suppression_reason=suppression_reason,
            backfill_status=backfill_status,
            importance=_importance(amount),
            issue_slug=issue["slug"],
            person_id=member.person_id if member else donation.person_id,
        ))
    return drafts


def backfill_donation_events(
    db: Session,
    *,
    candidate_limit: int = 1_000,
    minimum_amount: float = MIN_PUBLIC_DONATION_AMOUNT,
    backfill_status: str = "backfilled",
    dedupe_hashes: set[str] | None = None,
    commit: bool = True,
) -> InfluenceBackfillResult:
    drafts = build_donation_event_drafts(
        db,
        candidate_limit=candidate_limit,
        minimum_amount=minimum_amount,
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

