"""Source-specific aliases and verified health-sector records.

Public datasets identify the same corporate family under different legal names.
Keeping those names here prevents every ingestion job from inventing its own
fuzzy matching rules (which previously mixed Johnson & Johnson with unrelated
"Johnson" organizations while missing Janssen and Ethicon records).
"""

from __future__ import annotations

import re
from typing import Iterable


HEALTH_SOURCE_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "johnson-johnson": {
        "contracts": (
            "JOHNSON & JOHNSON",
            "JOHNSON & JOHNSON HEALTH CARE SYSTEMS",
            "JANSSEN PRODUCTS",
            "JANSSEN BIOTECH",
            "JANSSEN PHARMACEUTICALS",
            "ETHICON",
            "DEPUY SYNTHES",
            "JOHNSON & JOHNSON SURGICAL VISION",
        ),
        "lobbying": (
            "JOHNSON & JOHNSON",
            "JOHNSON & JOHNSON SERVICES",
            "JANSSEN",
            "ETHICON",
            "DEPUY SYNTHES",
        ),
        "fda": (
            "Johnson & Johnson",
            "Johnson & Johnson Consumer",
            "Johnson & Johnson Surgical Vision",
            "Janssen",
            "Ethicon",
            "DePuy Synthes",
        ),
        "cms": (
            "Johnson & Johnson",
            "Johnson & Johnson Health Care Systems Inc.",
            "Johnson & Johnson Surgical Vision, Inc.",
            "Johnson & Johnson Vision Care, Inc.",
            "Janssen Biotech, Inc.",
            "Janssen Pharmaceuticals, Inc",
            "Janssen Research & Development, LLC",
            "Ethicon US, LLC",
            "DePuy Synthes Sales Inc.",
            "DePuy Synthes Products, Inc.",
            "Medical Device Business Services, Inc.",
        ),
        "enforcement": (
            "Johnson & Johnson",
            "Janssen",
            "Ethicon",
            "DePuy Synthes",
        ),
    },
    "astrazeneca": {
        "contracts": ("ASTRAZENECA PHARMACEUTICALS LP", "ASTRAZENECA LP"),
        "lobbying": ("ASTRAZENECA PHARMACEUTICALS LP",),
    },
    "baxter": {
        "contracts": ("BAXTER HEALTHCARE CORPORATION",),
        "lobbying": ("BAXTER HEALTHCARE CORPORATION",),
    },
    "bayer": {
        "contracts": ("BAYER HEALTHCARE LLC", "BAYER US LLC"),
        "lobbying": ("BAYER HEALTHCARE LLC", "BAYER US LLC"),
    },
    "boehringer-ingelheim": {
        "contracts": ("BOEHRINGER INGELHEIM PHARMACEUTICALS INC",),
        "lobbying": ("BOEHRINGER INGELHEIM PHARMACEUTICALS INC",),
    },
    "gsk": {
        "contracts": ("GLAXOSMITHKLINE LLC", "GLAXOSMITHKLINE"),
        "lobbying": ("GLAXOSMITHKLINE LLC", "GLAXOSMITHKLINE"),
    },
    "medtronic": {
        "contracts": ("MEDTRONIC USA INC", "MEDTRONIC INC"),
        "lobbying": ("MEDTRONIC USA INC", "MEDTRONIC INC"),
    },
    "merck": {
        "contracts": ("MERCK SHARP & DOHME LLC",),
        "lobbying": ("MERCK SHARP & DOHME LLC",),
    },
    "novartis": {
        "contracts": ("NOVARTIS PHARMACEUTICALS CORPORATION",),
        "lobbying": ("NOVARTIS PHARMACEUTICALS CORPORATION",),
    },
    "roche": {
        "contracts": (
            "HOFFMANN-LA ROCHE INC",
            "ROCHE DIAGNOSTICS CORPORATION",
            "GENENTECH INC",
        ),
        "lobbying": ("HOFFMANN-LA ROCHE INC", "GENENTECH INC"),
    },
    "sanofi": {
        "contracts": (
            "SANOFI PASTEUR INC",
            "SANOFI US SERVICES INC",
            "SANOFI-AVENTIS US LLC",
        ),
        "lobbying": ("SANOFI US SERVICES INC", "SANOFI-AVENTIS US LLC"),
    },
    "takeda": {
        "contracts": ("TAKEDA PHARMACEUTICALS USA INC",),
        "lobbying": ("TAKEDA PHARMACEUTICALS USA INC",),
    },
    "teva": {
        "contracts": ("TEVA PHARMACEUTICALS USA INC",),
        "lobbying": ("TEVA PHARMACEUTICALS USA INC",),
    },
    "viatris": {
        "contracts": ("VIATRIS INC", "MYLAN PHARMACEUTICALS INC"),
        "lobbying": ("VIATRIS INC", "MYLAN PHARMACEUTICALS INC"),
    },
    "ge-healthcare": {
        "contracts": (
            "GE HEALTHCARE",
            "GE MEDICAL SYSTEMS INFORMATION TECHNOLOGIES INC",
        ),
        "lobbying": ("GE HEALTHCARE",),
    },
    "philips": {
        "contracts": ("PHILIPS NORTH AMERICA LLC",),
        "lobbying": ("PHILIPS NORTH AMERICA LLC",),
    },
    "siemens-healthineers": {
        "contracts": ("SIEMENS MEDICAL SOLUTIONS USA INC",),
        "lobbying": ("SIEMENS MEDICAL SOLUTIONS USA INC",),
    },
    "thermo-fisher": {
        "contracts": ("FISHER SCIENTIFIC COMPANY LLC",),
        "lobbying": ("FISHER SCIENTIFIC COMPANY LLC",),
    },
    "zimmer-biomet": {
        "contracts": ("ZIMMER INC",),
        "lobbying": ("ZIMMER INC",),
    },
    "aetna": {
        "contracts": ("AETNA INC",),
        "lobbying": ("AETNA INC",),
    },
    "cigna": {
        "contracts": ("CIGNA CORPORATION", "CIGNA HEALTH AND LIFE INSURANCE COMPANY"),
        "lobbying": ("CIGNA CORPORATION",),
    },
    "elevance": {
        "contracts": ("ELEVANCE HEALTH INC", "ANTHEM INC"),
        "lobbying": ("ELEVANCE HEALTH INC", "ANTHEM INC"),
    },
    "unitedhealth": {
        "contracts": ("UNITEDHEALTH GROUP INCORPORATED", "OPTUM SERVICES INC", "OPTUMRX INC"),
        "lobbying": ("UNITEDHEALTH GROUP INCORPORATED", "OPTUM INC"),
    },
    "walgreens": {
        "contracts": ("WALGREEN CO",),
        "lobbying": ("WALGREEN CO",),
    },
    "amerisourcebergen": {
        "contracts": ("CENCORA INC", "AMERISOURCEBERGEN CORPORATION"),
        "lobbying": ("CENCORA INC", "AMERISOURCEBERGEN CORPORATION"),
    },
    "cardinal-health": {
        "contracts": ("CARDINAL HEALTH 200 LLC",),
        "lobbying": ("CARDINAL HEALTH 200 LLC",),
    },
}


