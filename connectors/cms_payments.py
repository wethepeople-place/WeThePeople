"""
CMS Open Payments Connector

Search public payments from pharmaceutical and device companies to covered
healthcare recipients.

The Open Payments site publishes one dataset and datastore distribution per
program year. The current Program Year 2025 General Payments distribution was
published in June 2026. Company searches return stable CMS profile IDs; payment
queries use the indexed manufacturer-ID field instead of scanning 16+ million
rows by company name.

API docs: https://openpaymentsdata.cms.gov/about/api
Dataset: https://openpaymentsdata.cms.gov/dataset/fb0b1734-1410-429d-92f6-3f4b35218e5e
Auth: None required (public federal data)
"""

from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime
from typing import Any, Dict, List

import requests
from bs4 import BeautifulSoup

from utils.logging import get_logger

logger = get_logger(__name__)

CMS_SEARCH_URL = "https://openpaymentsdata.cms.gov/search"
CMS_QUERY_BASE = "https://openpaymentsdata.cms.gov/api/1/datastore/query"

# Program Year 2025 General Payments, published June 2026.
DATASET_ID = "fb0b1734-1410-429d-92f6-3f4b35218e5e"
DISTRIBUTION_ID = "a25e7a31-503f-5a02-b0fc-b8c52275d1d8"
PROGRAM_YEAR = 2025

POLITE_DELAY = 1.0
PAGE_SIZE = 500
MAX_COMPANY_PROFILES = 3
REQUEST_HEADERS = {
    "Accept": "application/json, text/html;q=0.9",
    "User-Agent": "WeThePeople/1.0 (public civic data project; wethepeopleforus@gmail.com)",
}


def _compute_hash(*parts: str) -> str:
    """MD5 hash for deduplication."""
    raw = "|".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()


def _safe_float(val) -> float | None:
    """Safely convert a value to float."""
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _normalise_name(value: str) -> str:
    """Normalise a company name for deterministic candidate ranking."""
    value = re.sub(r"\([^)]*\)", " ", value or "")
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value.lower())
    legal_suffixes = {
        "ag",
        "co",
        "company",
        "corp",
        "corporation",
        "inc",
        "incorporated",
        "limited",
        "llc",
        "lp",
        "ltd",
        "nv",
        "plc",
        "sa",
    }
    tokens = [token for token in value.split() if token not in legal_suffixes]
    return " ".join(tokens)


def _normalise_payment_date(value: Any) -> str | None:
    """Return a CMS date as YYYY-MM-DD for the ingestion job."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(text[:10] if fmt != "%Y%m%d" else text[:8], fmt).date().isoformat()
        except (TypeError, ValueError):
            continue
    return None


def _parse_payment_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Parse a single CMS payment record into our standard format."""
    record_id = str(record.get("record_id") or "").strip()
    amount = _safe_float(record.get("total_amount_of_payment_usdollars"))
    nature = record.get("nature_of_payment_or_transfer_of_value")

    first_name = record.get("covered_recipient_first_name", "")
    last_name = record.get("covered_recipient_last_name", "")
    recipient_name = f"{first_name} {last_name}".strip()
    if not recipient_name:
        recipient_name = (record.get("teaching_hospital_name") or "").strip()

    return {
        "record_id": record_id,
        "payment_date": _normalise_payment_date(record.get("date_of_payment")),
        "amount": amount,
        "payment_nature": nature,
        "physician_name": recipient_name or None,
        "physician_specialty": record.get("covered_recipient_specialty_1"),
        "state": record.get("recipient_state"),
        "dedupe_hash": _compute_hash(record_id),
    }


