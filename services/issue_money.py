"""Issue-specific federal money context for every reviewed Agenda topic.

The series are intentionally labeled as relevant federal outlays, not as the
total cost of an issue.  Treasury assigns each outlay to one budget function;
several Agenda topics therefore share the same closest official function.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock

from cachetools import TTLCache

from connectors.treasury_fiscal import get_outlays_by_function


TREASURY_SOURCE_URL = (
    "https://fiscaldata.treasury.gov/datasets/monthly-treasury-statement/"
    "summary-of-receipts-by-source-and-outlays-by-function-of-the-u-s-government"
)


@dataclass(frozen=True)
class MoneyRule:
    function_name: str
    title: str
    context_note: str


_CONTEXT = (
    "Closest official Treasury budget function. This provides federal-dollar "
    "context; it is not a claim that every dollar was caused by this issue."
)

MONEY_RULES = {
    "economy": MoneyRule("Commerce and Housing Credit", "Commerce and housing credit outlays", _CONTEXT),
    "health-care-reform": MoneyRule("Health", "Federal health outlays", _CONTEXT),
    "cost-of-living": MoneyRule("Income Security", "Federal income-security outlays", _CONTEXT),
    "inflation": MoneyRule("Net Interest", "Federal net-interest outlays", _CONTEXT),
    "housing-rent": MoneyRule("Commerce and Housing Credit", "Commerce and housing credit outlays", _CONTEXT),
    "education-student-debt": MoneyRule("Education, Training, Employment, and Social Services", "Education, training, employment, and social-services outlays", _CONTEXT),
    "jobs-unemployment": MoneyRule("Education, Training, Employment, and Social Services", "Education, training, employment, and social-services outlays", _CONTEXT),
    "poverty-hunger-homelessness": MoneyRule("Income Security", "Federal income-security outlays", _CONTEXT),
    "taxes": MoneyRule("General Government", "General-government outlays", _CONTEXT),
    "climate-environment": MoneyRule("Natural Resources and Environment", "Natural-resources and environment outlays", _CONTEXT),
    "crime-violence": MoneyRule("Administration of Justice", "Administration-of-justice outlays", _CONTEXT),
    "health-care-costs": MoneyRule("Medicare", "Medicare outlays", _CONTEXT),
    "food-costs-security": MoneyRule("Agriculture", "Federal agriculture outlays", _CONTEXT),
    "federal-budget-debt": MoneyRule("Net Interest", "Federal net-interest outlays", _CONTEXT),
    "welfare-entitlements": MoneyRule("Income Security", "Federal income-security outlays", _CONTEXT),
    "wages": MoneyRule("Education, Training, Employment, and Social Services", "Education, training, employment, and social-services outlays", _CONTEXT),
    "government-corruption": MoneyRule("General Government", "General-government outlays", _CONTEXT),
    "social-security": MoneyRule("Social Security", "Social Security outlays", _CONTEXT),
    "trade-tariffs": MoneyRule("Commerce and Housing Credit", "Commerce and trade-related federal outlays", _CONTEXT),
    "hemp-cannabis": MoneyRule("Agriculture", "Federal agriculture outlays", _CONTEXT),
}

# Community-created agendas do not require a code deploy before their federal
# dollar context appears. Match the approved slug to the closest Treasury
# budget function, then fall back to General Government with the same explicit
# context caveat used by the reviewed rules above.
_DYNAMIC_MONEY_RULES: tuple[tuple[tuple[str, ...], MoneyRule], ...] = (
    (("food", "farm", "agriculture", "nutrition"), MoneyRule("Agriculture", "Federal agriculture outlays", _CONTEXT)),
    (("quality-of-life", "wellbeing", "well-being", "poverty", "benefit"), MoneyRule("Income Security", "Federal income-security outlays", _CONTEXT)),
    (("health", "medical", "hospital"), MoneyRule("Health", "Federal health outlays", _CONTEXT)),
    (("education", "student", "school", "training"), MoneyRule("Education, Training, Employment, and Social Services", "Education, training, employment, and social-services outlays", _CONTEXT)),
    (("housing", "rent", "mortgage"), MoneyRule("Commerce and Housing Credit", "Commerce and housing credit outlays", _CONTEXT)),
    (("climate", "environment", "conservation"), MoneyRule("Natural Resources and Environment", "Natural-resources and environment outlays", _CONTEXT)),
    (("crime", "police", "justice", "violence"), MoneyRule("Administration of Justice", "Administration-of-justice outlays", _CONTEXT)),
    (("job", "employment", "wage", "labor"), MoneyRule("Education, Training, Employment, and Social Services", "Education, training, employment, and social-services outlays", _CONTEXT)),
    (("trade", "business", "commerce", "economy"), MoneyRule("Commerce and Housing Credit", "Commerce and trade-related federal outlays", _CONTEXT)),
    (("debt", "interest", "deficit"), MoneyRule("Net Interest", "Federal net-interest outlays", _CONTEXT)),
)


def money_rule_for_slug(slug: str) -> MoneyRule:
    rule = MONEY_RULES.get(slug)
    if rule is not None:
        return rule
    normalized_slug = _normalized(slug)
    for terms, candidate in _DYNAMIC_MONEY_RULES:
        if any(_normalized(term) in normalized_slug for term in terms):
            return candidate
    return MoneyRule("General Government", "General-government outlays", _CONTEXT)

_ROWS_CACHE: TTLCache[int, list[dict]] = TTLCache(maxsize=8, ttl=6 * 60 * 60)
_CACHE_LOCK = Lock()


def _normalized(value: object) -> str:
    return " ".join(str(value or "").replace("&", "and").lower().split())


def _year_rows(year: int) -> list[dict]:
    with _CACHE_LOCK:
        cached = _ROWS_CACHE.get(year)
    if cached is not None:
        return cached
    rows = get_outlays_by_function(year)
    with _CACHE_LOCK:
        _ROWS_CACHE[year] = rows
    return rows


def clear_issue_money_cache() -> None:
    with _CACHE_LOCK:
        _ROWS_CACHE.clear()


def _function_total(rows: list[dict], function_name: str) -> float | None:
    matches = [
        row for row in rows
        if _normalized(row.get("classification_desc") or row.get("function_desc")) == _normalized(function_name)
    ]
    if not matches:
        return None
    total_rows = [
        row for row in matches
        if _normalized(row.get("subfunction_desc")) in {"", "total", _normalized(function_name)}
    ]
    candidates = total_rows or matches
    values = []
    for row in candidates:
        try:
            raw_value = row.get("current_fytd_rcpt_outly_amt")
            if raw_value is None:
                raw_value = row.get("current_fytd_outly_amt", "")
            values.append(float(str(raw_value).replace(",", "")))
        except (TypeError, ValueError):
            continue
    if not values:
        return None
    return values[0] if total_rows else sum(values)


def _immigration_series() -> dict:
    source = {
        "publisher": "U.S. Department of Homeland Security, FY 2021-2025 Future Years Homeland Security Program",
        "url": "https://www.dhs.gov/sites/default/files/publications/ocfo_-_fy_2021-2025_fyhsp_-_executive_summary.pdf",
        "retrieved_at": "2026-12-01T00:00:00Z",
    }
    values = [(2021, 28.63), (2022, 29.64), (2023, 30.44), (2024, 31.29), (2025, 32.11)]
    return {
        "key": "dhs-cbp-ice-budget-authority-2021-2025",
        "title": "CBP + ICE federal funding",
        "unit": "$ billions",
        "geography": {"type": "country", "id": "US"},
        "source": source,
        "context_note": "Combined CBP and ICE federal budget authority reported by DHS.",
        "observations": [
            {
                "date": f"{year}-09-30",
                "value": value,
                "source_record_id": f"DHS-FY{year}",
                "source": source,
            }
            for year, value in values
        ],
    }


def agenda_money_series(slug: str, now: datetime | None = None) -> dict | None:
    if slug == "immigration":
        return _immigration_series()
    rule = money_rule_for_slug(slug)

    clock = now or datetime.now(timezone.utc)
    latest_complete_year = clock.year if clock.month >= 10 else clock.year - 1
    years = range(latest_complete_year - 4, latest_complete_year + 1)
    retrieved_at = clock.astimezone(timezone.utc).isoformat()
    source = {
        "publisher": "U.S. Department of the Treasury, Monthly Treasury Statement",
        "url": TREASURY_SOURCE_URL,
        "retrieved_at": retrieved_at,
    }
    observations = []
    for year in years:
        amount_dollars = _function_total(_year_rows(year), rule.function_name)
        if amount_dollars is None:
            continue
        observations.append({
            "date": f"{year}-09-30",
            "value": round(amount_dollars / 1_000_000_000, 2),
            "source_record_id": f"MTS-{year}-{rule.function_name}",
            "source": source,
        })
    if not observations:
        return None
    return {
        "key": f"treasury-mts-{slug}-outlays",
        "title": rule.title,
        "unit": "$ billions",
        "geography": {"type": "country", "id": "US"},
        "source": source,
        "context_note": rule.context_note,
        "observations": observations,
    }
