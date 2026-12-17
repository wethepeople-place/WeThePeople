"""Read-only, source-first issue endpoints."""

import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from services.issue_jobs import search_issue_jobs
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS, POSTING_TOPICS
from services.bill_ai_summary import cached_ai_summary, schedule_summary_generation
from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH, validate_fixture
from models.database import Bill, SourceDocument, get_db
from models.auth_models import User
from models.civic_models import AgendaProposal
from models.issue_models import AgendaImportanceVote, EvidenceObservation, EvidenceSeries, Issue, IssueBill
from models.response_schemas import (
    IssueAgendaResponse,
    IssueBillsResponse,
    IssueEvidenceResponse,
    IssueSummaryResponse,
)
from services.issue_connections import (
    agenda_priority_series,
    bill_match_note,
    matched_bills_query,
)
from services.issue_money import agenda_money_series
from services.jwt_auth import get_current_user, get_optional_user
from utils.congress_urls import congress_bill_url


router = APIRouter(prefix="/issues", tags=["issues"])
ISSUE_BILL_LIMIT = 25


def _bill_summary_text(bill: Bill) -> str | None:
    if bill.summary_text and bill.summary_text.strip():
        return bill.summary_text.strip()
    cached = cached_ai_summary(bill)
    if cached:
        return cached
    schedule_summary_generation(bill.bill_id)
    return None


def _bill_summary_source(bill: Bill) -> str:
    if bill.summary_text and bill.summary_text.strip():
        return "crs"
    return "ai" if cached_ai_summary(bill) else "unavailable"


def _available_topics(db: Session, definitions: tuple[dict[str, str], ...]) -> list[dict[str, str | None]]:
    """Return only supplemental topics that have been installed in the canonical issue table."""
    slugs = [item["slug"] for item in definitions]
    issues = {issue.slug: issue for issue in db.query(Issue).filter(Issue.slug.in_(slugs)).all()}
    return [
        {"slug": issue.slug, "title": issue.title, "summary": issue.summary}
        for definition in definitions
        if (issue := issues.get(definition["slug"])) is not None
    ]


def _approved_community_topics(db: Session) -> list[dict[str, str | None]]:
    rows = (
        db.query(AgendaProposal, Issue)
        .join(Issue, Issue.slug == AgendaProposal.approved_issue_slug)
        .filter(AgendaProposal.status == "approved")
        .order_by(
            AgendaProposal.support_count.desc(),
            AgendaProposal.created_at.asc(),
        )
        .all()
    )
    return [
        {"slug": issue.slug, "title": issue.title, "summary": issue.summary}
        for proposal, issue in rows
    ]


def _merge_topics(*groups: list[dict[str, str | None]]) -> list[dict[str, str | None]]:
    merged: list[dict[str, str | None]] = []
    seen: set[str] = set()
    for group in groups:
        for topic in group:
            slug = str(topic["slug"])
            if slug in seen:
                continue
            seen.add(slug)
            merged.append(topic)
    return merged


def _rank_topics(
    db: Session,
    topics: list[dict[str, str | None]],
    number_key: str,
    viewer: User | None = None,
) -> list[dict[str, str | int | None]]:
    """Rank one agenda list by its public Yes tally."""
    slugs = [str(topic["slug"]) for topic in topics]
    totals = {slug: {"yes": 0, "no": 0} for slug in slugs}
    if slugs:
        for issue_slug, choice, count in (
            db.query(
                AgendaImportanceVote.issue_slug,
                AgendaImportanceVote.choice,
                func.count(AgendaImportanceVote.user_id),
            )
            .filter(AgendaImportanceVote.issue_slug.in_(slugs))
            .group_by(AgendaImportanceVote.issue_slug, AgendaImportanceVote.choice)
            .all()
        ):
            totals[str(issue_slug)][str(choice)] = int(count)

    viewer_choices: dict[str, str] = {}
    if viewer is not None and slugs:
        viewer_choices = {
            str(issue_slug): str(choice)
            for issue_slug, choice in (
                db.query(AgendaImportanceVote.issue_slug, AgendaImportanceVote.choice)
                .filter(
                    AgendaImportanceVote.user_id == viewer.id,
                    AgendaImportanceVote.issue_slug.in_(slugs),
                )
                .all()
            )
        }

    original_position = {str(topic["slug"]): index for index, topic in enumerate(topics)}
    ranked = sorted(
        topics,
        key=lambda topic: (
            -totals[str(topic["slug"])]["yes"],
            original_position[str(topic["slug"])],
        ),
    )
    return [
        {
            **topic,
            number_key: index,
            "yes_count": totals[str(topic["slug"])]["yes"],
            "no_count": totals[str(topic["slug"])]["no"],
            "total_count": (
                totals[str(topic["slug"])]["yes"] + totals[str(topic["slug"])]["no"]
            ),
            "viewer_choice": viewer_choices.get(str(topic["slug"])),
        }
        for index, topic in enumerate(ranked, start=1)
    ]


