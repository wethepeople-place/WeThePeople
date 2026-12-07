"""Audited external-source identities for companies with multiple legal names.

Display names are not reliable identifiers for government and patent sources.
Keep exceptions here so subsidiary aggregation is explicit, reviewable, and
shared by scheduled syncs and one-time backfills.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class USASpendingIdentity:
    """One explicit USAspending search for a tracked company family."""

    search_text: str
    allowed_recipient_patterns: Tuple[str, ...] = ()
    backfill_start_fiscal_year: Optional[int] = None


TECH_USASPENDING_IDENTITIES = {
    # Defense contractors produce enough awards to hit USAspending's 5,000-row
    # per-query safety cap.  Slice each audited family by fiscal year so a
    # successful run cannot silently publish a truncated lifetime result set.
    "anduril": USASpendingIdentity(
        search_text="ANDURIL INDUSTRIES",
        allowed_recipient_patterns=("ANDURIL INDUSTRIES",),
        backfill_start_fiscal_year=2015,
    ),
    "bae-systems": USASpendingIdentity(
        search_text="BAE SYSTEMS",
        allowed_recipient_patterns=("BAE SYSTEMS",),
        backfill_start_fiscal_year=2015,
    ),
    "booz-allen": USASpendingIdentity(
        search_text="BOOZ ALLEN HAMILTON",
        allowed_recipient_patterns=("BOOZ ALLEN HAMILTON",),
        backfill_start_fiscal_year=2015,
    ),
    "general-dynamics": USASpendingIdentity(
        search_text="GENERAL DYNAMICS",
        allowed_recipient_patterns=("GENERAL DYNAMICS",),
        backfill_start_fiscal_year=2015,
    ),
    "l3harris": USASpendingIdentity(
        search_text="L3HARRIS TECHNOLOGIES",
        allowed_recipient_patterns=("L3HARRIS TECHNOLOGIES",),
        backfill_start_fiscal_year=2015,
    ),
    "leidos": USASpendingIdentity(
        search_text="LEIDOS",
        allowed_recipient_patterns=("LEIDOS",),
        backfill_start_fiscal_year=2015,
    ),
    "lockheed-martin": USASpendingIdentity(
        search_text="LOCKHEED MARTIN",
        allowed_recipient_patterns=("LOCKHEED MARTIN",),
        backfill_start_fiscal_year=2015,
    ),
    # Northrop's current federal awards are commonly recorded under
    # NORTHROP GRUMMAN SYSTEMS CORPORATION, while the public company and our
    # tracked record use NORTHROP GRUMMAN CORPORATION.  The distinctive parent
    # prefix intentionally aggregates both names and named Northrop entities.
    "northrop-grumman": USASpendingIdentity(
        search_text="NORTHROP GRUMMAN",
        allowed_recipient_patterns=("NORTHROP GRUMMAN",),
        backfill_start_fiscal_year=2015,
    ),
    "raytheon": USASpendingIdentity(
        search_text="RAYTHEON",
        allowed_recipient_patterns=("RAYTHEON",),
        backfill_start_fiscal_year=2015,
    ),
    "saic": USASpendingIdentity(
        search_text="SCIENCE APPLICATIONS INTERNATIONAL",
        allowed_recipient_patterns=("SCIENCE APPLICATIONS INTERNATIONAL",),
        backfill_start_fiscal_year=2015,
    ),
}


TECH_USPTO_ASSIGNEE_PATTERNS = {
    # PatentsView/ODP canonical assignee names vary between parent companies,
    # named subsidiaries, and older legal entities.  These distinctive legal
    # prefixes intentionally aggregate each tracked company family.  Matching
    # stays prefix-boundary based in the importer so unrelated names are
    # rejected (for example, "Unrelated Northrop Supply" does not match).
    "anduril": ("ANDURIL INDUSTRIES",),
    "bae-systems": ("BAE SYSTEMS",),
    "booz-allen": ("BOOZ ALLEN HAMILTON",),
    "general-dynamics": ("GENERAL DYNAMICS",),
    "l3harris": ("L3HARRIS TECHNOLOGIES",),
    "leidos": ("LEIDOS",),
    "lockheed-martin": ("LOCKHEED MARTIN",),
    "northrop-grumman": ("NORTHROP GRUMMAN",),
    "raytheon": ("RAYTHEON",),
    "saic": ("SCIENCE APPLICATIONS INTERNATIONAL",),
}


def get_tech_usaspending_identity(
    company_id: str,
    fallback_recipient_name: Optional[str] = None,
) -> Optional[USASpendingIdentity]:
    configured = TECH_USASPENDING_IDENTITIES.get(company_id)
    if configured:
        return configured
    if fallback_recipient_name:
        return USASpendingIdentity(search_text=fallback_recipient_name)
    return None


def get_tech_uspto_assignee_patterns(
    company_id: str,
    fallback_assignee_name: Optional[str] = None,
) -> Tuple[str, ...]:
    configured = TECH_USPTO_ASSIGNEE_PATTERNS.get(company_id)
    if configured:
        return configured
    if fallback_assignee_name:
        return (fallback_assignee_name,)
    return ()