def discover_company_profiles(
    company_name: str,
    max_profiles: int = MAX_COMPANY_PROFILES,
) -> List[Dict[str, str]]:
    """
    Resolve a tracked company name to stable CMS Open Payments profile IDs.

    CMS company-search results are server-rendered, so this does not depend on
    an undocumented JSON endpoint. Exact/near-exact matches are ranked first,
    followed by US reporting entities and then other affiliates.
    """
    search_name = re.sub(r"\([^)]*\)", " ", company_name or "").strip()
    if not search_name:
        return []

    try:
        time.sleep(POLITE_DELAY)
        response = requests.get(
            CMS_SEARCH_URL,
            params={"searchType": "Company", "Name": search_name},
            headers={**REQUEST_HEADERS, "Accept": "text/html"},
            timeout=30,
        )
        response.raise_for_status()
    except Exception as exc:
        logger.error("CMS company search failed for '%s': %s", company_name, exc)
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    candidates: List[Dict[str, str]] = []
    seen_ids: set[str] = set()

    for link in soup.select('a[href^="/company/"]'):
        match = re.fullmatch(r"/company/(\d+)", link.get("href", ""))
        if not match:
            continue
        profile_id = match.group(1)
        if profile_id in seen_ids:
            continue

        row = link.find_parent("tr")
        cells = row.find_all("td") if row else []
        location = cells[1].get_text(" ", strip=True) if len(cells) > 1 else ""
        candidates.append(
            {
                "profile_id": profile_id,
                "name": link.get_text(" ", strip=True),
                "location": location,
            }
        )
        seen_ids.add(profile_id)

    query_key = _normalise_name(search_name)

    def rank(candidate: Dict[str, str]) -> tuple[int, int, int, str]:
        candidate_key = _normalise_name(candidate["name"])
        if candidate_key == query_key:
            name_rank = 0
        elif query_key and (
            candidate_key.startswith(query_key)
            or query_key.startswith(candidate_key)
        ):
            name_rank = 1
        elif query_key and query_key in candidate_key:
            name_rank = 2
        else:
            name_rank = 3

        country_rank = 0 if "united states" in candidate["location"].lower() else 1
        return (
            name_rank,
            country_rank,
            abs(len(candidate_key) - len(query_key)),
            candidate["name"],
        )

    candidates.sort(key=rank)
    selected = candidates[: max(0, max_profiles)]
    logger.info(
        "CMS company search '%s': %d profile(s), selected %s",
        company_name,
        len(candidates),
        [item["profile_id"] for item in selected],
    )
    return selected


def _fetch_profile_payments(
    profile_id: str,
    limit: int,
) -> List[Dict[str, Any]]:
    """Fetch the newest payments for one indexed CMS company profile ID."""
    url = f"{CMS_QUERY_BASE}/{DISTRIBUTION_ID}"
    results: List[Dict[str, Any]] = []
    offset = 0

    while len(results) < limit:
        page_size = min(PAGE_SIZE, limit - len(results))
        payload = {
            "conditions": [
                {
                    "resource": "t",
                    "property": "applicable_manufacturer_or_applicable_gpo_making_payment_id",
                    "value": profile_id,
                    "operator": "=",
                }
            ],
            "limit": page_size,
            "offset": offset,
            "sorts": [{"property": "date_of_payment", "order": "desc"}],
        }

        try:
            time.sleep(POLITE_DELAY)
            response = requests.post(
                url,
                json=payload,
                headers={**REQUEST_HEADERS, "Content-Type": "application/json"},
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error(
                "CMS payment fetch failed for profile '%s': %s",
                profile_id,
                exc,
            )
            break

        rows = data.get("results", [])
        if not rows:
            break

        results.extend(_parse_payment_record(row) for row in rows)
        offset += len(rows)
        if len(rows) < page_size:
            break

    return results[:limit]


def fetch_payments(
    company_name: str,
    limit: int = 5000,
    max_profiles: int = MAX_COMPANY_PROFILES,
) -> List[Dict[str, Any]]:
    """
    Fetch recent CMS General Payments made by a tracked company.

    Company profile discovery is followed by indexed manufacturer-ID queries.
    Records from related profiles are deduplicated by CMS Record_ID.
    """
    if limit <= 0:
        return []

    profiles = discover_company_profiles(company_name, max_profiles=max_profiles)
    if not profiles:
        logger.info("CMS Open Payments '%s': no matching company profile", company_name)
        return []

    results: List[Dict[str, Any]] = []
    seen_record_ids: set[str] = set()

    for profile in profiles:
        remaining = limit - len(results)
        if remaining <= 0:
            break
        for payment in _fetch_profile_payments(profile["profile_id"], remaining):
            record_id = payment["record_id"]
            if not record_id or record_id in seen_record_ids:
                continue
            seen_record_ids.add(record_id)
            results.append(payment)
            if len(results) >= limit:
                break

    logger.info(
        "CMS Open Payments '%s' (Program Year %d): %d records",
        company_name,
        PROGRAM_YEAR,
        len(results),
    )
    return results
