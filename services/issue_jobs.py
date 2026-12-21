"""Deterministic topic-to-USAJOBS matching for issue and feed pages."""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from threading import Lock
from typing import Callable

from cachetools import TTLCache

from connectors.usajobs import search_jobs


@dataclass(frozen=True)
class IssueJobProfile:
    queries: tuple[str, ...]
    related_terms: tuple[str, ...]


# Search terms broaden recall; related terms rank titles and agencies inside the
# current, public-only USAJOBS results. Feed videos and posts already carry one
# canonical issue slug, so job matching never guesses from user-written text.
ISSUE_JOB_PROFILES: dict[str, IssueJobProfile] = {
    "immigration": IssueJobProfile(("immigration", "border patrol"), ("immigration", "border", "asylum", "refugee", "citizenship", "customs", "visa", "ice", "cbp")),
    "economy": IssueJobProfile(("economist", "economic analyst"), ("economist", "economic", "commerce", "finance", "statistics")),
    "health-care-reform": IssueJobProfile(("public health", "healthcare"), ("health", "medical", "nurse", "physician", "hospital", "medicaid", "medicare")),
    "cost-of-living": IssueJobProfile(("economist", "consumer affairs"), ("economic", "consumer", "price", "housing", "wage")),
    "inflation": IssueJobProfile(("economist", "consumer price"), ("economist", "economic", "price", "inflation", "statistics")),
    "housing-rent": IssueJobProfile(("housing", "community development"), ("housing", "mortgage", "community development", "realty", "homeless")),
    "education-student-debt": IssueJobProfile(("education", "student aid"), ("education", "teacher", "school", "student", "training")),
    "poverty-hunger-homelessness": IssueJobProfile(("social services", "homelessness"), ("social", "community", "housing", "homeless", "nutrition", "benefits")),
    "taxes": IssueJobProfile(("tax", "revenue agent"), ("tax", "revenue", "internal revenue", "accounting", "audit")),
    "climate-environment": IssueJobProfile(("environmental protection", "climate"), ("environment", "climate", "ecology", "conservation", "natural resources")),
    "crime-violence": IssueJobProfile(("law enforcement", "criminal investigator"), ("law enforcement", "criminal", "investigator", "police", "public safety")),
    "health-care-costs": IssueJobProfile(("public health", "healthcare"), ("health", "medical", "insurance", "pharmacy", "medicaid", "medicare")),
    "food-costs-security": IssueJobProfile(("food safety", "agriculture"), ("food", "agriculture", "nutrition", "farm", "consumer safety")),
    "federal-budget-debt": IssueJobProfile(("budget analyst", "financial management"), ("budget", "financial", "accounting", "fiscal", "management")),
    "welfare-entitlements": IssueJobProfile(("social services", "benefits"), ("social", "benefits", "eligibility", "program", "claims")),
    "wages": IssueJobProfile(("labor economist", "compensation"), ("labor", "wage", "compensation", "pay", "workforce")),
    "government-corruption": IssueJobProfile(("inspector general", "fraud investigator"), ("inspector", "fraud", "investigator", "audit", "ethics", "compliance")),
    "social-security": IssueJobProfile(("social security", "claims specialist"), ("social security", "claims", "benefits", "disability", "retirement")),
    "trade-tariffs": IssueJobProfile(("international trade", "trade"), ("trade", "international", "customs", "import", "export", "tariff")),
    # Common sector identities can also appear as feed topics outside the
    # twenty-item public-priorities Agenda.
    "hemp-cannabis": IssueJobProfile(
        ("hemp", "cannabis policy"),
        ("hemp", "cannabis", "marijuana", "agriculture", "drug policy", "regulatory"),
    ),
    "health": IssueJobProfile(("public health", "healthcare"), ("health", "medical", "nurse", "physician", "hospital")),
    "defense": IssueJobProfile(("defense", "military"), ("defense", "military", "security", "logistics", "intelligence")),
    "finance": IssueJobProfile(("financial analyst", "bank examiner"), ("financial", "bank", "accounting", "economist", "securities")),
    "technology": IssueJobProfile(("information technology", "cybersecurity"), ("technology", "information", "cyber", "software", "computer")),
    "tech": IssueJobProfile(("information technology", "cybersecurity"), ("technology", "information", "cyber", "software", "computer")),
    "energy": IssueJobProfile(("energy", "nuclear"), ("energy", "nuclear", "electric", "power", "renewable")),
    "transportation": IssueJobProfile(("transportation", "aviation"), ("transportation", "aviation", "highway", "rail", "transit")),
    "agriculture": IssueJobProfile(("agriculture", "food safety"), ("agriculture", "farm", "food", "rural", "animal")),
    "education": IssueJobProfile(("education", "training"), ("education", "teacher", "school", "student", "training")),
    "telecom": IssueJobProfile(("telecommunications", "spectrum"), ("telecommunications", "spectrum", "communications", "network")),
    "chemicals": IssueJobProfile(("chemist", "chemical safety"), ("chemist", "chemical", "laboratory", "toxicology", "safety")),
}