# These records are deliberately small and source-backed. They fill critical
# gaps that cannot be found by the Federal Register search used by the regular
# enforcement crawler. New entries must point to an official government URL.
CURATED_HEALTH_ENFORCEMENT: dict[str, tuple[dict[str, object], ...]] = {
    "johnson-johnson": (
        {
            "source_id": "doj-2013-11-04-johnson-johnson-2.2b",
            "case_title": "Johnson & Johnson to Pay More Than $2.2 Billion to Resolve Criminal and Civil Investigations",
            "case_date": "2013-11-04",
            "case_url": "https://www.justice.gov/archives/opa/pr/johnson-johnson-pay-more-22-billion-resolve-criminal-and-civil-investigations",
            "enforcement_type": "Criminal and Civil Settlement",
            "penalty_amount": 2_200_000_000.0,
            "description": (
                "DOJ resolution involving Johnson & Johnson and subsidiaries over the marketing of "
                "Risperdal, Invega, and Natrecor, including criminal fines, forfeiture, and civil settlements."
            ),
            "source": "DOJ",
        },
        {
            "source_id": "fda-713194-2025-07-18",
            "case_title": "Janssen Vaccines Corp., A Johnson & Johnson Company — FDA Warning Letter",
            "case_date": "2025-07-18",
            "case_url": "https://www.fda.gov/inspections-compliance-enforcement-and-criminal-investigations/warning-letters/janssen-vaccines-corp-johnson-johnson-company-713194-07182025",
            "enforcement_type": "Warning Letter",
            "penalty_amount": None,
            "description": (
                "FDA warning letter describing significant current good manufacturing practice violations "
                "at a Janssen Vaccines facility."
            ),
            "source": "FDA",
        },
    ),
}


_NON_ALNUM = re.compile(r"[^A-Z0-9]+")
_CORP_SUFFIXES = {
    "INC",
    "INCORPORATED",
    "CORP",
    "CORPORATION",
    "COMPANY",
    "CO",
    "LLC",
    "LP",
    "LLP",
    "LTD",
    "LIMITED",
    "PLC",
}


def normalize_source_name(value: str | None) -> str:
    """Normalize names for exact/prefix matching without broad substring hits."""
    if not value:
        return ""
    value = value.upper().replace("&", " AND ")
    tokens = [token for token in _NON_ALNUM.sub(" ", value).split() if token]
    while tokens and tokens[-1] in _CORP_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def get_source_aliases(company_id: str, source: str, primary: str | None = None) -> list[str]:
    """Return deduplicated authoritative aliases, with configured aliases first."""
    configured = HEALTH_SOURCE_ALIASES.get(company_id, {}).get(source, ())
    values: Iterable[str | None] = (*configured, primary)
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = normalize_source_name(value)
        if not value or not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(value)
    return result


def client_matches_alias(client_name: str | None, aliases: Iterable[str]) -> bool:
    """Accept a legal alias, its corporate suffixes, or explicit OBO wording.

    This intentionally rejects partial-token matches such as Johnson Matthey,
    Johnson Controls, and Johnson & Wales University.
    """
    candidate = normalize_source_name(client_name)
    if not candidate:
        return False
    for alias in aliases:
        normalized_alias = normalize_source_name(alias)
        if not normalized_alias:
            continue
        if candidate == normalized_alias or candidate.startswith(normalized_alias + " "):
            return True
        if f" OBO {normalized_alias}" in candidate or f" ON BEHALF OF {normalized_alias}" in candidate:
            return True
    return False