def _seed_agenda_topics(
    db: Session,
    priority_items: list[dict] | None = None,
) -> list[dict[str, str | None]]:
    """Return installed seed topics without exposing their former source ranking."""
    if priority_items is None:
        payload = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
        validate_fixture(payload)
        priority_items = payload["items"]
    definitions = tuple(
        {
            "slug": str(item["slug"]),
            "title": str(item["title"]),
            "summary": str(item["summary"]),
        }
        for item in priority_items
    )
    return _available_topics(db, definitions)


def _all_agenda_topics(
    db: Session,
    priority_items: list[dict] | None = None,
) -> list[dict[str, str | None]]:
    return _merge_topics(
        # When response totals are tied, keep WeThePeople's community agendas first.
        # The public Yes tally still controls the ranking as soon as members vote.
        _available_topics(db, ADDITIONAL_AGENDA_TOPICS),
        _approved_community_topics(db),
        _seed_agenda_topics(db, priority_items),
    )


def _ranked_agenda_topics(
    db: Session,
    viewer: User | None = None,
    priority_items: list[dict] | None = None,
) -> list[dict[str, str | int | None]]:
    """Return every native Agenda topic in one Yes-ranked list."""
    return _rank_topics(
        db,
        _all_agenda_topics(db, priority_items),
        "agenda_number",
        viewer,
    )


def _bill_count(slug: str, db: Session) -> int:
    explicit_ids = {
        bill_id for bill_id, in db.query(IssueBill.bill_id).filter(IssueBill.issue_slug == slug)
    }
    matched_ids = {bill_id for bill_id, in matched_bills_query(db, slug).with_entities(Bill.bill_id)}
    return len(explicit_ids | matched_ids)


@router.get("", response_model=IssueAgendaResponse)
def list_issue_agenda(
    db: Session = Depends(get_db),
    viewer: User | None = Depends(get_optional_user),
):
    """Return every native Agenda topic in one member-ranked list."""
    payload = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    validate_fixture(payload)
    priority_items = payload["items"]
    approved_topics = _approved_community_topics(db)
    items = _ranked_agenda_topics(db, viewer, priority_items)
    agenda_number_by_slug = {
        str(topic["slug"]): topic["agenda_number"] for topic in items
    }
    posting_topics = _merge_topics(
        _available_topics(db, POSTING_TOPICS),
        approved_topics,
    )
    posting_topics = [
        {
            **topic,
            "agenda_number": agenda_number_by_slug.get(str(topic["slug"])),
        }
        for topic in posting_topics
    ]

    return {
        "total": len(items),
        "items": items,
        "posting_topics": posting_topics,
    }


class AgendaImportanceUpdate(BaseModel):
    choice: Literal["yes", "no"]


