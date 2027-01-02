"""Read-only, source-backed tools for Civic Guide.

The model never receives database access. It can request only the small,
validated functions declared in GUIDE_TOOL_SCHEMAS, and each function returns a
bounded projection of existing PoliticsGram data with primary-source links.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import and_, desc, func, or_

from models.database import (
    Bill,
    MemberBillGroundTruth,
    MemberVote,
    SessionLocal,
    TrackedMember,
    Vote,
)
from models.issue_models import AgendaGuideSnapshot, EvidenceSeries, Issue, IssueBill
from services.guide_influence_tools import (
    INFLUENCE_TOOL_SCHEMAS,
    get_entity_influence,
    search_sector_entities,
)
from services.issue_connections import matched_bills_query
from services.issue_jobs import search_issue_jobs


def _exact_bill_id_from_query(query: str) -> str | None:
    """Resolve an explicit bill number plus Congress from natural language."""
    text = str(query or "").casefold()
    canonical = re.search(
        r"\b(hr|s|hjres|sjres|hconres|sconres|hres|sres)(\d+)-(\d+)\b",
        re.sub(r"[^a-z0-9-]", "", text),
    )
    if canonical:
        return (
            f"{canonical.group(1)}{canonical.group(2)}-"
            f"{canonical.group(3)}"
        )

    type_patterns = (
        ("hjres", r"h\s*\.?\s*j\s*\.?\s*res\s*\.?"),
        ("sjres", r"s\s*\.?\s*j\s*\.?\s*res\s*\.?"),
        ("hconres", r"h\s*\.?\s*con\s*\.?\s*res\s*\.?"),
        ("sconres", r"s\s*\.?\s*con\s*\.?\s*res\s*\.?"),
        ("hres", r"h\s*\.?\s*res\s*\.?"),
        ("sres", r"s\s*\.?\s*res\s*\.?"),
        ("hr", r"h\s*\.?\s*r\s*\.?"),
        ("s", r"s\s*\.?"),
    )
    bill_type = None
    bill_number = None
    for key, pattern in type_patterns:
        match = re.search(rf"\b(?:{pattern})\s*(\d+)\b", text)
        if match:
            bill_type = key
            bill_number = match.group(1)
            break

    congress_match = re.search(
        r"\b(\d{3})(?:st|nd|rd|th)?\s+congress\b",
        text,
    )
    if not bill_type or not bill_number or not congress_match:
        return None
    return f"{bill_type}{bill_number}-{congress_match.group(1)}"


def _bill_source_url(bill: Bill) -> str:
    type_paths = {
        "hr": "house-bill",
        "s": "senate-bill",
        "hjres": "house-joint-resolution",
        "sjres": "senate-joint-resolution",
        "hconres": "house-concurrent-resolution",
        "sconres": "senate-concurrent-resolution",
        "hres": "house-resolution",
        "sres": "senate-resolution",
    }
    bill_type = (bill.bill_type or "hr").lower()
    return (
        f"https://www.congress.gov/bill/{bill.congress}th-congress/"
        f"{type_paths.get(bill_type, 'house-bill')}/{bill.bill_number}"
    )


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


def _bill_number_label(bill: Bill) -> str:
    label = _BILL_TYPE_LABELS.get((bill.bill_type or "").lower(), (bill.bill_type or "").upper())
    return f"{label} {bill.bill_number}".strip()


def _metadata_sponsors(bill: Bill) -> list[dict[str, Any]]:
    metadata = bill.metadata_json
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except (TypeError, ValueError):
            return []
    if not isinstance(metadata, dict):
        return []

    rows = metadata.get("sponsors") or []
    if not isinstance(rows, list):
        return []

    sponsors = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        bioguide_id = str(row.get("bioguideId") or row.get("bioguide_id") or "").strip()
        if not bioguide_id:
            continue
        sponsors.append({
            "bioguide_id": bioguide_id,
            "role": "sponsor",
            "person_id": None,
            "display_name": str(row.get("fullName") or bioguide_id).strip(),
            "party": row.get("party"),
            "state": row.get("state"),
        })
    return sponsors


def _bill_sponsors(db, bills: list[Bill]) -> dict[str, list[dict[str, Any]]]:
    bill_ids = [bill.bill_id for bill in bills]
    if not bill_ids:
        return {}

    rows = (
        db.query(MemberBillGroundTruth, TrackedMember)
        .outerjoin(
            TrackedMember,
            TrackedMember.bioguide_id == MemberBillGroundTruth.bioguide_id,
        )
        .filter(MemberBillGroundTruth.bill_id.in_(bill_ids))
        .all()
    )
    by_bill: dict[str, list[dict[str, Any]]] = {}
    for ground_truth, member in rows:
        raw_role = str(ground_truth.role or "").strip().casefold()
        role = "sponsor" if raw_role in ("sponsor", "sponsored") else "cosponsor"
        by_bill.setdefault(ground_truth.bill_id, []).append({
            "bioguide_id": ground_truth.bioguide_id,
            "role": role,
            "person_id": member.person_id if member else None,
            "display_name": (
                member.display_name if member else ground_truth.bioguide_id
            ),
            "party": member.party if member else None,
            "state": member.state if member else None,
        })

    for bill in bills:
        metadata_sponsors = _metadata_sponsors(bill)
        current = by_bill.setdefault(bill.bill_id, [])
        primary = next((row for row in current if row["role"] == "sponsor"), None)
        metadata_primary = metadata_sponsors[0] if metadata_sponsors else None
        if primary is None and metadata_primary:
            current.insert(0, metadata_primary)
        elif (
            primary
            and metadata_primary
            and primary.get("display_name") == primary.get("bioguide_id")
        ):
            primary.update({
                "display_name": metadata_primary.get("display_name"),
                "party": metadata_primary.get("party"),
                "state": metadata_primary.get("state"),
            })
    return by_bill


def _legislation_issue_slug(query: str, db=None) -> str:
    prompt = str(query or "").casefold()

    # Resolve established civic language without requiring a database round-trip.
    # Unknown topics fall through to the live agenda registry, so newly approved
    # community agendas become available without another code deployment.
    aliases = (
        (("hemp", "cannabis", "marijuana"), "hemp-cannabis"),
        (("police conduct", "police misconduct", "qualified immunity", "body camera"), "police-conduct"),
        (("artificial intelligence", " ai ", "deepfake", "foundation model"), "ai-safety"),
        (("immigration", "border", "asylum"), "immigration"),
        (("health care", "healthcare", "medicare", "medicaid", "prescription"), "health-care-reform"),
        (("economy", "inflation", "tax", "wage"), "economy"),
        (("housing", "homeless", "poverty", "hunger"), "poverty-hunger-homelessness"),
        (("climate", "environment", "emission"), "climate-environment"),
        (("education", "school", "student loan"), "education-student-debt"),
        (("defense", "military", "veteran"), "defense"),
    )
    padded = f" {prompt} "
    for terms, slug in aliases:
        if any(term in padded for term in terms):
            return slug

    owns_session = db is None
    session = db or SessionLocal()
    try:
        match = _best_agenda_match(session, prompt)
        if match is not None:
            return match.slug
    finally:
        if owns_session:
            session.close()
    return "uncategorized"


def _bill_contact_path(bill: Bill, issue_slug: str) -> str:
    params = urlencode({
        "issue": issue_slug,
        "bill_id": bill.bill_id,
        "bill_number": _bill_number_label(bill),
        "bill_title": str(bill.title or "")[:500],
    })
    return f"/politics/find-rep?{params}"


_AGENDA_QUERY_STOP_WORDS = {
    "about", "agenda", "agendas", "bill", "bills", "current", "federal",
    "find", "issue", "issues", "latest", "new", "show", "tell", "the",
    "today", "update", "updates", "what", "with",
}


def _agenda_score(issue: Issue, query: str) -> int:
    normalized = re.sub(r"[^a-z0-9]+", " ", str(query or "").casefold()).strip()
    if not normalized:
        return 1
    title = re.sub(r"[^a-z0-9]+", " ", str(issue.title or "").casefold()).strip()
    slug = str(issue.slug or "").casefold()
    summary = re.sub(r"[^a-z0-9]+", " ", str(issue.summary or "").casefold()).strip()
    score = 0
    if normalized == title or normalized == slug.replace("-", " "):
        score += 500
    if title and title in normalized:
        score += 240
    if slug and slug.replace("-", " ") in normalized:
        score += 220
    if normalized in title or normalized in summary:
        score += 100
    query_tokens = {
        token for token in normalized.split()
        if len(token) >= 3 and token not in _AGENDA_QUERY_STOP_WORDS
    }
    title_tokens = set(title.split())
    summary_tokens = set(summary.split())
    score += 30 * len(query_tokens & title_tokens)
    score += 8 * len(query_tokens & summary_tokens)
    return score


def _agenda_matches(db, query: str, limit: int = 6) -> list[tuple[int, Issue]]:
    rows = db.query(Issue).filter(Issue.slug != "uncategorized").all()
    ranked = sorted(
        ((_agenda_score(issue, query), issue) for issue in rows),
        key=lambda item: (item[0], str(item[1].title or "")),
        reverse=True,
    )
    return [item for item in ranked if item[0] > 0][:max(1, min(limit, 8))]


def _best_agenda_match(db, query: str) -> Issue | None:
    matches = _agenda_matches(db, query, 1)
    if not matches:
        return None
    score, issue = matches[0]
    return issue if score >= 30 else None


def search_agendas(query: str, limit: int = 6) -> dict[str, Any]:
    """Resolve live national and community agendas from the canonical issue registry."""
    term = str(query or "").strip()[:160]
    limit = max(1, min(int(limit or 6), 8))
    db = SessionLocal()
    try:
        matches = _agenda_matches(db, term, limit)
        snapshots = {
            row.issue_slug: row
            for row in db.query(AgendaGuideSnapshot).filter(
                AgendaGuideSnapshot.issue_slug.in_([issue.slug for _, issue in matches])
            ).all()
        } if matches else {}
        agendas = []
        for score, issue in matches:
            snapshot = snapshots.get(issue.slug)
            agendas.append({
                "slug": issue.slug,
                "title": issue.title,
                "summary": issue.summary,
                "agenda_path": f"/issues/{issue.slug}",
                "relevance_score": score,
                "last_scanned_at": (
                    snapshot.refreshed_at.isoformat()
                    if snapshot and snapshot.refreshed_at
                    else None
                ),
            })
        return {"query": term, "agendas": agendas}
    finally:
        db.close()


def get_agenda_context(issue_slug: str, limit: int = 6) -> dict[str, Any]:
    """Return current, source-backed evidence for any agenda in the database."""
    safe_slug = re.sub(r"[^a-z0-9-]", "", str(issue_slug or "").casefold())[:100]
    limit = max(1, min(int(limit or 6), 8))
    db = SessionLocal()
    try:
        issue = db.get(Issue, safe_slug)
        if issue is None or safe_slug == "uncategorized":
            raise ValueError("Agenda was not found")

        explicit_ids = [
            value for value, in db.query(IssueBill.bill_id)
            .filter(IssueBill.issue_slug == safe_slug)
            .all()
        ]
        explicit = (
            db.query(Bill).filter(Bill.bill_id.in_(explicit_ids)).all()
            if explicit_ids else []
        )
        automatic = matched_bills_query(db, safe_slug).limit(max(24, limit * 4)).all()
        merged = {bill.bill_id: bill for bill in [*explicit, *automatic]}
        rows = sorted(
            merged.values(),
            key=lambda bill: (
                (bill.latest_action_date or bill.introduced_date).isoformat()
                if (bill.latest_action_date or bill.introduced_date)
                else "",
                int(bill.congress or 0),
                int(bill.bill_number or 0),
            ),
            reverse=True,
        )[:limit]

        sponsors_by_bill = _bill_sponsors(db, rows)
        bills = []
        sources = []
        for bill in rows:
            source_url = _bill_source_url(bill)
            sponsors = sponsors_by_bill.get(bill.bill_id, [])
            bills.append({
                "bill_id": bill.bill_id,
                "bill_number": _bill_number_label(bill),
                "title": bill.title,
                "policy_area": bill.policy_area,
                "status": bill.status_bucket,
                "latest_action": bill.latest_action_text,
                "latest_action_date": (
                    bill.latest_action_date.isoformat() if bill.latest_action_date else None
                ),
                "introduced_date": (
                    bill.introduced_date.isoformat() if bill.introduced_date else None
                ),
                "summary": bill.summary_text[:1200] if bill.summary_text else None,
                "subjects": list(bill.subjects_json or [])[:5],
                "sponsor": next(
                    (value for value in sponsors if value.get("role") == "sponsor"),
                    None,
                ),
                "cosponsor_count": sum(
                    1 for value in sponsors if value.get("role") == "cosponsor"
                ),
                "source_url": source_url,
                "detail_path": f"/politics/bill/{bill.bill_id}",
                "contact_path": _bill_contact_path(bill, safe_slug),
            })
            sources.append({
                "label": f"Congress.gov - {bill.bill_id}",
                "url": source_url,
            })

        evidence = []
        for series in (
            db.query(EvidenceSeries)
            .filter(EvidenceSeries.issue_slug == safe_slug)
            .order_by(EvidenceSeries.updated_at.desc())
            .limit(6)
            .all()
        ):
            observations = sorted(
                series.observations or [],
                key=lambda observation: observation.observation_date,
                reverse=True,
            )
            latest = observations[0] if observations else None
            source_url = series.source.url if series.source else None
            evidence.append({
                "key": series.key,
                "title": series.title,
                "unit": series.unit,
                "latest_value": latest.value if latest else None,
                "latest_date": (
                    latest.observation_date.isoformat() if latest else None
                ),
                "source_url": source_url,
            })
            if source_url:
                sources.append({
                    "label": series.source.publisher or series.title,
                    "url": source_url,
                })

        snapshot = db.get(AgendaGuideSnapshot, safe_slug)
        return {
            "issue_slug": issue.slug,
            "issue": {
                "slug": issue.slug,
                "title": issue.title,
                "summary": issue.summary,
            },
            "agenda_path": f"/issues/{issue.slug}",
            "last_scanned_at": (
                snapshot.refreshed_at.isoformat()
                if snapshot and snapshot.refreshed_at
                else None
            ),
            "bills": bills,
            "evidence": evidence,
            "sources": sources[:10],
        }
    finally:
        db.close()


def _clean_zip(value: Any) -> str:
    cleaned = "".join(character for character in str(value or "") if character.isdigit())[:5]
    if len(cleaned) != 5:
        raise ValueError("ZIP code must contain exactly five digits")
    return cleaned


def find_representatives(zip_code: str) -> dict[str, Any]:
    """Resolve a ZIP through the production representative lookup."""
    from routers.lookup import zip_lookup

    cleaned = _clean_zip(zip_code)
    db = SessionLocal()
    try:
        result = zip_lookup(cleaned, db)
    except HTTPException as exc:
        return {"error": str(exc.detail), "zip_code": cleaned}
    finally:
        db.close()

    representatives = []
    source_map: dict[str, str] = {}
    for representative in (result.get("representatives") or [])[:6]:
        votes = []
        for vote in (representative.get("votes") or [])[:5]:
            source_url = vote.get("source_url")
            if source_url:
                source_map[source_url] = vote.get("source_name") or "Official roll-call vote"
            votes.append({
                "date": vote.get("vote_date"),
                "position": vote.get("position"),
                "question": vote.get("question"),
                "result": vote.get("result"),
                "bill": vote.get("related_bill"),
                "bill_title": vote.get("bill_title"),
                "source_url": source_url,
            })

        member_sources = []
        for source in (representative.get("sources") or [])[:4]:
            url = source.get("url")
            if not url:
                continue
            label = source.get("name") or "Official source"
            source_map[url] = label
            member_sources.append({"label": label, "url": url})

        representatives.append({
            "person_id": representative.get("person_id"),
            "name": representative.get("name"),
            "party": representative.get("party"),
            "chamber": representative.get("chamber"),
            "state": representative.get("state"),
            "district": representative.get("district"),
            "bioguide_id": representative.get("bioguide_id"),
            "profile_path": (
                f"/politics/people/{representative.get('person_id')}"
                if representative.get("person_id") and representative.get("profile_available", True)
                else None
            ),
            "latest_votes": votes,
            "sources": member_sources,
        })

    return {
        "zip_code": result.get("zip_code") or cleaned,
        "state": result.get("state"),
        "districts": result.get("districts") or [],
        "district_ambiguous": bool(result.get("district_ambiguous")),
        "district_resolution_required": bool(result.get("district_resolution_required")),
        "representatives": representatives,
        "sources": [
            {"label": label, "url": url}
            for url, label in list(source_map.items())[:12]
        ],
        "generated_at": result.get("generated_at") or datetime.now(timezone.utc).isoformat(),
    }


def search_people(query: str, limit: int = 6) -> dict[str, Any]:
    """Find active federal officials by name, ID, state, or Bioguide ID."""
    term = str(query or "").strip()[:100]
    if not term:
        return {"error": "Provide a name, state, or member identifier."}
    limit = max(1, min(int(limit or 6), 8))
    needle = f"%{term.lower()}%"

    db = SessionLocal()
    try:
        rows = (
            db.query(TrackedMember)
            .filter(
                TrackedMember.is_active == 1,
                or_(
                    func.lower(TrackedMember.display_name).like(needle),
                    func.lower(TrackedMember.person_id).like(needle),
                    func.lower(TrackedMember.bioguide_id).like(needle),
                    func.lower(TrackedMember.state).like(needle),
                ),
            )
            .order_by(TrackedMember.display_name.asc())
            .limit(limit)
            .all()
        )
        people = [{
            "person_id": row.person_id,
            "name": row.display_name,
            "party": row.party,
            "chamber": row.chamber,
            "state": row.state,
            "bioguide_id": row.bioguide_id,
            "profile_path": f"/politics/people/{row.person_id}",
            "source_url": f"https://www.congress.gov/member/{row.bioguide_id}",
        } for row in rows]
        return {
            "query": term,
            "people": people,
            "sources": [
                {
                    "label": f"Congress.gov — {person['name']}",
                    "url": person["source_url"],
                }
                for person in people
            ],
        }
    finally:
        db.close()


def get_member_voting_record(person_id: str, limit: int = 8) -> dict[str, Any]:
    """Return recent official roll-call positions for one tracked member."""
    identifier = str(person_id or "").strip()[:100]
    limit = max(1, min(int(limit or 8), 12))
    db = SessionLocal()
    try:
        member = (
            db.query(TrackedMember)
            .filter(
                TrackedMember.is_active == 1,
                or_(
                    func.lower(TrackedMember.person_id) == identifier.lower(),
                    func.lower(TrackedMember.bioguide_id) == identifier.lower(),
                    func.lower(TrackedMember.display_name) == identifier.lower(),
                ),
            )
            .first()
        )
        if not member:
            return {
                "error": "No active tracked member matched that identifier.",
                "identifier": identifier,
            }

        rows = (
            db.query(MemberVote, Vote, Bill)
            .join(Vote, Vote.id == MemberVote.vote_id)
            .outerjoin(
                Bill,
                and_(
                    Bill.congress == Vote.related_bill_congress,
                    func.lower(Bill.bill_type) == func.lower(Vote.related_bill_type),
                    Bill.bill_number == Vote.related_bill_number,
                ),
            )
            .filter(MemberVote.bioguide_id == member.bioguide_id)
            .order_by(desc(Vote.vote_date), desc(Vote.id))
            .limit(limit)
            .all()
        )

        votes = []
        sources = []
        for member_vote, vote, bill in rows:
            source_url = vote.source_url
            if source_url:
                sources.append({
                    "label": (
                        f"Official {vote.chamber.title()} roll call "
                        f"{vote.roll_number}"
                    ),
                    "url": source_url,
                })
            votes.append({
                "date": vote.vote_date.isoformat() if vote.vote_date else None,
                "position": member_vote.position,
                "question": vote.question,
                "result": vote.result,
                "chamber": vote.chamber,
                "roll_number": vote.roll_number,
                "bill_id": bill.bill_id if bill else None,
                "bill_title": bill.title if bill else None,
                "bill_summary": (bill.summary_text[:700] if bill and bill.summary_text else None),
                "source_url": source_url,
            })

        return {
            "person_id": member.person_id,
            "name": member.display_name,
            "party": member.party,
            "chamber": member.chamber,
            "state": member.state,
            "profile_path": f"/politics/people/{member.person_id}",
            "votes": votes,
            "sources": sources,
        }
    finally:
        db.close()


def search_legislation(query: str, limit: int = 6) -> dict[str, Any]:
    """Search enriched congressional legislation by title, ID, or policy area."""
    term = str(query or "").strip()[:160]
    limit = max(1, min(int(limit or 6), 8))
    db = SessionLocal()
    try:
        q = db.query(Bill).filter(Bill.title.isnot(None))
        asks_about_drug_prices = False
        exact_bill_id = _exact_bill_id_from_query(term)
        if exact_bill_id:
            q = q.filter(func.lower(Bill.bill_id) == exact_bill_id)
        elif term:
            normalized = re.sub(r"[^a-z0-9]+", " ", term.casefold()).strip()
            searchable_fields = (
                Bill.title,
                Bill.summary_text,
                Bill.policy_area,
                Bill.latest_action_text,
            )

            def contains_any(terms: tuple[str, ...]):
                return or_(*[
                    func.lower(field).like(f"%{search_term}%")
                    for field in searchable_fields
                    for search_term in terms
                ])

            drug_terms = (
                "prescription drug",
                "drug",
                "medication",
                "pharmaceutical",
                "pharmacy",
            )
            affordability_terms = (
                "price",
                "cost",
                "afford",
                "lower",
                "reduce",
                "cap",
                "negotia",
                "out-of-pocket",
                "rebate",
                "discount",
                "spending",
                "expense",
            )
            asks_about_drug_prices = (
                any(word in normalized for word in drug_terms)
                and any(word in normalized for word in affordability_terms)
            )

            if asks_about_drug_prices:
                # Natural-language questions rarely match a bill title verbatim.
                # Require both a medicine concept and an affordability concept
                # across title, summary, policy area, or latest action.
                q = q.filter(
                    and_(
                        func.lower(Bill.bill_type).in_(("hr", "s")),
                        contains_any(drug_terms),
                        contains_any(affordability_terms),
                    )
                )
            else:
                stop_words = {
                    "about", "address", "bill", "bills", "current", "federal",
                    "find", "latest", "law", "laws", "legislation", "most",
                    "newest", "recent", "show", "that", "the", "what", "which",
                    "with",
                }
                tokens = tuple(
                    token
                    for token in normalized.split()
                    if len(token) >= 3 and token not in stop_words
                )[:8]
                search_terms = tokens or ((normalized,) if normalized else ())
                if search_terms:
                    q = q.filter(
                        or_(
                            func.lower(Bill.bill_id).like(f"%{normalized}%"),
                            contains_any(search_terms),
                        )
                    )
        query_limit = max(80, limit * 12) if asks_about_drug_prices else limit
        rows = (
            q.order_by(desc(Bill.latest_action_date), desc(Bill.congress), desc(Bill.bill_number))
            .limit(query_limit)
            .all()
        )

        if asks_about_drug_prices:
            core_drug_terms = (
                "prescription drug",
                "drug",
                "medication",
                "pharmaceutical",
                "pharmacy",
            )
            cost_terms = (
                "price",
                "cost",
                "afford",
                "lower",
                "reduce",
                "cap",
                "negotia",
                "out-of-pocket",
                "rebate",
                "discount",
            )

            def relevance(bill: Bill):
                title = str(bill.title or "").casefold()
                summary = str(bill.summary_text or "").casefold()
                title_has_drug = any(term in title for term in core_drug_terms)
                title_has_cost = any(term in title for term in cost_terms)
                summary_has_drug = any(term in summary for term in core_drug_terms)
                summary_has_cost = any(term in summary for term in cost_terms)

                score = 0
                if title_has_drug and title_has_cost:
                    score += 50
                elif title_has_drug:
                    score += 22
                elif title_has_cost:
                    score += 12
                if "prescription drug" in title:
                    score += 20
                if summary_has_drug and summary_has_cost:
                    score += 18
                elif summary_has_drug:
                    score += 6
                if "prescription drug" in summary:
                    score += 8

                date_key = (
                    bill.latest_action_date.isoformat()
                    if bill.latest_action_date
                    else ""
                )
                return (
                    score,
                    date_key,
                    int(bill.congress or 0),
                    int(bill.bill_number or 0),
                )

            rows = sorted(rows, key=relevance, reverse=True)[:limit]
        sponsors_by_bill = _bill_sponsors(db, rows)
        issue_slug = _legislation_issue_slug(term, db=db)
        bills = []
        sources = []
        for bill in rows:
            source_url = _bill_source_url(bill)
            sponsors = sponsors_by_bill.get(bill.bill_id, [])
            primary_sponsor = next(
                (sponsor for sponsor in sponsors if sponsor.get("role") == "sponsor"),
                None,
            )
            cosponsor_count = sum(
                1 for sponsor in sponsors if sponsor.get("role") == "cosponsor"
            )
            sources.append({"label": f"Congress.gov — {bill.bill_id}", "url": source_url})
            bills.append({
                "bill_id": bill.bill_id,
                "bill_number": _bill_number_label(bill),
                "title": bill.title,
                "policy_area": bill.policy_area,
                "status": bill.status_bucket,
                "latest_action": bill.latest_action_text,
                "latest_action_date": (
                    bill.latest_action_date.isoformat() if bill.latest_action_date else None
                ),
                "introduced_date": (
                    bill.introduced_date.isoformat() if bill.introduced_date else None
                ),
                "summary": bill.summary_text[:1200] if bill.summary_text else None,
                "subjects": list(bill.subjects_json or [])[:5],
                "sponsor": primary_sponsor,
                "cosponsor_count": cosponsor_count,
                "source_url": source_url,
                "detail_path": f"/politics/bill/{bill.bill_id}",
                "contact_path": _bill_contact_path(bill, issue_slug),
            })
        return {
            "query": term,
            "issue_slug": issue_slug,
            "bills": bills,
            "legislation_path": "/politics/legislation",
            "sources": sources,
        }
    finally:
        db.close()



_JOB_TOPIC_ALIASES = {
    "agriculture": "agriculture",
    "climate": "climate-environment",
    "defense": "defense",
    "economy": "economy",
    "education": "education-student-debt",
    "energy": "energy",
    "environment": "climate-environment",
    "finance": "finance",
    "health": "health-care-reform",
    "healthcare": "health-care-reform",
    "housing": "housing-rent",
    "immigration": "immigration",
    "jobs": "jobs-unemployment",
    "technology": "technology",
    "transportation": "transportation",
}


def _job_topic_slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")
    return _JOB_TOPIC_ALIASES.get(normalized, normalized)


def _job_text(job: dict[str, Any]) -> str:
    fields = (
        "position_title", "organization_name", "department_name", "location",
        "job_summary", "major_duties", "qualifications", "education",
    )
    return " ".join(str(job.get(field) or "") for field in fields).casefold()


def search_federal_jobs(
    query: str,
    topic: str,
    location: str,
    sort: str,
    limit: int,
) -> dict[str, Any]:
    """Search the same current public USAJOBS listings used by the Jobs page."""
    from connectors.usajobs import search_jobs

    query = str(query or "").strip()[:100]
    topic = str(topic or "").strip()[:80]
    location = str(location or "").strip()[:80]
    sort = str(sort or "newest").strip().casefold()
    if sort not in {"newest", "closing"}:
        raise ValueError("sort must be newest or closing")
    limit = max(1, min(int(limit), 8))

    topic_slug = _job_topic_slug(topic)
    if not topic_slug and query:
        issue_slug = "guide-job-search"
        issue_title = query
    else:
        issue_slug = topic_slug or "jobs-unemployment"
        issue_title = topic.replace("-", " ").strip().title() or "Jobs & unemployment"

    def located_search(**kwargs):
        if location:
            kwargs["location"] = location
        return search_jobs(**kwargs)

    candidate_limit = min(60, max(18, limit * 6))
    result = search_issue_jobs(
        issue_slug,
        issue_title,
        limit=candidate_limit,
        searcher=located_search,
    )
    if result.get("error"):
        return {
            "error": result["error"],
            "query": query,
            "topic": topic_slug,
            "location": location,
            "jobs": [],
            "jobs_path": "/jobs",
            "sources": [{"label": "USAJOBS", "url": "https://www.usajobs.gov/"}],
        }

    jobs = [dict(job) for job in result.get("jobs", ()) if isinstance(job, dict)]
    if query and topic_slug:
        tokens = {
            token for token in re.findall(r"[a-z0-9]+", query.casefold())
            if len(token) > 2 and token not in {"jobs", "job", "federal", "current", "show", "find"}
        }
        if tokens:
            jobs = [job for job in jobs if any(token in _job_text(job) for token in tokens)]

    def date_key(job: dict[str, Any], field: str, missing: str) -> str:
        return str(job.get(field) or missing)

    if sort == "closing":
        jobs.sort(key=lambda job: date_key(job, "end_date", "9999-12-31"))
    else:
        jobs.sort(
            key=lambda job: date_key(job, "start_date", "0000-00-00"),
            reverse=True,
        )
    jobs = jobs[:limit]

    projected = []
    sources = []
    for job in jobs:
        source_url = str(job.get("url") or job.get("apply_url") or "").strip()
        projected.append({
            key: job.get(key)
            for key in (
                "control_number", "announcement_number", "position_title",
                "organization_name", "department_name", "location", "locations",
                "salary_min", "salary_max", "salary_frequency", "start_date",
                "end_date", "job_summary", "major_duties", "qualifications",
                "education", "who_may_apply", "url", "apply_url",
            )
        })
        projected[-1]["source_url"] = source_url
        projected[-1]["source_name"] = (
            f"USAJOBS — {job.get('position_title') or 'Federal job'}"
        )
        if source_url:
            sources.append({
                "label": projected[-1]["source_name"][:100],
                "url": source_url,
            })

    params = {}
    if topic_slug and topic_slug != "jobs-unemployment":
        params["topic"] = topic_slug
    jobs_path = "/jobs"
    if params:
        jobs_path += "?" + urlencode(params)

    return {
        "query": query,
        "topic": topic_slug,
        "location": location,
        "sort": sort,
        "total": result.get("total", len(projected)),
        "jobs": projected,
        "jobs_path": jobs_path,
        "selection": result.get("selection"),
        "sources": sources[:8] or [{
            "label": "USAJOBS",
            "url": "https://www.usajobs.gov/",
        }],
    }


def search_promises(
    candidate_name: str = "",
    person_id: str = "",
    status: str = "",
    promise_id: int | None = None,
    limit: int = 6,
) -> dict[str, Any]:
    """Read the same candidate records and approved evidence as the public tracker."""
    from routers.civic import get_candidate_promises, list_promise_candidates

    if not isinstance(limit, int) or not 1 <= limit <= 8:
        raise ValueError("Promise limit must be between 1 and 8.")
    if status not in {"", "pending", "in_progress", "partially_fulfilled", "fulfilled", "broken"}:
        raise ValueError("Unknown promise outcome status.")

    with SessionLocal() as db:
        if not person_id:
            name = candidate_name.strip()
            if not 2 <= len(name) <= 100 or any(char in name for char in "%_"):
                return {"error": "Provide a candidate name or person ID."}
            candidates = list_promise_candidates(
                search=name, state=None, party=None, chamber=None, limit=6, offset=0, db=db,
            )
            exact = [
                row for row in candidates["items"]
                if row["display_name"].casefold() == name.casefold()
            ]
            if len(exact) == 1:
                person_id = exact[0]["person_id"]
            elif candidates["total"] == 1:
                person_id = candidates["items"][0]["person_id"]
            else:
                return {
                    "candidate_matches": [
                        {key: row[key] for key in ("person_id", "display_name", "state", "chamber")}
                        for row in candidates["items"]
                    ],
                    "match_count": candidates["total"],
                }
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", person_id):
            raise ValueError("Invalid candidate person ID.")
        try:
            tracker = get_candidate_promises(person_id, db=db)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return {"error": "Candidate not found in the Promises tracker."}

    candidate = tracker["candidate"]
    path = f"/promises/{person_id}"
    records = [
        row for row in tracker["items"]
        if (row["source_url"] or "").startswith(("https://", "http://"))
    ]
    outcome_counts: dict[str, int] = {}
    for row in records:
        outcome_counts[row["status"]] = outcome_counts.get(row["status"], 0) + 1
    matches = [
        row for row in records
        if (not status or row["status"] == status)
        and (promise_id is None or row["id"] == promise_id)
    ]
    return {
        "promise_candidate": {
            "display_name": candidate["display_name"],
            "person_id": person_id,
            "path": path,
        },
        "sourced_record_count": len(records),
        "outcome_counts": outcome_counts,
        "matching_record_count": len(matches),
        "promises": [
            {
                "title": row["title"][:240],
                "description": (row["description"] or "")[:600],
                "category": row["category"],
                "promise_date": row["promise_date"],
                "recorded_outcome": row["status"],
                "path": f"{path}/{row['id']}",
                "source_url": row["source_url"],
                "source_name": "Original promise source",
                "approved_evidence": [
                    {
                        "bill_id": evidence["bill_id"],
                        "vote_id": evidence["vote_id"],
                        "disposition": evidence["disposition"],
                        "rationale": (evidence["rationale"] or "")[:280],
                    }
                    for evidence in row["evidence_reviews"][:4]
                ],
            }
            for row in matches[:limit]
        ],
    }


GUIDE_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "find_representatives",
            "description": (
                "Find the user's current U.S. House member and senators from a five-digit ZIP. "
                "Also returns each representative's latest recorded roll-call votes."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "zip_code": {
                        "type": "string",
                        "description": "Exactly five U.S. ZIP-code digits.",
                        "pattern": "^[0-9]{5}$",
                    }
                },
                "required": ["zip_code"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_people",
            "description": "Find active federal officials by name, state, person ID, or Bioguide ID.",
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 100},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["query", "limit"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_member_voting_record",
            "description": (
                "Get recent official roll-call positions for a member found by person ID, "
                "Bioguide ID, or exact display name."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "person_id": {"type": "string", "minLength": 1, "maxLength": 100},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 12},
                },
                "required": ["person_id", "limit"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_legislation",
            "description": (
                "Search PoliticsGram's Congress.gov-backed bill data by title, bill ID, "
                "keyword, or policy area."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 160},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["query", "limit"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_federal_jobs",
            "description": (
                "Search current public federal openings from the same USAJOBS data used "
                "by PoliticsGram's Jobs page. Use it for job titles, agencies, locations, "
                "qualifications, posted dates, or closing dates. Use an empty string for "
                "any filter the user did not provide."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 100},
                    "topic": {"type": "string", "maxLength": 80},
                    "location": {"type": "string", "maxLength": 80},
                    "sort": {"type": "string", "enum": ["newest", "closing"]},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["query", "topic", "location", "sort", "limit"],
                "additionalProperties": False,
            },
        },
    },
]


GUIDE_TOOL_SCHEMAS.extend([
    {
        "type": "function",
        "function": {
            "name": "search_agendas",
            "description": (
                "Find current national and community-created PoliticsGram agendas from the "
                "live database. Use this before answering about an agenda, issue, or newly "
                "added community topic."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "maxLength": 160},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["query", "limit"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_agenda_context",
            "description": (
                "Get the latest database-backed evidence and legislation for an agenda "
                "returned by search_agendas. Works automatically for approved community agendas."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "issue_slug": {"type": "string", "minLength": 1, "maxLength": 100},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": ["issue_slug", "limit"],
                "additionalProperties": False,
            },
        },
    },
])


GUIDE_TOOL_SCHEMAS.extend(INFLUENCE_TOOL_SCHEMAS)


GUIDE_TOOL_SCHEMAS.append({
    "type": "function",
    "function": {
        "name": "search_promises",
        "description": (
            "Read public sourced campaign promises or policy commitments, tracker outcome counts, "
            "and approved evidence. Provide person_id from the current promises page or a "
            "candidate_name from the question. Use fulfilled for kept promises."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "candidate_name": {"type": "string"},
                "person_id": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": ["pending", "in_progress", "partially_fulfilled", "fulfilled", "broken"],
                },
                "promise_id": {"type": "integer"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 8},
            },
            "additionalProperties": False,
        },
    },
})


_TOOL_HANDLERS = {
    "search_promises": search_promises,
    "find_representatives": find_representatives,
    "search_people": search_people,
    "get_member_voting_record": get_member_voting_record,
    "search_legislation": search_legislation,
    "search_federal_jobs": search_federal_jobs,
    "search_agendas": search_agendas,
    "get_agenda_context": get_agenda_context,
    "search_sector_entities": search_sector_entities,
    "get_entity_influence": get_entity_influence,
}


def execute_guide_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Execute one allow-listed read-only guide tool."""
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        return {"error": f"Unknown Civic Guide tool: {name}"}
    try:
        return handler(**arguments)
    except (TypeError, ValueError) as exc:
        return {"error": str(exc)}
    except Exception:
        # Keep provider-facing errors generic; operational detail belongs in logs.
        return {"error": "That PoliticsGram data source is temporarily unavailable."}
