"""Truthful, deterministic connections from reviewed Agenda topics to canonical data."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import or_
from sqlalchemy.orm import Query, Session

from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH, validate_fixture
from models.database import Bill
from models.issue_models import Issue


@dataclass(frozen=True)
class BillRule:
    policy_areas: tuple[str, ...]
    title_terms: tuple[str, ...] = ()


# Congress.gov assigns one official policy area to each bill. Broad Agenda topics
# may intentionally share an official policy area; title terms narrow only the
# topics whose names are more specific than Congress.gov's taxonomy.
BILL_RULES: dict[str, BillRule] = {
    "climate-environment": BillRule(("Environmental Protection", "Energy", "Public Lands and Natural Resources")),
    "cost-of-living": BillRule(("Economics and Public Finance", "Commerce"), ("cost", "price", "afford", "consumer")),
    "crime-violence": BillRule(("Crime and Law Enforcement",)),
    "economy": BillRule(("Economics and Public Finance", "Commerce", "Finance and Financial Sector")),
    "education-student-debt": BillRule(("Education",)),
    "federal-budget-debt": BillRule(("Economics and Public Finance", "Government Operations and Politics"), ("budget", "debt", "deficit", "appropriat", "spending")),
    "food-costs-security": BillRule(("Agriculture and Food",)),
    "government-corruption": BillRule(("Government Operations and Politics", "Congress"), ("ethic", "fraud", "corrupt", "accountab", "inspect", "transparen")),
    "health-care-costs": BillRule(("Health",), ("cost", "price", "insurance", "medicare", "medicaid", "drug")),
    "health-care-reform": BillRule(("Health",)),
    "hemp-cannabis": BillRule(
        ("Agriculture and Food", "Crime and Law Enforcement", "Health"),
        ("cannabis", "marijuana", "marihuana", "hemp"),
    ),
    "police-conduct": BillRule(
        ("Crime and Law Enforcement", "Civil Rights and Liberties, Minority Issues"),
        ("police", "law enforcement", "use of force", "body camera", "qualified immunity", "misconduct"),
    ),
    "ai-safety": BillRule(
        ("Science, Technology, Communications", "Computers and Information Technology"),
        (
            "artificial intelligence",
            "algorithm",
            "automated system",
            "autonomous",
            "connected vehicle",
            "cybersecurity",
            "cyber security",
            "deepfake",
            "foundation model",
            "machine learning",
        ),
    ),
    "wars": BillRule(
        ("International Affairs", "Armed Forces and National Security"),
        (
            "armed conflict",
            "military assistance",
            "ceasefire",
            "peace agreement",
            "hostilities",
            "war powers",
            "use of military force",
        ),
    ),
    "housing-rent": BillRule(("Housing and Community Development",)),
    "immigration": BillRule(("Immigration",)),
    "inflation": BillRule(("Economics and Public Finance",), ("inflation", "price", "purchasing power")),
    "jobs-unemployment": BillRule(("Labor and Employment",), ("job", "employ", "unemploy", "workforce", "workplace")),
    "poverty-hunger-homelessness": BillRule(("Social Welfare", "Agriculture and Food", "Housing and Community Development"), ("poverty", "hunger", "homeless", "food security", "nutrition assistance")),
    "social-security": BillRule(("Social Welfare",), ("social security", "old-age", "disability insurance", "oasdi")),
    "taxes": BillRule(("Taxation",)),
    "trade-tariffs": BillRule(("Foreign Trade and International Finance",)),
    "wages": BillRule(("Labor and Employment",), ("wage", "pay", "salary", "compensation")),
    "welfare-entitlements": BillRule(("Social Welfare",)),
}


def agenda_payload() -> dict:
    payload = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    validate_fixture(payload)
    return payload


def agenda_priority_series(slug: str) -> dict | None:
    """Expose the reviewed AP-NORC priority observation already backing Agenda."""
    payload = agenda_payload()
    item = next((row for row in payload["items"] if row["slug"] == slug), None)
    if item is None:
        return None
    methodology = payload["methodology"]
    source = {
        "url": methodology["source_url"],
        "publisher": methodology["publisher"],
        "retrieved_at": methodology["retrieved_at"],
    }
    observation = {
        "date": methodology["survey_end"],
        "value": item["priority_share"],
        "source_record_id": f"apnorc-2026-priority-{slug}",
        "source": source,
    }
    return {
        "key": "apnorc-2026-public-priority-share",
        "title": f"Adults naming {item['title']} as a 2026 government priority",
        "unit": "percent of U.S. adults",
        "geography": {"type": "national", "id": "US"},
        "source": source,
        "observations": [observation],
    }


_DYNAMIC_TOPIC_STOP_WORDS = {
    "about", "accountability", "agenda", "community", "federal", "government",
    "issue", "issues", "policy", "public", "reform", "regulation", "rules",
    "safety", "state", "states", "the", "with",
}


def _dynamic_title_terms(issue: Issue) -> tuple[str, ...]:
    """Build conservative bill-search terms for a newly approved agenda."""
    normalized = re.sub(r"[^a-z0-9]+", " ", str(issue.title or "").casefold()).strip()
    words = [
        word
        for word in normalized.split()
        if len(word) >= 4 and word not in _DYNAMIC_TOPIC_STOP_WORDS
    ]
    terms: list[str] = []
    if len(normalized) >= 4:
        terms.append(normalized)
    for word in words:
        if word not in terms:
            terms.append(word)
    return tuple(terms[:6])


def bill_agenda_score(bill: Bill, issue: Issue) -> int:
    """Return a deterministic relevance score for a real Agenda topic.

    A topic-specific text match is strongest. Broad Congress.gov policy-area
    matches are accepted only for Agenda topics that do not need narrowing.
    This intentionally returns zero instead of inventing a generic
    ``Legislation`` topic when the classifier has no relevant answer.
    """
    slug = str(issue.slug or "").strip()
    if not slug or slug in {"legislation", "uncategorized"}:
        return 0

    title = str(bill.title or "").casefold()
    summary = str(bill.summary_text or "").casefold()
    policy_area = str(bill.policy_area or "").strip()
    rule = BILL_RULES.get(slug)
    terms = rule.title_terms if rule is not None else _dynamic_title_terms(issue)
    policy_match = bool(rule and policy_area in rule.policy_areas)
    title_matches = sum(1 for term in terms if term.casefold() in title)
    summary_matches = sum(1 for term in terms if term.casefold() in summary)

    if title_matches or summary_matches:
        return 100 + (40 if policy_match else 0) + title_matches * 12 + summary_matches * 4
    if rule is not None and not rule.title_terms and policy_match:
        return 60
    return 0


def classify_bill_agenda(bill: Bill, issues: Iterable[Issue]) -> Issue | None:
    """Choose the single most relevant approved Agenda topic for a bill."""
    ranked = [
        (bill_agenda_score(bill, issue), str(issue.slug), issue)
        for issue in issues
    ]
    ranked = [candidate for candidate in ranked if candidate[0] > 0]
    if not ranked:
        return None
    return max(ranked, key=lambda candidate: (candidate[0], candidate[1]))[2]


def matched_bills_query(db: Session, slug: str) -> Query:
    rule = BILL_RULES.get(slug)
    if rule is not None:
        query = db.query(Bill).filter(Bill.policy_area.in_(rule.policy_areas))
        if rule.title_terms:
            title_filters = [
                or_(
                    Bill.title.ilike(f"%{term}%"),
                    Bill.summary_text.ilike(f"%{term}%"),
                )
                for term in rule.title_terms
            ]
            query = query.filter(or_(*title_filters))
        return query

    # Community agendas are database-driven. A newly approved agenda therefore
    # gets a conservative live bill connection without waiting for a code deploy.
    issue = db.get(Issue, slug)
    if issue is None or slug == "uncategorized":
        return db.query(Bill).filter(False)
    terms = _dynamic_title_terms(issue)
    if not terms:
        return db.query(Bill).filter(False)
    return db.query(Bill).filter(or_(*[
        or_(
            Bill.title.ilike(f"%{term}%"),
            Bill.summary_text.ilike(f"%{term}%"),
        )
        for term in terms
    ]))


def bill_match_note(slug: str, bill: Bill) -> str:
    rule = BILL_RULES.get(slug)
    if rule is None:
        return (
            "Automatically connected from a conservative title or summary match "
            "to this community agenda; not an editorial endorsement."
        )
    if rule.title_terms:
        return (
            f"Automatically connected from Congress.gov policy area “{bill.policy_area}” "
            "and a topic-specific title or summary match; not an editorial endorsement."
        )
    return (
        f"Automatically connected from the official Congress.gov policy area “{bill.policy_area}”; "
        "not an editorial endorsement."
    )