SearchJobs = Callable[..., dict]
_WORD = re.compile(r"[a-z0-9]+")
_STOP_WORDS = {"and", "the", "for", "reform", "costs", "care"}
_RESULT_CACHE: TTLCache[tuple[str, str, int], dict] = TTLCache(maxsize=128, ttl=5 * 60)
_CACHE_LOCK = Lock()


def _normalized(value: object) -> str:
    return " ".join(_WORD.findall(str(value or "").lower()))


def _contains(text: str, term: str) -> bool:
    needle = _normalized(term)
    return bool(needle and f" {needle} " in f" {text} ")


def _fallback_profile(issue_title: str) -> IssueJobProfile:
    terms = tuple(
        word for word in _normalized(issue_title).split()
        if len(word) > 2 and word not in _STOP_WORDS
    )
    query = issue_title.strip() or "federal"
    return IssueJobProfile((query,), terms or (_normalized(query),))


def _score(job: dict, profile: IssueJobProfile, matched_queries: set[str]) -> int:
    title = _normalized(job.get("position_title"))
    organization = _normalized(
        f"{job.get('organization_name', '')} {job.get('department_name', '')}"
    )
    score = len(matched_queries) * 6
    for query in matched_queries:
        if _contains(title, query):
            score += 14
        elif _contains(organization, query):
            score += 7
    for term in profile.related_terms:
        if _contains(title, term):
            score += 9
        elif _contains(organization, term):
            score += 4
    return score


def search_issue_jobs(
    issue_slug: str,
    issue_title: str,
    *,
    limit: int = 12,
    searcher: SearchJobs | None = None,
) -> dict:
    """Return current public jobs ranked against a feed topic's canonical issue."""

    use_cache = searcher is None
    cache_key = (issue_slug, issue_title, limit)
    if use_cache:
        with _CACHE_LOCK:
            cached = _RESULT_CACHE.get(cache_key)
        if cached is not None:
            return deepcopy(cached)

    searcher = searcher or search_jobs
    if issue_slug == "jobs-unemployment":
        result = searcher(limit=limit)
        response = {**result, "selection": "all-current-public"}
        if use_cache and "error" not in response:
            with _CACHE_LOCK:
                _RESULT_CACHE[cache_key] = deepcopy(response)
        return response

    profile = ISSUE_JOB_PROFILES.get(issue_slug) or _fallback_profile(issue_title)
    candidate_limit = min(100, max(24, limit * 2))
    candidates: dict[str, dict] = {}
    failed_queries = 0
    order = 0

    for query in profile.queries[:2]:
        result = searcher(keyword=query, limit=candidate_limit)
        if result.get("error"):
            failed_queries += 1
            continue
        for job in result.get("jobs", ()):
            key = str(job.get("url") or "").strip() or "|".join(
                _normalized(job.get(field))
                for field in ("position_title", "organization_name", "location")
            )
            if not key:
                continue
            if key not in candidates:
                candidates[key] = {
                    "job": dict(job),
                    "queries": set(),
                    "order": order,
                }
                order += 1
            candidates[key]["queries"].add(query)

    if not candidates and failed_queries == len(profile.queries[:2]):
        return {"total": 0, "jobs": [], "error": "USAJOBS topic searches failed"}

    ranked = sorted(
        candidates.values(),
        key=lambda item: (
            -_score(item["job"], profile, item["queries"]),
            item["order"],
            _normalized(item["job"].get("position_title")),
        ),
    )
    jobs = [item["job"] for item in ranked[:limit]]
    response = {
        "total": len(candidates),
        "jobs": jobs,
        "selection": "topic-relevance",
    }
    if use_cache:
        with _CACHE_LOCK:
            _RESULT_CACHE[cache_key] = deepcopy(response)
    return response


