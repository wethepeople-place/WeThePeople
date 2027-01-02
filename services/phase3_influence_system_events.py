"""Grouped, source-backed Phase 3 money-and-influence system events.

The public feed stays deliberately sparse. Congressional trades are grouped by
member/disclosure day, contracts by permanent award identity, lobbying by
company/filing period, and enforcement actions by official case identity.
Every eligible or suppressed candidate remains auditable in ``system_events``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import hashlib
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from models.agriculture_models import (
    AgricultureEnforcement, AgricultureGovernmentContract, AgricultureLobbyingRecord,
    TrackedAgricultureCompany,
)
from models.chemicals_models import (
    ChemicalEnforcement, ChemicalGovernmentContract, ChemicalLobbyingRecord,
    TrackedChemicalCompany,
)
from models.database import CongressionalTrade, TrackedMember
from models.defense_models import (
    DefenseEnforcement, DefenseGovernmentContract, DefenseLobbyingRecord,
    TrackedDefenseCompany,
)
from models.education_models import (
    EducationEnforcement, EducationGovernmentContract, EducationLobbyingRecord,
    TrackedEducationCompany,
)
from models.energy_models import (
    EnergyEnforcement, EnergyGovernmentContract, EnergyLobbyingRecord,
    TrackedEnergyCompany,
)
from models.finance_models import (
    FinanceEnforcement, FinanceGovernmentContract, FinanceLobbyingRecord,
    TrackedInstitution,
)
from models.health_models import (
    HealthEnforcement, HealthGovernmentContract, HealthLobbyingRecord, TrackedCompany,
)
from models.social_models import SystemEvent
from services.government_system_events import _move_event_engagement_group
from models.tech_models import FTCEnforcement, GovernmentContract, LobbyingRecord, TrackedTechCompany
from models.telecom_models import (
    TelecomEnforcement, TelecomGovernmentContract, TelecomLobbyingRecord, TrackedTelecomCompany,
)
from models.transportation_models import (
    TrackedTransportationCompany, TransportationEnforcement,
    TransportationGovernmentContract, TransportationLobbyingRecord,
)
from services.system_events import SystemEventDraft, publish_system_event


PHASE3_EVENT_TYPES = {
    "congressional_trade_batch",
    "lobbying_filing",
    "government_contract_award",
    "enforcement_action",
}
HOUSE_DISCLOSURES = "https://disclosures-clerk.house.gov/PublicDisclosure/FinancialDisclosure"
LDA_SOURCE = "https://lda.gov/"
USASPENDING_SOURCE = "https://www.usaspending.gov/"

_ISSUES = {
    "finance": {"slug": "economy", "title": "Economy"},
    "health": {"slug": "health-care-reform", "title": "Health Care Reform"},
    "technology": {"slug": "ai-safety", "title": "AI Safety"},
    "energy": {"slug": "climate-environment", "title": "Climate & Environment"},
    "transportation": {"slug": "economy", "title": "Economy"},
    "defense": {"slug": "wars", "title": "Wars"},
    "chemicals": {"slug": "climate-environment", "title": "Climate & Environment"},
    "agriculture": {"slug": "food-costs-security", "title": "Food Costs & Food Security"},
    "education": {"slug": "education-student-debt", "title": "Education & Student Debt"},
    "telecom": {"slug": "ai-safety", "title": "AI Safety"},
}


@dataclass(frozen=True)
class _SectorSource:
    sector: str
    entity_model: Any
    entity_id_attr: str
    path_prefix: str
    lobbying_model: Any
    lobbying_id_attr: str
    contract_model: Any
    contract_id_attr: str
    enforcement_model: Any
    enforcement_id_attr: str


_SOURCES = (
    _SectorSource("finance", TrackedInstitution, "institution_id", "/finance", FinanceLobbyingRecord, "institution_id", FinanceGovernmentContract, "institution_id", FinanceEnforcement, "institution_id"),
    _SectorSource("health", TrackedCompany, "company_id", "/health", HealthLobbyingRecord, "company_id", HealthGovernmentContract, "company_id", HealthEnforcement, "company_id"),
    _SectorSource("technology", TrackedTechCompany, "company_id", "/technology", LobbyingRecord, "company_id", GovernmentContract, "company_id", FTCEnforcement, "company_id"),
    _SectorSource("energy", TrackedEnergyCompany, "company_id", "/energy", EnergyLobbyingRecord, "company_id", EnergyGovernmentContract, "company_id", EnergyEnforcement, "company_id"),
    _SectorSource("transportation", TrackedTransportationCompany, "company_id", "/transportation", TransportationLobbyingRecord, "company_id", TransportationGovernmentContract, "company_id", TransportationEnforcement, "company_id"),
    _SectorSource("defense", TrackedDefenseCompany, "company_id", "/defense", DefenseLobbyingRecord, "company_id", DefenseGovernmentContract, "company_id", DefenseEnforcement, "company_id"),
    _SectorSource("chemicals", TrackedChemicalCompany, "company_id", "/chemicals", ChemicalLobbyingRecord, "company_id", ChemicalGovernmentContract, "company_id", ChemicalEnforcement, "company_id"),
    _SectorSource("agriculture", TrackedAgricultureCompany, "company_id", "/agriculture", AgricultureLobbyingRecord, "company_id", AgricultureGovernmentContract, "company_id", AgricultureEnforcement, "company_id"),
    _SectorSource("education", TrackedEducationCompany, "company_id", "/education", EducationLobbyingRecord, "company_id", EducationGovernmentContract, "company_id", EducationEnforcement, "company_id"),
    _SectorSource("telecom", TrackedTelecomCompany, "company_id", "/telecom", TelecomLobbyingRecord, "company_id", TelecomGovernmentContract, "company_id", TelecomEnforcement, "company_id"),
)


def _utc(value: datetime | date | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _text(value: Any, limit: int = 600) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}."


def _hash(*parts: Any) -> str:
    canonical = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _https(value: Any, fallback: str) -> str:
    candidate = str(value or "").strip()
    return candidate if candidate.startswith("https://") else fallback


def _person(member: TrackedMember) -> dict[str, Any]:
    return {
        "person_id": member.person_id,
        "display_name": member.display_name,
        "party": member.party,
        "state": member.state,
        "chamber": member.chamber,
        "photo_url": member.photo_url,
    }


def _amount_label(value: float | None) -> str:
    return f"${float(value or 0):,.0f}"


def _existing_decision(db: Session, event_key: str) -> tuple[str, str | None] | None:
    return db.query(SystemEvent.publish_state, SystemEvent.suppression_reason).filter_by(event_key=event_key).first()


def _decision(
    db: Session,
    event_key: str,
    *,
    material: bool,
    reason: str | None,
    published: int,
    public_limit: int,
) -> tuple[str, str | None, bool, bool]:
    existing = _existing_decision(db, event_key)
    if existing:
        return existing[0], existing[1], existing[0] == "published", True
    if not material:
        return "suppressed", reason or "below_materiality_threshold", False, False
    if published < public_limit:
        return "published", None, True, False
    return "suppressed", "batch_density_limit", False, False


def _trade_drafts(
    db: Session,
    *,
    candidate_limit: int,
    public_limit: int,
    backfill_status: str,
    as_of: datetime,
) -> tuple[list[SystemEventDraft], dict[str, int]]:
    cutoff = as_of.date() - timedelta(days=730)
    rows = (
        db.query(CongressionalTrade, TrackedMember)
        .outerjoin(TrackedMember, TrackedMember.person_id == CongressionalTrade.person_id)
        .order_by(CongressionalTrade.disclosure_date.desc(), CongressionalTrade.id.desc())
        .limit(candidate_limit)
        .all()
    )
    # A row limit can split several members' filings on the last day.
    # Complete only those batches touched by the scan, without adding new ones.
    if rows and len(rows) == candidate_limit:
        last = rows[-1][0]
        members = {trade.person_id for trade, _ in rows if trade.disclosure_date == last.disclosure_date}
        rows.extend(
            db.query(CongressionalTrade, TrackedMember)
            .outerjoin(TrackedMember, TrackedMember.person_id == CongressionalTrade.person_id)
            .filter(CongressionalTrade.disclosure_date == last.disclosure_date,
                    CongressionalTrade.person_id.in_(members), CongressionalTrade.id < last.id)
            .order_by(CongressionalTrade.id.desc()).all()
        )
    grouped: dict[tuple[str, date | None], list[tuple[CongressionalTrade, TrackedMember | None]]] = defaultdict(list)
    for trade, member in rows:
        grouped[(trade.person_id, trade.disclosure_date)].append((trade, member))
    ordered = sorted(
        grouped.items(),
        key=lambda item: (item[0][1] or date.min, item[0][0]),
        reverse=True,
    )
    drafts: list[SystemEventDraft] = []
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    published = 0
    for (person_id, disclosure_date), trades in ordered:
        counts["scanned"] += 1
        member = trades[0][1]
        event_key = f"trade-batch:{_hash(person_id, disclosure_date)}"
        source_url = _https(next((row.source_url for row, _ in trades if row.source_url), None), HOUSE_DISCLOSURES)
        material = disclosure_date is not None and disclosure_date >= cutoff and member is not None
        reason = "missing_occurrence_date" if disclosure_date is None else "stale_source_record" if disclosure_date < cutoff else "unmatched_member" if member is None else None
        state, suppression, is_public, existing = _decision(
            db, event_key, material=material, reason=reason, published=published, public_limit=public_limit,
        )
        if existing:
            counts["existing"] += 1
        if is_public and not existing:
            published += 1
            counts["published"] += 1
        elif not existing:
            counts["suppressed"] += 1
        records = [{
            "asset": _text(row.asset_name, 180) or row.ticker or "Unspecified asset",
            "ticker": row.ticker,
            "transaction_type": row.transaction_type,
            "amount_range": row.amount_range,
            "transaction_date": row.transaction_date.isoformat() if row.transaction_date else None,
            "owner": row.owner,
            "reporting_gap": row.reporting_gap,
            "source_url": _https(row.source_url, source_url),
        } for row, _ in trades]
        person_name = member.display_name if member else person_id
        summary = (
            f"Official STOCK Act disclosures list {len(records)} transaction{'s' if len(records) != 1 else ''} "
            f"for {person_name} in the disclosure filed {disclosure_date or 'without a reported date'}. "
            "A disclosed transaction does not by itself establish a conflict of interest or wrongdoing."
        )
        occurred_at = _utc(disclosure_date or max(row.created_at for row, _ in trades))
        drafts.append(SystemEventDraft(
            event_key=event_key,
            event_type="congressional_trade_batch",
            source_type="stock_act_disclosure",
            source_record_id=_hash(person_id, disclosure_date),
            source_label="Official financial disclosure",
            source_url=source_url,
            occurred_at=occurred_at,
            publish_state=state,
            suppression_reason=suppression,
            backfill_status=backfill_status,
            importance=82 if len(records) >= 5 else 74,
            issue_slug="government-reform",
            person_id=person_id if member else None,
            payload={
                "label": "Congressional trade disclosure",
                "headline": f"{person_name} disclosed {len(records)} stock transaction{'s' if len(records) != 1 else ''}",
                "summary": summary,
                "issue": {"slug": "government-reform", "title": "Government Reform"},
                "person": _person(member) if member else None,
                "influence_entity_name": person_name,
                "influence_period": disclosure_date.isoformat() if disclosure_date else None,
                "influence_record_count": len(records),
                "influence_records": records,
                "influence_type": "STOCK Act disclosure",
                "influence_disclaimer": "A disclosed transaction does not by itself establish a conflict of interest or wrongdoing.",
            },
        ))
    return drafts, counts


def _entity_map(db: Session, source: _SectorSource) -> dict[str, Any]:
    return {
        str(getattr(row, source.entity_id_attr)): row
        for row in db.query(source.entity_model).filter(source.entity_model.is_active == 1).all()
    }


def _lobbying_drafts(db: Session, *, candidate_limit: int, public_limit: int, backfill_status: str, as_of: datetime) -> tuple[list[SystemEventDraft], dict[str, int]]:
    candidates: list[tuple[int, Any, _SectorSource, Any]] = []
    per_source = max(10, candidate_limit // len(_SOURCES))
    for source in _SOURCES:
        entities = _entity_map(db, source)
        for row in db.query(source.lobbying_model).order_by(source.lobbying_model.filing_year.desc(), source.lobbying_model.id.desc()).limit(per_source).all():
            entity = entities.get(str(getattr(row, source.lobbying_id_attr)))
            candidates.append((int(row.filing_year or 0), row, source, entity))
    candidates.sort(key=lambda item: (item[0], _utc(getattr(item[1], "created_at", None)).timestamp()), reverse=True)
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    drafts: list[SystemEventDraft] = []
    published = 0
    for filing_year, row, source, entity in candidates[:candidate_limit]:
        counts["scanned"] += 1
        entity_id = str(getattr(row, source.lobbying_id_attr))
        period = _text(row.filing_period, 60) or "Annual"
        identity = row.filing_uuid or row.dedupe_hash or _hash(source.sector, entity_id, filing_year, period)
        event_key = f"lobbying:{_hash(source.sector, identity)}"
        spend = max(float(row.income or 0), float(row.expenses or 0))
        source_url = f"https://lda.gov/api/v1/filings/{quote(str(row.filing_uuid))}/" if row.filing_uuid else LDA_SOURCE
        material = entity is not None and filing_year >= as_of.year - 2 and spend >= 50_000 and bool(row.filing_uuid)
        reason = "unmatched_entity" if entity is None else "stale_source_record" if filing_year < as_of.year - 2 else "below_materiality_threshold" if spend < 50_000 else "missing_source_detail" if not row.filing_uuid else None
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, published=published, public_limit=public_limit)
        if existing:
            counts["existing"] += 1
        elif is_public:
            published += 1; counts["published"] += 1
        else:
            counts["suppressed"] += 1
        entity_name = _text(getattr(entity, "display_name", None), 180) or entity_id
        issue = _ISSUES[source.sector]
        records = [{
            "registrant": _text(row.registrant_name, 180),
            "client": _text(row.client_name, 180),
            "issues": _text(row.lobbying_issues),
            "government_entities": _text(row.government_entities),
            "specific_issues": _text(row.specific_issues),
            "amount": spend,
            "source_url": source_url,
        }]
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="lobbying_filing", source_type="lda_filing",
            source_record_id=str(identity), source_label="LDA filing", source_url=source_url,
            occurred_at=_utc(getattr(row, "created_at", None)), publish_state=state,
            suppression_reason=suppression, backfill_status=backfill_status,
            importance=86 if spend >= 1_000_000 else 76, issue_slug=issue["slug"],
            payload={
                "label": "Lobbying disclosure", "headline": f"{entity_name} reported {_amount_label(spend)} in lobbying activity",
                "summary": f"The federal Lobbying Disclosure Act filing for {entity_name} reports {_amount_label(spend)} for {period} {filing_year}. A lobbying filing reports advocacy activity; it does not by itself establish improper influence.",
                "issue": issue, "entity_type": source.sector, "entity_id": entity_id,
                "influence_entity_name": entity_name, "influence_path": f"{source.path_prefix}/{entity_id}",
                "influence_amount": spend, "influence_period": f"{period} {filing_year}",
                "influence_record_count": 1, "influence_records": records,
                "influence_type": "Lobbying disclosure", "influence_agency": "Lobbying Disclosure Act",
                "influence_disclaimer": "A lobbying filing reports advocacy activity; it does not by itself establish improper influence.",
            },
        ))
    return drafts, counts


def _canonicalize_contract_event(
    db: Session, *, identity: str, event_key: str,
) -> SystemEvent | None:
    """Collapse sector mirrors onto one stable award event without losing engagement."""
    rows = (
        db.query(SystemEvent)
        .filter(
            SystemEvent.event_type == "government_contract_award",
            SystemEvent.source_record_id == identity,
        )
        .order_by(SystemEvent.id.asc())
        .all()
    )
    if not rows:
        return None
    target = next((row for row in rows if row.event_key == event_key), rows[0])
    old_keys = [row.event_key for row in rows if row.event_key != event_key]
    if old_keys:
        _move_event_engagement_group(db, old_keys, event_key)
    if target.event_key != event_key:
        target.event_key = event_key
    for row in rows:
        if row is not target:
            db.delete(row)
    db.flush()
    return target


def _normalize_existing_contract_events(db: Session, *, as_of: datetime) -> None:
    """Migrate legacy sector keys and withdraw future-dated public awards."""
    identities = {
        str(identity)
        for (identity,) in (
            db.query(SystemEvent.source_record_id)
            .filter(SystemEvent.event_type == "government_contract_award")
            .distinct()
            .all()
        )
    }
    for identity in identities:
        event_key = f"contract:{_hash(identity)}"
        target = _canonicalize_contract_event(db, identity=identity, event_key=event_key)
        if target is not None and _utc(target.occurred_at) > as_of:
            target.publish_state = "suppressed"
            target.suppression_reason = "future_source_record"
    db.flush()


def _contract_record_identity(row: Any) -> tuple[Any, ...]:
    """Identify one award record even when sector importers mirror it."""
    return (
        str(row.award_id or ""),
        row.start_date,
        row.end_date,
        float(row.award_amount or 0),
        _text(row.awarding_agency, 180),
        _text(row.description),
        _text(row.contract_type, 100),
    )


def _contract_drafts(db: Session, *, candidate_limit: int, public_limit: int, backfill_status: str, as_of: datetime) -> tuple[list[SystemEventDraft], dict[str, int]]:
    _normalize_existing_contract_events(db, as_of=as_of)
    grouped: dict[str, list[tuple[Any, _SectorSource, Any]]] = defaultdict(list)
    per_source = max(10, candidate_limit // len(_SOURCES))
    source_order = {source.sector: index for index, source in enumerate(_SOURCES)}
    for source in _SOURCES:
        entities = _entity_map(db, source)
        for row in db.query(source.contract_model).order_by(source.contract_model.start_date.desc(), source.contract_model.award_amount.desc(), source.contract_model.id.desc()).limit(per_source).all():
            entity = entities.get(str(getattr(row, source.contract_id_attr)))
            identity = str(row.award_id or row.dedupe_hash)
            grouped[identity].append((row, source, entity))

    candidates: list[tuple[date, str, list[tuple[Any, _SectorSource, Any]]]] = []
    for identity, entries in grouped.items():
        start_date = max((entry[0].start_date or date.min) for entry in entries)
        candidates.append((start_date, identity, entries))
    candidates.sort(
        key=lambda item: (
            item[0] <= as_of.date(),
            item[0],
            max(float(entry[0].award_amount or 0) for entry in item[2]),
        ),
        reverse=True,
    )

    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    drafts: list[SystemEventDraft] = []
    published = 0
    cutoff = as_of.date() - timedelta(days=730)
    for start_date, identity, entries in candidates[:candidate_limit]:
        counts["scanned"] += 1
        row, source, entity = max(
            entries,
            key=lambda entry: (
                entry[2] is not None,
                entry[0].start_date or date.min,
                float(entry[0].award_amount or 0),
                -source_order[entry[1].sector],
            ),
        )
        entity_id = str(getattr(row, source.contract_id_attr))
        event_key = f"contract:{_hash(identity)}"
        unique_rows: dict[tuple[Any, ...], Any] = {}
        for item, _, _ in entries:
            unique_rows.setdefault(_contract_record_identity(item), item)
        rows = list(unique_rows.values())
        amount = max(float(item.award_amount or 0) for item in rows)
        source_url = f"https://www.usaspending.gov/award/{quote(str(row.award_id), safe='')}/" if row.award_id else USASPENDING_SOURCE
        material = (
            entity is not None
            and start_date != date.min
            and cutoff <= start_date <= as_of.date()
            and amount >= 1_000_000
            and bool(row.award_id)
        )
        reason = (
            "unmatched_entity" if entity is None
            else "missing_occurrence_date" if start_date == date.min
            else "future_source_record" if start_date > as_of.date()
            else "stale_source_record" if start_date < cutoff
            else "below_materiality_threshold" if amount < 1_000_000
            else "missing_source_detail" if not row.award_id
            else None
        )
        existing_event = _canonicalize_contract_event(db, identity=str(identity), event_key=event_key)
        if existing_event is not None and not material:
            existing_event.publish_state = "suppressed"
            existing_event.suppression_reason = reason
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, published=published, public_limit=public_limit)
        if existing:
            counts["existing"] += 1
        elif is_public:
            published += 1
            counts["published"] += 1
        else:
            counts["suppressed"] += 1
        entity_name = _text(getattr(entity, "display_name", None), 180) or entity_id
        issue = _ISSUES[source.sector]
        records = [{
            "award_id": item.award_id, "description": _text(item.description), "amount": float(item.award_amount or 0),
            "agency": _text(item.awarding_agency, 180), "start_date": item.start_date.isoformat() if item.start_date else None,
            "end_date": item.end_date.isoformat() if item.end_date else None, "contract_type": _text(item.contract_type, 100),
            "source_url": source_url,
        } for item in sorted(rows, key=lambda item: (item.start_date or date.min, item.id), reverse=True)]
        modification_text = f" across {len(records)} award records or modifications" if len(records) > 1 else ""
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="government_contract_award", source_type="usaspending_award",
            source_record_id=str(identity), source_label="USASpending.gov award", source_url=source_url,
            occurred_at=_utc(None if start_date == date.min else start_date), publish_state=state,
            suppression_reason=suppression, backfill_status=backfill_status,
            importance=90 if amount >= 100_000_000 else 82, issue_slug=issue["slug"],
            payload={
                "label": "Federal contract award", "headline": f"{entity_name} received a {_amount_label(amount)} federal award",
                "summary": f"USASpending.gov reports a {_amount_label(amount)} award to {entity_name}{f' from {row.awarding_agency}' if row.awarding_agency else ''}{modification_text}. A federal award does not by itself establish favoritism or wrongdoing.",
                "issue": issue, "entity_type": source.sector, "entity_id": entity_id,
                "influence_entity_name": entity_name, "influence_path": f"{source.path_prefix}/{entity_id}",
                "influence_amount": amount, "influence_period": start_date.isoformat() if start_date != date.min else None,
                "influence_record_count": len(records), "influence_records": records,
                "influence_type": row.contract_type or "Federal award", "influence_agency": row.awarding_agency,
                "influence_disclaimer": "A federal award does not by itself establish favoritism or wrongdoing.",
            },
        ))
    return drafts, counts

def _enforcement_drafts(db: Session, *, candidate_limit: int, public_limit: int, backfill_status: str, as_of: datetime) -> tuple[list[SystemEventDraft], dict[str, int]]:
    candidates: list[tuple[date, Any, _SectorSource, Any]] = []
    per_source = max(10, candidate_limit // len(_SOURCES))
    for source in _SOURCES:
        entities = _entity_map(db, source)
        for row in db.query(source.enforcement_model).order_by(source.enforcement_model.case_date.desc(), source.enforcement_model.penalty_amount.desc(), source.enforcement_model.id.desc()).limit(per_source).all():
            entity = entities.get(str(getattr(row, source.enforcement_id_attr)))
            candidates.append((row.case_date or date.min, row, source, entity))
    candidates.sort(key=lambda item: (item[0], float(item[1].penalty_amount or 0)), reverse=True)
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    drafts: list[SystemEventDraft] = []
    published = 0
    cutoff = as_of.date() - timedelta(days=730)
    for case_date, row, source, entity in candidates[:candidate_limit]:
        counts["scanned"] += 1
        entity_id = str(getattr(row, source.enforcement_id_attr))
        identity = row.dedupe_hash or _hash(source.sector, entity_id, row.case_title, case_date)
        event_key = f"enforcement:{_hash(source.sector, identity)}"
        amount = float(row.penalty_amount or 0)
        source_url = _https(row.case_url, "")
        material = entity is not None and case_date != date.min and case_date >= cutoff and bool(source_url) and (amount >= 100_000 or bool(row.enforcement_type))
        reason = "unmatched_entity" if entity is None else "missing_occurrence_date" if case_date == date.min else "stale_source_record" if case_date < cutoff else "missing_source_url" if not source_url else "below_materiality_threshold"
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, published=published, public_limit=public_limit)
        if existing:
            counts["existing"] += 1
        elif is_public:
            published += 1; counts["published"] += 1
        else:
            counts["suppressed"] += 1
        entity_name = _text(getattr(entity, "display_name", None), 180) or entity_id
        issue = _ISSUES[source.sector]
        title = _text(row.case_title, 220) or "Official enforcement action"
        records = [{
            "title": title, "description": _text(row.description), "penalty_amount": amount or None,
            "agency": _text(row.source, 160), "enforcement_type": _text(row.enforcement_type, 120),
            "case_date": case_date.isoformat() if case_date != date.min else None, "source_url": source_url,
        }]
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="enforcement_action", source_type="official_enforcement_action",
            source_record_id=str(identity), source_label=_text(row.source, 100) or "Official enforcement record",
            source_url=source_url or "https://www.justice.gov/", occurred_at=_utc(None if case_date == date.min else case_date),
            publish_state=state, suppression_reason=suppression, backfill_status=backfill_status,
            importance=94 if amount >= 10_000_000 else 86, issue_slug=issue["slug"],
            payload={
                "label": row.enforcement_type or "Enforcement action", "headline": f"{entity_name}: {title}",
                "summary": f"An official enforcement source reports {title} involving {entity_name}{f' with a reported {_amount_label(amount)} penalty' if amount else ''}. This card reports the official action and does not add findings beyond the cited record.",
                "issue": issue, "entity_type": source.sector, "entity_id": entity_id,
                "influence_entity_name": entity_name, "influence_path": f"{source.path_prefix}/{entity_id}",
                "influence_amount": amount or None, "influence_period": case_date.isoformat() if case_date != date.min else None,
                "influence_record_count": 1, "influence_records": records,
                "influence_type": row.enforcement_type, "influence_agency": row.source,
                "influence_disclaimer": "This card reports the official action and does not add findings beyond the cited record.",
            },
        ))
    return drafts, counts


def reconcile_phase3_influence_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 2,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, dict[str, int]]:
    """Reconcile every missing Phase 3 stream with per-stream density limits."""

    now = _utc(as_of)
    builders = {
        "trades": _trade_drafts,
        "lobbying": _lobbying_drafts,
        "contracts": _contract_drafts,
        "enforcement": _enforcement_drafts,
    }
    results: dict[str, dict[str, int]] = {}
    for name, builder in builders.items():
        drafts, counts = builder(
            db,
            candidate_limit=candidate_limit,
            public_limit=public_limit,
            backfill_status=backfill_status,
            as_of=now,
        )
        for draft in drafts:
            publish_system_event(db, draft)
        results[name] = counts
    return results

