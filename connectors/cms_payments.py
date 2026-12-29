"""
CMS Open Payments Connector

Fetch public payments from pharmaceutical and device companies to covered
healthcare recipients.

CMS publishes one General Payments dataset per program year. This connector
queries the complete 2019-2025 public window using CMS's indexed manufacturer-ID
field. Tracked companies are mapped to stable profile IDs verified against the
official CMS company search, avoiding fuzzy company-name matches at runtime.

API docs: https://openpaymentsdata.cms.gov/about/api
Dataset: https://openpaymentsdata.cms.gov/dataset/fb0b1734-1410-429d-92f6-3f4b35218e5e
Auth: None required (public federal data)
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime
from typing import Any, Dict, Iterable, List

import requests
from utils.logging import get_logger

logger = get_logger(__name__)

CMS_QUERY_BASE = "https://openpaymentsdata.cms.gov/api/1/datastore/query"

# CMS General Payments datasets currently exposed by Dataset Explorer.
GENERAL_PAYMENT_DATASETS: Dict[int, str] = {
    2019: "4e54dd6c-30f8-4f86-86a7-3c109a89528e",
    2020: "a08c4b30-5cf3-4948-ad40-36f404619019",
    2021: "0380bbeb-aea1-58b6-b708-829f92a48202",
    2022: "df01c2f8-dc1f-4e79-96cb-8208beaf143c",
    2023: "fb3a65aa-c901-4a38-a813-b04b00dfa2a9",
    2024: "e6b17c6a-2534-4207-a4a1-6746a14911ff",
    2025: "fb0b1734-1410-429d-92f6-3f4b35218e5e",
}
PROGRAM_YEAR = max(GENERAL_PAYMENT_DATASETS)
DATASET_ID = GENERAL_PAYMENT_DATASETS[PROGRAM_YEAR]
# Kept for compatibility with callers/tests that identify the latest release.
DISTRIBUTION_ID = "a25e7a31-503f-5a02-b0fc-b8c52275d1d8"

POLITE_DELAY = 1.0
PAGE_SIZE = 500
REQUEST_HEADERS = {
    "Accept": "application/json",
    "User-Agent": "WeThePeople/1.0 (public civic data project; wethepeopleforus@gmail.com)",
}

# Stable reporting-entity profile IDs verified against the official CMS search.
# Only unambiguous parent/affiliate matches are included. Companies with no
# verified reporting entity intentionally remain unmapped.
CMS_COMPANY_PROFILE_IDS: Dict[str, tuple[str, ...]] = {
    "pfizer": ("100000000286", "100000000323", "100000000167"),
    "johnson-johnson": ("100000000329", "100000000325", "100000005595", "100000005397", "100000005609", "100000196772"),
    "abbvie": ("100000000204", "100000136439"),
    # Merck & Co. (MRK) reports through Merck Sharp & Dohme. Merck KGaA
    # and its Spanish affiliate Merck S.L.U. belong to a separate group.
    "merck": ("100000000053",),
    "eli-lilly": ("100000000088", "100000000331"),
    "bristol-myers-squibb": ("100000005517",),
    "roche": ("100000000089", "100000000226", "100000005419", "100000136405", "100000005427"),
    "novartis": ("100000486816", "100000000228", "100000000058"),
    "astrazeneca": ("100000000146", "100000000160", "100000010370"),
    "sanofi": ("100000000299", "100000000067", "100000000076"),
    "gsk": ("100000005449",),
    "novo-nordisk": ("100000000144", "100000196804", "100000000163"),
    "amgen": ("100000000203",),
    "gilead": ("100000000108",),
    "regeneron": ("100000000069", "100000136416"),
    "vertex": ("100000000184",),
    "bayer": ("100000005409", "100001236925", "100000005467"),
    "takeda": ("100000000337", "100000000336", "100000010889"),
    "boehringer-ingelheim": ("100000000234",),
    "teva": ("100000000141",),
    "viatris": ("100001448160",),
    "organon": ("100000866821",),
    "jazz-pharma": ("100000005637",),
    "biogen": ("100000000193",),
    "bausch-health": ("100000010935", "100001116887", "100000226816"),
    "catalent": ("100000506824",),
    "endo-pharma": ("100001411985",),
    "horizon-therapeutics": ("100000131389",),
    "ipsen": ("100000005526", "100000000123", "100000010586"),
    "moderna": ("100000961851",),
    "illumina": ("100000061289",),
    "seagen": ("100000000279",),
    "alexion": ("100000005462",),
    "biontech": ("100000971889",),
    "alnylam": ("100000481817",),
    "argenx": ("100001156891",),
    "biomarin": ("100000010405",),
    "incyte": ("100000000263",),
    "neurocrine": ("100000186746",),
    "sarepta": ("100000181760",),
    "exelixis": ("100000010545",),
    "united-therapeutics": ("100000010739",),
    "ionis": ("100001453731",),
    "exact-sciences": ("100001341934",),
    "medtronic": ("100000000106", "100000010383", "100000010391"),
    "abbott": ("100000010680",),
    "thermo-fisher": ("100000010775",),
    "becton-dickinson": ("100000005485",),
    "stryker": ("100000010503",),
    "boston-scientific": ("100000005674",),
    "edwards-lifesciences": ("100000010633",),
    "intuitive-surgical": ("100000005384", "100000010533"),
    "zimmer-biomet": ("100000000103",),
    "hologic": ("100000010400", "100000231817"),
    "resmed": ("100000005736",),
    "baxter": ("100000011010",),
    "agilent": ("100000151579",),
    "teleflex": ("100000066364", "100000346809", "100000011040"),
    "ge-healthcare": ("100000005511",),
    "siemens-healthineers": ("100000010755",),
    "philips": ("100000000198",),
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


def _fetch_profile_payments(
    profile_id: str,
    program_year: int,
    limit: int,
) -> List[Dict[str, Any]]:
    """Fetch payments for one indexed CMS profile and one program year."""
    dataset_id = GENERAL_PAYMENT_DATASETS[program_year]
    url = f"{CMS_QUERY_BASE}/{dataset_id}/0"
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
                "CMS payment fetch failed for profile '%s' (%d): %s",
                profile_id,
                program_year,
                exc,
            )
            raise RuntimeError(
                f"CMS Open Payments request failed for profile '{profile_id}' "
                f"({program_year})"
            ) from exc

        rows = data.get("results", [])
        if not rows:
            break

        results.extend(_parse_payment_record(row) for row in rows)
        offset += len(rows)
        if len(rows) < page_size:
            break

    return results[:limit]


def fetch_payments(
    company_id: str,
    limit_per_year: int = 5000,
    program_years: Iterable[int] | None = None,
) -> List[Dict[str, Any]]:
    """Fetch CMS General Payments across the complete supported year window.

    Verified profile IDs are queried independently for every requested year.
    A source error raises instead of returning a partial result, which makes
    targeted replacement backfills safe.
    """
    if limit_per_year <= 0:
        return []

    years = tuple(program_years) if program_years is not None else tuple(
        sorted(GENERAL_PAYMENT_DATASETS, reverse=True)
    )
    unknown_years = set(years) - set(GENERAL_PAYMENT_DATASETS)
    if unknown_years:
        raise ValueError(
            f"Unsupported CMS Open Payments program years: {sorted(unknown_years)}"
        )

    profile_ids = CMS_COMPANY_PROFILE_IDS.get(company_id, ())
    if not profile_ids:
        logger.info(
            "CMS Open Payments '%s': no verified company profile mapping",
            company_id,
        )
        return []

    per_profile_limit = max(
        1,
        (limit_per_year + len(profile_ids) - 1) // len(profile_ids),
    )
    results: List[Dict[str, Any]] = []
    seen_record_ids: set[str] = set()

    for program_year in years:
        for profile_id in profile_ids:
            for payment in _fetch_profile_payments(
                profile_id,
                program_year,
                per_profile_limit,
            ):
                record_id = payment["record_id"]
                if not record_id or record_id in seen_record_ids:
                    continue
                seen_record_ids.add(record_id)
                results.append(payment)

    results.sort(key=lambda item: item.get("payment_date") or "", reverse=True)
    logger.info(
        "CMS Open Payments '%s' via %d verified profile(s), %d-%d: %d records",
        company_id,
        len(profile_ids),
        min(years) if years else PROGRAM_YEAR,
        max(years) if years else PROGRAM_YEAR,
        len(results),
    )
    return results
