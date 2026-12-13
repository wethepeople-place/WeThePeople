"""Privacy-safe Cicero elected-official lookup.

The paid ``official`` resource costs one credit per request.  Callers are
responsible for persistent caching and budget enforcement before invoking
``lookup_officials``.  This module never logs an address, API key, upstream
URL, or raw provider error body.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import requests

from utils.secrets import get_secret


logger = logging.getLogger(__name__)
CICERO_API_BASE = "https://app.cicerodata.com/v3.1"
NATIONAL_DISTRICT_TYPES = {
    "NATIONAL_EXEC",
    "NATIONAL_UPPER",
    "NATIONAL_LOWER",
}


class CiceroNotConfiguredError(RuntimeError):
    """The paid provider is intentionally disabled or has no API key."""


class CiceroUnavailableError(RuntimeError):
    """The provider could not complete a lookup."""


def cicero_enabled() -> bool:
    return os.getenv("WTP_CICERO_LOOKUP_ENABLED", "0").strip().lower() in {"1", "true", "yes", "on"}


def cicero_api_key() -> str:
    return get_secret("CICERO_API_KEY")


def cicero_configured() -> bool:
    return cicero_enabled() and bool(cicero_api_key())


def _text(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _first_text(value: Any) -> str | None:
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                candidate = _text(item.get("email") or item.get("address") or item.get("value"))
            else:
                candidate = _text(item)
            if candidate:
                return candidate
        return None
    return _text(value)


def _district_type(district: dict[str, Any]) -> str:
    raw = district.get("district_type__name_short") or district.get("district_type") or district.get("type")
    if isinstance(raw, dict):
        raw = raw.get("name_short") or raw.get("name")
    return str(raw or "").strip().upper()


def _display_name(item: dict[str, Any]) -> str:
    first = _text(item.get("preferred_name")) or _text(item.get("first_name"))
    parts = [first, _text(item.get("middle_initial")), _text(item.get("last_name")), _text(item.get("name_suffix"))]
    name = " ".join(part for part in parts if part)
    return name or _text(item.get("name")) or "Unnamed official"


def _normalize_official(item: dict[str, Any]) -> dict[str, Any] | None:
    office = item.get("office") if isinstance(item.get("office"), dict) else {}
    # Cicero's real official payload keeps the abbreviated district beside
    # the office object. Older fixtures and some expanded responses nest it
    # inside office instead, so support both shapes.
    district = office.get("district")
    if not isinstance(district, dict):
        district = item.get("district")
    district = district if isinstance(district, dict) else {}
    # Cicero can return the district type either in a nested abbreviated
    # district object or as flat fields on the official/office object.
    district_type = _district_type(district) or _district_type(item) or _district_type(office)
    if not district_type or district_type in NATIONAL_DISTRICT_TYPES:
        return None

    chamber = office.get("chamber") if isinstance(office.get("chamber"), dict) else {}
    addresses = item.get("addresses") if isinstance(item.get("addresses"), list) else []
    primary_address = next((address for address in addresses if isinstance(address, dict)), {})
    provider_id = _text(item.get("sk")) or _text(item.get("id"))
    if not provider_id:
        provider_id = "|".join(filter(None, (_display_name(item), _text(office.get("title")), _text(district.get("label")))))

    is_state = district_type.startswith("STATE_")
    is_local = not is_state
    if district_type == "STATE_EXEC":
        group = "statewide"
    elif district_type in {"STATE_UPPER", "STATE_LOWER"}:
        group = "state_legislature"
    elif district_type == "SCHOOL":
        group = "school"
    elif district_type == "JUDICIAL":
        group = "judicial"
    elif district_type in {"LOCAL_EXEC", "LOCAL", "COUNTY"}:
        group = "county_city"
    else:
        # Preserve every additional local or special-district official instead
        # of silently dropping a provider-supported district type.
        group = "other"

    return {
        "id": f"cicero:{provider_id}",
        "display_name": _display_name(item),
        "title": _text(item.get("title")) or _text(office.get("title")) or "Elected official",
        "party": _text(item.get("party")),
        "group": group,
        "government_level": "state" if is_state else "local" if is_local else "other",
        "district": {
            "type": district_type,
            "id": _text(district.get("district_id")) or _text(item.get("district_id")),
            "label": (
                _text(district.get("label"))
                or _text(district.get("name"))
                or _text(item.get("district_label"))
                or _text(item.get("district_name"))
            ),
            "city": _text(district.get("city")) or _text(item.get("city")),
            "state": _text(district.get("state")) or _text(item.get("state")),
        },
        "contacts": {
            "phone": _text(item.get("phone_1")) or _text(primary_address.get("phone_1")),
            "email": _first_text(item.get("email_addresses")),
            "contact_url": _text(item.get("web_form_url")),
            "office_url": _text(chamber.get("url")),
        },
        "photo_url": _text(item.get("photo_origin_url")) or _text(item.get("photo_url")),
        "term": {
            "valid_from": _text(item.get("valid_from")),
            "valid_to": _text(item.get("valid_to")),
        },
        "is_appointed": bool(chamber.get("is_appointed")),
        "source": {
            "name": "Cicero",
            "url": "https://www.cicerodata.com/",
            "last_updated": _text(item.get("last_update_date")) or _text(district.get("last_update_date")),
        },
    }


def normalize_officials(data: dict[str, Any]) -> list[dict[str, Any]]:
    response = data.get("response") if isinstance(data, dict) else {}
    response = response if isinstance(response, dict) else {}
    errors = response.get("errors") or []
    if errors:
        raise CiceroUnavailableError("Cicero rejected the lookup")
    results = response.get("results") if isinstance(response.get("results"), dict) else {}
    items = results.get("officials") if isinstance(results.get("officials"), list) else []
    if not items and isinstance(results.get("candidates"), list):
        items = [
            official
            for candidate in results["candidates"]
            if isinstance(candidate, dict) and isinstance(candidate.get("officials"), list)
            for official in candidate["officials"]
        ]
    output: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        normalized = _normalize_official(item)
        if not normalized or normalized["id"] in seen:
            continue
        seen.add(normalized["id"])
        output.append(normalized)
    if items and not output:
        raise CiceroUnavailableError("Cicero returned no supported state or local officials")
    return output


def lookup_officials(*, street: str, city: str, state: str, zip_code: str) -> list[dict[str, Any]]:
    """Spend one Cicero credit and return normalized state/local officials."""
    key = cicero_api_key()
    if not cicero_enabled() or not key:
        raise CiceroNotConfiguredError("Cicero lookup is not configured")

    params = {
        "search_address": street,
        "search_city": city,
        "search_state": state,
        "search_postal": zip_code,
        "search_country": "US",
        "format": "json",
        "order": "district_type",
        "max": "200",
        "key": key,
    }
    try:
        response = requests.get(f"{CICERO_API_BASE}/official", params=params, timeout=15)
        if response.status_code in {401, 403}:
            raise CiceroNotConfiguredError("Cicero credentials were rejected")
        if response.status_code == 429:
            raise CiceroUnavailableError("Cicero rate limit reached")
        response.raise_for_status()
        data = response.json()
    except CiceroNotConfiguredError:
        raise
    except (requests.RequestException, ValueError) as exc:
        logger.error("Cicero official lookup failed (%s)", type(exc).__name__)
        raise CiceroUnavailableError("Cicero official lookup failed") from exc

    return normalize_officials(data)