@router.put("/{slug}/importance")
def update_agenda_importance(
    slug: str,
    body: AgendaImportanceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    agenda_slugs = {
        str(topic["slug"])
        for topic in _all_agenda_topics(db)
    }
    if slug not in agenda_slugs:
        raise HTTPException(status_code=404, detail="Agenda topic not found")

    vote = db.get(AgendaImportanceVote, (slug, user.id))
    if vote is None:
        vote = AgendaImportanceVote(issue_slug=slug, user_id=user.id, choice=body.choice)
        db.add(vote)
    else:
        vote.choice = body.choice
    db.commit()

    counts = {"yes": 0, "no": 0}
    for choice, count in (
        db.query(AgendaImportanceVote.choice, func.count(AgendaImportanceVote.user_id))
        .filter(AgendaImportanceVote.issue_slug == slug)
        .group_by(AgendaImportanceVote.choice)
        .all()
    ):
        counts[str(choice)] = int(count)
    return {
        "issue_slug": slug,
        "yes_count": counts["yes"],
        "no_count": counts["no"],
        "total_count": counts["yes"] + counts["no"],
        "viewer_choice": body.choice,
    }


def _get_issue_or_404(slug: str, db: Session) -> Issue:
    issue = db.get(Issue, slug)
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue


@router.get("/federal-jobs/directory")
def get_federal_jobs_directory(
    topic: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Return a public USAJOBS directory, optionally narrowed to one Agenda topic."""
    selected_issue = None
    if topic:
        selected_issue = _get_issue_or_404(topic, db)

    try:
        if selected_issue is None:
            result = search_issue_jobs("jobs-unemployment", "Jobs & unemployment", limit=limit)
        else:
            result = search_issue_jobs(selected_issue.slug, selected_issue.title, limit=limit)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="USAJOBS is not configured") from exc
    if "error" in result:
        raise HTTPException(status_code=502, detail="USAJOBS is temporarily unavailable")

    return {
        "topic": (
            {"slug": selected_issue.slug, "title": selected_issue.title}
            if selected_issue is not None
            else None
        ),
        "total": result["total"],
        "jobs": result["jobs"],
        "selection": result["selection"],
        "source": {
            "url": "https://www.usajobs.gov/",
            "publisher": "USAJOBS",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        },
    }


def _source(source: SourceDocument | None) -> dict:
    """Return normalized provenance, failing closed when it is incomplete."""
    if (
        source is None
        or not source.url
        or not source.url.lower().startswith("https://")
        or not source.publisher
        or source.retrieved_at is None
    ):
        raise HTTPException(status_code=503, detail="Authoritative source metadata is incomplete")
    return {
        "url": source.url,
        "publisher": source.publisher,
        "retrieved_at": source.retrieved_at.isoformat(),
    }


@router.get("/{slug}", response_model=IssueSummaryResponse)
def get_issue(slug: str, db: Session = Depends(get_db)):
    issue = _get_issue_or_404(slug, db)
    return {
        "slug": issue.slug,
        "title": issue.title,
        "summary": issue.summary,
        "evidence_series_count": (
            db.query(EvidenceSeries).filter(EvidenceSeries.issue_slug == slug).count() + 1
        ),
        "bill_count": _bill_count(slug, db),
    }


@router.get("/{slug}/evidence", response_model=IssueEvidenceResponse)
def get_issue_evidence(slug: str, db: Session = Depends(get_db)):
    issue = _get_issue_or_404(slug, db)
    rows = (
        db.query(EvidenceSeries)
        .options(
            joinedload(EvidenceSeries.source),
            selectinload(EvidenceSeries.observations).joinedload(EvidenceObservation.source),
        )
        .filter(EvidenceSeries.issue_slug == slug)
        .order_by(EvidenceSeries.key)
        .all()
    )
    series = []
    for row in rows:
        observations = sorted(row.observations, key=lambda item: item.observation_date)
        series.append(
            {
                "key": row.key,
                "title": row.title,
                "unit": row.unit,
                "geography": {"type": row.geography_type, "id": row.geography_id},
                "source": _source(row.source),
                "observations": [
                    {
                        "date": item.observation_date.isoformat(),
                        "value": item.value,
                        "source_record_id": item.source_record_id,
                        "source": _source(item.source),
                    }
                    for item in observations
                ],
            }
        )
    priority_series = agenda_priority_series(slug)
    if priority_series is not None:
        series.insert(0, priority_series)
    elif not series:
        # Every approved community agenda starts with a truthful first number:
        # its live public Yes tally. This keeps the standard numbers + money
        # visual populated while richer official evidence is connected later.
        yes_count = (
            db.query(func.count(AgendaImportanceVote.user_id))
            .filter(
                AgendaImportanceVote.issue_slug == slug,
                AgendaImportanceVote.choice == "yes",
            )
            .scalar()
            or 0
        )
        now = datetime.now(timezone.utc)
        source = {
            "url": f"https://wethepeople.place/issues/{slug}",
            "publisher": "WeThePeople community agenda",
            "retrieved_at": now.isoformat(),
        }
        series.append({
            "key": "wtp-community-agenda-yes-responses",
            "title": f"Community members marking {issue.title} important",
            "unit": "Yes responses",
            "geography": {"type": "community", "id": "WeThePeople"},
            "source": source,
            "observations": [{
                "date": now.date().isoformat(),
                "value": int(yes_count),
                "source_record_id": f"agenda-importance-{slug}",
                "source": source,
            }],
        })
    return {"issue_slug": slug, "total": len(series), "series": series}


@router.get("/{slug}/money")
def get_issue_money(slug: str, db: Session = Depends(get_db)):
    """Return the relevant official federal-dollar series for an Agenda topic."""
    _get_issue_or_404(slug, db)
    series = agenda_money_series(slug)
    if series is None:
        raise HTTPException(status_code=503, detail="Federal money context is temporarily unavailable")
    return {"issue_slug": slug, "series": series}


@router.get("/{slug}/bills", response_model=IssueBillsResponse)
def get_issue_bills(slug: str, db: Session = Depends(get_db)):
    _get_issue_or_404(slug, db)
    reviewed_rows = (
        db.query(IssueBill)
        .options(joinedload(IssueBill.source), joinedload(IssueBill.bill))
        .join(Bill, Bill.bill_id == IssueBill.bill_id)
        .filter(IssueBill.issue_slug == slug)
        .order_by(Bill.congress.desc(), Bill.bill_type, Bill.bill_number)
        .all()
    )
    bills = [
        {
            "bill_id": row.bill.bill_id,
            "congress": row.bill.congress,
            "bill_type": row.bill.bill_type,
            "bill_number": row.bill.bill_number,
            "title": row.bill.title,
            "policy_area": row.bill.policy_area,
            "phase": row.phase,
            "status_bucket": row.bill.status_bucket,
            "status_reason": row.bill.status_reason,
            "latest_action_text": row.bill.latest_action_text,
            "latest_action_date": (
                row.bill.latest_action_date.isoformat() if row.bill.latest_action_date else None
            ),
            "relevance_note": row.relevance_note,
            "summary_text": _bill_summary_text(row.bill),
            "subjects_json": list(row.bill.subjects_json or [])[:5],
            "summary_source": _bill_summary_source(row.bill),
            "source": _source(row.source),
        }
        for row in reviewed_rows
    ]
    seen = {item["bill_id"] for item in bills}
    matched_rows = (
        matched_bills_query(db, slug)
        .order_by(Bill.latest_action_date.desc(), Bill.congress.desc(), Bill.bill_number.desc())
        .limit(ISSUE_BILL_LIMIT + len(seen))
        .all()
    )
    for bill in matched_rows:
        if bill.bill_id in seen or len(bills) >= ISSUE_BILL_LIMIT:
            continue
        source_url = congress_bill_url(bill.congress, bill.bill_type, bill.bill_number)
        if source_url is None:
            continue
        phase = (
            "enacted"
            if bill.status_bucket == "enacted"
            else ("current" if bill.congress == 119 else "past")
        )
        bills.append({
            "bill_id": bill.bill_id,
            "congress": bill.congress,
            "bill_type": bill.bill_type,
            "bill_number": bill.bill_number,
            "title": bill.title,
            "policy_area": bill.policy_area,
            "phase": phase,
            "status_bucket": bill.status_bucket,
            "status_reason": bill.status_reason,
            "latest_action_text": bill.latest_action_text,
            "latest_action_date": bill.latest_action_date.isoformat() if bill.latest_action_date else None,
            "relevance_note": bill_match_note(slug, bill),
            "summary_text": _bill_summary_text(bill),
            "subjects_json": list(bill.subjects_json or [])[:5],
            "summary_source": _bill_summary_source(bill),
            "source": {
                "url": source_url,
                "publisher": "Congress.gov",
                "retrieved_at": bill.updated_at.isoformat(),
            },
        })
        seen.add(bill.bill_id)
    return {"issue_slug": slug, "total": _bill_count(slug, db), "bills": bills}


@router.get("/{slug}/federal-jobs")
def get_issue_federal_jobs(slug: str, db: Session = Depends(get_db)):
    """Match current public USAJOBS listings to the issue used by feed content."""
    issue = _get_issue_or_404(slug, db)
    try:
        result = search_issue_jobs(slug, issue.title, limit=12)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="USAJOBS is not configured") from exc
    if "error" in result:
        raise HTTPException(status_code=502, detail="USAJOBS is temporarily unavailable")
    return {
        "issue_slug": slug,
        "total": result["total"],
        "jobs": result["jobs"],
        "selection": result["selection"],
        "source": {
            "url": "https://www.usajobs.gov/",
            "publisher": "USAJOBS",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        },
    }


