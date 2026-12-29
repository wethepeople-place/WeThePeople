"""
Zip Code Lookup - Rich representative profiles by zip code.

GET /lookup/{zip_code}
  Maps zip  district via:
    1. data/zip_district_overrides.json - local override file for ZIPs
       where whoismyrepresentative.com returns stale data (pre-2022
       redistricting, retired reps). Hand-curated; authoritative.
    2. U.S. House and Census Bureau district sources - used for every
       non-overridden ZIP. The legacy whoismyrepresentative.com dataset
       is not trusted to select a House member because it can be stale.
    3. The two active senators - safe fallback when a ZIP crosses House
       districts or the authoritative district sources are unavailable.

  Returns trades, donors, committees, anomalies, and votes for each
  matched member - all in batch queries.
"""

import json
import logging
import os
import re
import threading
import time
import requests
from copy import deepcopy
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple

from cachetools import TTLCache
from utils.congress_term import current_congress

from fastapi import APIRouter, HTTPException, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import func, desc, and_
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from models.database import (
    get_db,
    TrackedMember,
    CongressionalTrade,
    CompanyDonation,
    Vote,
    MemberVote,
    Bill,
    MemberBillGroundTruth,
    Anomaly,
)
from models.committee_models import Committee, CommitteeMembership
from models.forecast_models import ForecastMarket
from connectors.cicero import CiceroNotConfiguredError, CiceroUnavailableError
from services.government_directory import CivicLookupBudgetExceeded, lookup_government, provider_status
from services.rbac import require_role

router = APIRouter(tags=["lookup"])
log = logging.getLogger("lookup")
limiter = Limiter(key_func=get_remote_address)


class GovernmentAddressLookupRequest(BaseModel):
    street: str = Field(min_length=3, max_length=120)
    city: str = Field(min_length=2, max_length=80)
    state: str = Field(pattern=r"^[A-Za-z]{2}$")
    zip_code: str = Field(pattern=r"^\d{5}(?:-?\d{4})?$")

    @field_validator("street", "city", "state", "zip_code", mode="before")
    @classmethod
    def trim_lookup_input(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("state")
    @classmethod
    def normalize_state(cls, value: str) -> str:
        return value.upper()

    @field_validator("zip_code")
    @classmethod
    def normalize_zip(cls, value: str) -> str:
        digits = "".join(character for character in value if character.isdigit())
        return digits if len(digits) == 5 else f"{digits[:5]}-{digits[5:]}"


# �� District lookup cache (zip -> results, TTL 1 hour) ��
_district_cache: TTLCache = TTLCache(maxsize=500, ttl=3600)
_district_lock = threading.Lock()
_official_district_cache: TTLCache = TTLCache(maxsize=500, ttl=3600)
_congress_member_cache: TTLCache = TTLCache(maxsize=100, ttl=3600)
_official_lookup_lock = threading.Lock()

# Complete server-side lookup cache (ZIP -> assembled API payload).
#
# This is intentionally separate from HTTP caching. ZIP lookups keep their
# Cache-Control: no-store response header so browsers and shared proxies do
# not retain a visitor's ZIP. The API process can still safely reuse the public
# representative data for repeat lookups, avoiding upstream requests and the
# database joins that assemble votes, donors, committees, and oversight data.
_lookup_response_cache: TTLCache = TTLCache(maxsize=500, ttl=600)
_lookup_response_lock = threading.Lock()


def _get_cached_lookup_response(zip_code: tuple[int, str]) -> Optional[Dict[str, Any]]:
    with _lookup_response_lock:
        cached = _lookup_response_cache.get(zip_code)
    return deepcopy(cached) if cached is not None else None


def _cache_lookup_response(zip_code: tuple[int, str], payload: Dict[str, Any]) -> Dict[str, Any]:
    with _lookup_response_lock:
        _lookup_response_cache[zip_code] = deepcopy(payload)
    return payload


_HOUSE_ZIP_URL = "https://ziplook.house.gov/htbin/findrep_house"
_HOUSE_CLERK_MEMBERS_URL = "https://clerk.house.gov/xml/lists/MemberData.xml"
_CONGRESS_API_URL = "https://api.congress.gov/v3"
_CENSUS_RELATIONSHIP_BASE = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/cd-sld"

# USPS abbreviations to Census state FIPS codes. The Census relationship files
# are state-scoped, which keeps the fallback response small enough for a live
# request while still preserving ZIPs that cross congressional districts.
_STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06",
    "CO": "08", "CT": "09", "DE": "10", "DC": "11", "FL": "12",
    "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18",
    "IA": "19", "KS": "20", "KY": "21", "LA": "22", "ME": "23",
    "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28",
    "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33",
    "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38",
    "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49",
    "VT": "50", "VA": "51", "WA": "53", "WV": "54", "WI": "55",
    "WY": "56", "AS": "60", "GU": "66", "MP": "69", "PR": "72",
    "VI": "78",
}


# �� ZIP override map ��
# Loaded once at module import. Keys are zero-padded 5-digit ZIPs;
# values are {"state": "MI", "district": "04"}. Used to bypass the
# stale whoismyrepresentative.com lookup for ZIPs we know it gets
# wrong. See data/zip_district_overrides.json.
_OVERRIDE_PATH = Path(__file__).resolve().parent.parent / "data" / "zip_district_overrides.json"
_BUILTIN_ZIP_OVERRIDES: Dict[str, Dict[str, Any]] = {
    # Downtown Miami. Keep this code-level entry because production mounts the
    # data directory as a persistent volume, so a newly deployed JSON file can
    # lag the application image. The lightweight flag avoids the expensive
    # public-record joins on the initial contact-your-representative screen.
    "21136": {
        "state": "MD",
        "district": 2,
        "house_person_id": "johnny_olszewski_jr",
        "lightweight": True,
    },
    "33131": {
        "state": "FL",
        "district": 27,
        "house_person_id": "maria_elvira_salazar",
        "lightweight": True,
    },
}
_zip_overrides: Dict[str, Dict[str, Any]] = {}
_overrides_log = logging.getLogger("lookup.overrides")
try:
    with open(_OVERRIDE_PATH, "r", encoding="utf-8") as _f:
        _zip_overrides = json.load(_f).get("overrides", {}) or {}
    _overrides_log.info(
        "Loaded %d ZIPdistrict overrides from %s",
        len(_zip_overrides), _OVERRIDE_PATH,
    )
except FileNotFoundError:
    _overrides_log.info("No zip_district_overrides.json present; relying on upstream lookup")
except Exception as _e:
    _overrides_log.warning("Failed to load zip_district_overrides.json: %s", _e)

# Code-level verified entries must win over a stale persistent data volume.
_zip_overrides.update(_BUILTIN_ZIP_OVERRIDES)


def _cached_district_lookup(zip_code: str) -> Optional[list]:
    """
    Look up congressional district via whoismyrepresentative.com.
    Returns list of {"name", "party", "state", "district"} or None on failure.
    Caches results for 1 hour.
    """
    key = (_current_congress_number(), zip_code)
    with _district_lock:
        cached = _district_cache.get(key)
    if cached is not None:
        return cached

    try:
        resp = requests.get(
            f"https://whoismyrepresentative.com/getall_mems.php?zip={zip_code}&output=json",
            timeout=5,
        )
        resp.raise_for_status()
        data = resp.json()
        results = data.get("results", [])
        with _district_lock:
            _district_cache[key] = results
        return results
    except Exception as e:
        log.warning("whoismyrepresentative.com lookup failed for %s: %s", zip_code, e)
        return None


def _official_house_districts(zip_code: str) -> list[tuple[str, int]]:
    """Resolve a ZIP through the official House service without guessing."""
    key = (_current_congress_number(), zip_code)
    with _official_lookup_lock:
        cached = _official_district_cache.get(key)
    if cached is not None:
        return cached
    try:
        response = requests.get(_HOUSE_ZIP_URL, params={"ZIP": zip_code}, timeout=8)
        response.raise_for_status()
        match = re.search(r"\bdistricts\s*=\s*\[(.*?)\]", response.text, re.DOTALL)
        if not match:
            return []
        districts = sorted({
            (state, int(district))
            for state, district in re.findall(r'["\']([A-Z]{2})(\d{2})["\']', match.group(1))
        })
        with _official_lookup_lock:
            _official_district_cache[key] = districts
        return districts
    except Exception as exc:
        log.warning("Official House ZIP lookup failed for %s: %s", zip_code, exc)
        return []


_TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb"
_LEGISLATIVE = f"{_TIGER}/Legislative/MapServer"


def _term_districts(zip_code: str, state: str, congress: int):
    """Intersect ZCTA interiors with an explicitly named congressional layer."""
    fips = _STATE_FIPS.get(state.upper())
    if not fips or not re.fullmatch(r"[0-9]{5}", zip_code):
        return []
    key = (congress, state, zip_code)
    with _official_lookup_lock:
        cached = _official_district_cache.get(key)
    if cached is not None:
        return cached
    try:
        def query(method, url, **kwargs):
            response = method(url, timeout=10, **kwargs)
            response.raise_for_status()
            data = response.json()
            if "error" in data or data.get("exceededTransferLimit"):
                raise ValueError("Incomplete Census response")
            return data

        layers = query(requests.get, _LEGISLATIVE, params={"f": "json"})["layers"]
        layer = next(x["id"] for x in layers if re.fullmatch(
            rf"{congress}(st|nd|rd|th) Congressional Districts", x["name"]))
        zones = query(requests.get, f"{_TIGER}/PUMA_TAD_TAZ_UGA_ZCTA/MapServer/1/query", params={
            "where": f"GEOID='{zip_code}'", "outSR": 4326, "outFields": "GEOID", "f": "json",
        })["features"]
        if len(zones) != 1 or zones[0]["attributes"]["GEOID"] != zip_code:
            return []
        geometry = dict(zones[0]["geometry"], spatialReference={"wkid": 4326})
        # Exclude districts that only touch a ZIP boundary.
        features = query(requests.post, f"{_LEGISLATIVE}/{layer}/query", data={
            "geometry": json.dumps(geometry), "geometryType": "esriGeometryPolygon", "inSR": 4326,
            "spatialRel": "esriSpatialRelRelation", "relationParam": "T********",
            "returnGeometry": "false", "outFields": "GEOID", "f": "json",
        })["features"]
        codes = {x["attributes"]["GEOID"] for x in features}
        if not codes or any(not re.fullmatch(fips + r"[0-9]{2}", code) for code in codes):
            return []
        districts = sorted((state.upper(), int(code[2:])) for code in codes)
        with _official_lookup_lock:
            _official_district_cache[key] = districts
        return districts
    except (requests.RequestException, KeyError, ValueError, TypeError, StopIteration):
        log.warning("Unable to resolve Census geography for Congress %s", congress)
        return []


def _census_house_districts(zip_code: str, state: str) -> list[tuple[str, int]]:
    """Resolve a ZIP/ZCTA with the Census Bureau's 119th-CD relationship file.

    Postal ZIP codes and Census ZCTAs are not identical, so this is a fallback
    after the House's postal lookup. It is still preferable to guessing: when a
    ZCTA crosses districts, every matching district is returned and the API
    marks the result ambiguous.
    """
    fips = _STATE_FIPS.get(state.upper())
    if not fips:
        return []
    url = f"{_CENSUS_RELATIONSHIP_BASE}/tab20_cd11920_zcta520_st{fips}.txt"
    try:
        response = requests.get(url, timeout=8)
        response.raise_for_status()
        districts = set()
        for line in response.text.splitlines()[1:]:
            fields = line.split("|")
            if len(fields) < 9 or fields[8] != zip_code:
                continue
            geoid = fields[1]
            if len(geoid) != 4 or geoid[:2] != fips:
                continue
            districts.add((state.upper(), int(geoid[-2:])))
        return sorted(districts)
    except Exception as exc:
        log.warning("Census ZIP/ZCTA district lookup failed for %s: %s", zip_code, exc)
        return []


def _resolve_house_districts(zip_code: str, state: str) -> tuple[list[tuple[str, int]], dict[str, str]]:
    """Resolve House districts through two authoritative, independent sources."""
    congress = _current_congress_number()
    if congress != 119:
        return _term_districts(zip_code, state, congress), {
            "publisher": f"U.S. Census Bureau (Congress {congress}, ZIP approximation)",
            "url": _LEGISLATIVE,
        }
    # Run both lookups together. Some production networks cannot reach the
    # House ZIP service, and a sequential fallback made users wait through
    # both upstream timeouts before Congress.gov could resolve the member.
    with ThreadPoolExecutor(max_workers=2) as executor:
        house_future = executor.submit(_official_house_districts, zip_code)
        census_future = executor.submit(_census_house_districts, zip_code, state)
        house_districts = house_future.result()
        census_districts = census_future.result()

    if house_districts:
        return house_districts, {
            "publisher": "U.S. House of Representatives",
            "url": _HOUSE_ZIP_URL,
        }

    if census_districts:
        fips = _STATE_FIPS[state.upper()]
        return census_districts, {
            "publisher": "U.S. Census Bureau (119th Congress ZIP/ZCTA relationship)",
            "url": f"{_CENSUS_RELATIONSHIP_BASE}/tab20_cd11920_zcta520_st{fips}.txt",
        }

    return [], {
        "publisher": "U.S. House of Representatives and U.S. Census Bureau",
        "url": _HOUSE_ZIP_URL,
    }


def _current_congress_number(today: date | None = None) -> int:
    return current_congress(today)


def _house_clerk_members(state: str, districts: set[int]) -> list[dict[str, Any]]:
    """Resolve current House identities from the official Clerk roster."""
    if not districts:
        return []
    try:
        response = requests.get(_HOUSE_CLERK_MEMBERS_URL, timeout=10)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except Exception as exc:
        log.warning("House Clerk member roster lookup failed for %s: %s", state, exc)
        return []

    declared = root.findtext("title-info/congress-num")
    if (declared or "").strip() != str(_current_congress_number()):
        return []
    output = []
    targets = {f"{state.upper()}{district:02d}" for district in districts}
    for member in root.findall(".//member"):
        state_district = (member.findtext("statedistrict") or "").strip().upper()
        if state_district not in targets:
            continue
        info = member.find("member-info")
        if info is None:
            continue
        bioguide = (info.findtext("bioguideID") or "").strip()
        if not bioguide:
            continue
        district = int(state_district[-2:])
        display_name = (
            (info.findtext("official-name") or "").strip()
            or (info.findtext("namelist") or "").strip()
        )
        party = (info.findtext("party") or "").strip()
        output.append({
            "person_id": bioguide.lower(),
            "name": display_name,
            "party": party,
            "chamber": "house",
            "state": state.upper(),
            "district": district,
            "photo_url": f"https://bioguide.congress.gov/bioguide/photo/{bioguide[0]}/{bioguide}.jpg",
            "bioguide_id": bioguide,
            "profile_available": False,
            "official_url": f"https://www.congress.gov/member/{bioguide}",
            "source": {"publisher": "Office of the Clerk, U.S. House", "url": _HOUSE_CLERK_MEMBERS_URL},
            "red_flags": {"anomaly_count": 0, "late_disclosures": 0, "committee_stock_overlaps": 0, "top_anomaly": None},
            "trades": [], "donors": [], "committees": [], "anomalies": [], "votes": [],
            "bills": [], "election_forecasts": [],
        })
    return output


def _live_congress_members(state: str, districts: set[int]) -> list[dict[str, Any]]:
    """Fetch current senators and resolved House members from Congress.gov."""
    clerk_house_members = _house_clerk_members(state, districts)
    api_key = os.getenv("API_KEY_CONGRESS") or os.getenv("CONGRESS_API_KEY", "")
    if not api_key:
        log.warning("Congress.gov member enrichment is unavailable: API key is missing")
        return clerk_house_members
    congress = _current_congress_number()
    cache_key = (congress, state, tuple(sorted(districts)))
    with _official_lookup_lock:
        cached = _congress_member_cache.get(cache_key)
    if cached is not None:
        return cached

    def fetch_members(path: str) -> list[dict[str, Any]]:
        response = requests.get(
            f"{_CONGRESS_API_URL}{path}",
            params={
                "api_key": api_key,
                "format": "json",
                "limit": 250,
                "currentMember": "true",
            },
            timeout=10,
        )
        response.raise_for_status()
        return response.json().get("members", [])

    # Congress.gov's list schema does not reliably include House district.
    # Fetch senators through the state list and each House member through the
    # API's district-specific current-member endpoint instead.
    try:
        with ThreadPoolExecutor(max_workers=max(1, len(districts) + 1)) as executor:
            senators_future = executor.submit(fetch_members, f"/member/congress/{congress}/{state}")
            house_futures = {
                district: executor.submit(
                    fetch_members,
                    f"/member/congress/{congress}/{state}/{district}",
                )
                for district in districts
            }
            state_items = senators_future.result()
            house_items = [
                (district, item)
                for district, future in house_futures.items()
                for item in future.result()
            ]
    except Exception as exc:
        log.warning("Congress.gov current-member lookup failed for %s: %s", state, exc)
        return clerk_house_members

    output = list(clerk_house_members)
    seen_bioguides = {member["bioguide_id"] for member in output}

    def append_member(item: dict[str, Any], *, chamber: str, district: int | None) -> None:
        bioguide = str(item.get("bioguideId", ""))
        if not bioguide or bioguide in seen_bioguides:
            return
        seen_bioguides.add(bioguide)
        last, separator, first = str(item.get("name", "")).partition(",")
        display_name = f"{first.strip()} {last.strip()}" if separator else last.strip()
        party_name = str(item.get("partyName", ""))
        output.append({
            "person_id": bioguide.lower(),
            "name": display_name,
            "party": {"Democratic": "D", "Republican": "R", "Independent": "I"}.get(party_name, party_name),
            "chamber": chamber,
            "state": state,
            "district": district,
            "photo_url": item.get("depiction", {}).get("imageUrl"),
            "bioguide_id": bioguide,
            "profile_available": False,
            "official_url": f"https://www.congress.gov/member/{bioguide}",
            "source": {"publisher": "Congress.gov", "url": item.get("url")},
            "red_flags": {"anomaly_count": 0, "late_disclosures": 0, "committee_stock_overlaps": 0, "top_anomaly": None},
            "trades": [], "donors": [], "committees": [], "anomalies": [], "votes": [],
            "bills": [], "election_forecasts": [],
        })

    for item in state_items:
        terms = item.get("terms", {}).get("item", [])
        chamber = terms[-1].get("chamber", "") if terms else ""
        if chamber == "Senate":
            append_member(item, chamber="senate", district=None)

    for district, item in house_items:
        terms = item.get("terms", {}).get("item", [])
        if terms and terms[-1].get("chamber") == "Senate":
            continue
        if any(m["chamber"] == "house" and m["district"] == district for m in output):
            continue
        append_member(item, chamber="house", district=district)

    with _official_lookup_lock:
        _congress_member_cache[cache_key] = output
    return output

def _name_similarity(a: str, b: str) -> float:
    """Case-insensitive similarity ratio between two names."""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _filter_members_by_district(
    all_state_members: list,
    district_results: list,
) -> list:
    """
    Given all active TrackedMembers for a state and whoismyrepresentative results,
    return only the senators + the specific district representative.
    """
    # Extract district number(s) from the API results
    districts = set()
    api_names = []
    for r in district_results:
        dist = str(r.get("district", "")).strip()
        if dist:
            districts.add(dist)
        name = r.get("name", "").strip()
        if name:
            api_names.append(name)

    matched = []
    for m in all_state_members:
        # Always include senators
        if m.chamber and m.chamber.lower() == "senate":
            matched.append(m)
            continue

        # For House members: match by name similarity to API results
        if api_names and m.display_name:
            best = max(_name_similarity(m.display_name, n) for n in api_names)
            if best >= 0.6:
                matched.append(m)

    return matched


def _has_house_member(members: list) -> bool:
    """Return whether a resolved tracked-member list includes a House member."""
    return any(
        getattr(member, "chamber", "")
        and str(member.chamber).lower() == "house"
        for member in members
    )


def _state_senators(members: list) -> list:
    """Return only statewide senators, which are always ZIP-safe results."""
    return [
        member for member in members
        if getattr(member, "chamber", "")
        and str(member.chamber).lower() == "senate"
    ]


def _basic_representative(member: Any, *, district: int | None = None) -> Dict[str, Any]:
    """Serialize the contact essentials without expensive public-record joins."""
    bioguide_id = getattr(member, "bioguide_id", None)
    return {
        "person_id": member.person_id,
        "name": member.display_name,
        "party": member.party,
        "chamber": member.chamber,
        "state": member.state,
        "district": district if str(member.chamber or "").lower() == "house" else None,
        "photo_url": getattr(member, "photo_url", None),
        "bioguide_id": bioguide_id,
        "profile_available": True,
        "official_url": f"https://www.congress.gov/member/{bioguide_id}" if bioguide_id else None,
        "red_flags": {
            "anomaly_count": 0,
            "late_disclosures": 0,
            "committee_stock_overlaps": 0,
            "top_anomaly": None,
        },
        "trades": [],
        "donors": [],
        "committees": [],
        "anomalies": [],
        "votes": [],
        "bills": [],
        "election_forecasts": [],
        "sources": [
            {"name": "Congress.gov", "url": f"https://www.congress.gov/member/{bioguide_id}"}
        ] if bioguide_id else [],
    }


def _merge_official_house_member(
    all_state_members: list,
    members: list,
    live_members: list[dict[str, Any]],
) -> list:
    """Add the official district's tracked House member by Bioguide identity.

    The legacy ZIP provider can return only senators or a retired House member.
    Congress.gov gives us the current House member's canonical Bioguide ID; this
    helper maps that identity back to the locally enriched TrackedMember record.
    """
    live_house_bioguides = {
        str(member.get("bioguide_id") or "").upper()
        for member in live_members
        if str(member.get("chamber") or "").lower() == "house"
        and member.get("bioguide_id")
    }
    if not live_house_bioguides:
        return members

    merged = list(members)
    existing_ids = {getattr(member, "person_id", None) for member in merged}
    for member in all_state_members:
        bioguide_id = str(getattr(member, "bioguide_id", "") or "").upper()
        if bioguide_id not in live_house_bioguides:
            continue
        if getattr(member, "person_id", None) not in existing_ids:
            merged.append(member)
            existing_ids.add(getattr(member, "person_id", None))
    return merged


# �� Zip  State (reuse the digest fallback map) ��

def _zip_to_state(zip_code: str) -> Optional[str]:
    """Resolve 5-digit zip to state code via 3-digit prefix lookup."""
    try:
        from routers.digest import _zip_to_state as digest_zip
        return digest_zip(zip_code)
    except (ImportError, AttributeError):
        pass
    # Inline minimal fallback (should never hit if digest loads)
    return None


# �� Endpoint ��

@router.get("/lookup/address/status")
def government_address_lookup_status(
    _admin=Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Readiness and spend status without exposing credentials."""
    return provider_status(db)


@router.post("/lookup/address")
@limiter.limit("5/minute")
def government_address_lookup(
    body: GovernmentAddressLookupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Resolve state and local officials without retaining the raw address."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return lookup_government(
            db,
            street=body.street,
            city=body.city,
            state=body.state,
            zip_code=body.zip_code,
        )
    except CiceroNotConfiguredError as exc:
        raise HTTPException(
            status_code=503,
            detail="State and local government lookup is not enabled yet.",
        ) from exc
    except CivicLookupBudgetExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail="Today's local-government lookup budget has been reached. Please try again tomorrow.",
            headers={"Retry-After": "86400"},
        ) from exc
    except CiceroUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="The state and local government source is temporarily unavailable.",
        ) from exc


@router.get("/lookup/{zip_code}")
def zip_lookup(zip_code: str, db: Session = Depends(get_db)):
    """
    Full ZIP lookup: resolves a House district through authoritative federal
    sources, then returns that district's House member plus both senators.
    If a single House district cannot be resolved, returns senators only and
    explicitly requires the visitor's street address for the House lookup.
    """
    cleaned = "".join(c for c in zip_code if c.isdigit())[:5]
    if len(cleaned) < 5:
        raise HTTPException(status_code=400, detail="Invalid zip code - must be 5 digits")

    congress = _current_congress_number()
    cache_key = (congress, cleaned)
    cached_response = _get_cached_lookup_response(cache_key)
    if cached_response is not None:
        return cached_response

    # Verified overrides are the fastest path and avoid external lookups. They
    # identify the canonical local House record directly by person_id.
    override = _zip_overrides.get(cleaned) if congress == 119 else None
    state = override.get("state") if override else _zip_to_state(cleaned)
    if not state:
        raise HTTPException(status_code=404, detail=f"No state mapping found for zip code {cleaned}")

    if congress != 119:
        # Never infer a new delegation from the outgoing local active flags.
        pairs, source = _resolve_house_districts(cleaned, state)
        districts = {district for st, district in pairs if st == state}
        unique = len(districts) == 1
        live = _live_congress_members(state, districts if unique else set())
        representatives = [m for m in live if m["chamber"] == "senate" or
                           (unique and m.get("district") in districts)]
        # Attach profiles only to confirmed members, never by name or old district.
        ids = {m["bioguide_id"] for m in representatives if m.get("bioguide_id")}
        if ids:
            profiles = dict(db.query(TrackedMember.bioguide_id, TrackedMember.person_id)
                            .filter(TrackedMember.bioguide_id.in_(ids)).all())
            representatives = [
                dict(m, person_id=profiles[m["bioguide_id"]], profile_available=True)
                if m.get("bioguide_id") in profiles else m for m in representatives
            ]
        if congress != _current_congress_number():
            raise HTTPException(status_code=503, detail="Congress changed during lookup. Retry.")
        payload = {
            "zip_code": cleaned, "state": state, "districts": sorted(districts),
            "district_ambiguous": len(districts) > 1,
            "district_resolution_required": not any(m["chamber"] == "house" for m in representatives),
            "representative_count": len(representatives), "representatives": representatives,
            "source": {"districts": source, "members": {"publisher": "Congress.gov",
                       "url": f"{_CONGRESS_API_URL}/member/congress/{congress}/{state}"}},
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        if len(representatives) >= 2 and districts and not payload["district_resolution_required"]:
            return _cache_lookup_response(cache_key, payload)
        return payload

    # �� 1. Find all active members for this state ��
    all_state_members = (
        db.query(TrackedMember)
        .filter(TrackedMember.state == state, TrackedMember.is_active == 1)
        .order_by(TrackedMember.chamber, TrackedMember.display_name)
        .all()
    )

    # �� 1b. District-specific filtering ��
    resolved_districts: set[int] = set()
    live_members: list[dict[str, Any]] = []
    district_resolution_required = True
    district_source = {
        "publisher": "U.S. House of Representatives",
        "url": _HOUSE_ZIP_URL,
    }
    if override:
        # Override path: senators always; House rep matched by canonical
        # person_id from the override map. This bypasses
        # whoismyrepresentative.com entirely for ZIPs we know it
        # mishandles. TrackedMember has no district column, so we key
        # on person_id directly.
        house_pid = override.get("house_person_id")
        members = []
        for m in all_state_members:
            if m.chamber and m.chamber.lower() == "senate":
                members.append(m)
                continue
            if house_pid and m.person_id == house_pid:
                members.append(m)
        if not any(m.chamber and m.chamber.lower() == "house" for m in members):
            # Override pointed at a person_id that isn't an active
            # TrackedMember - likely a typo in the override file or the
            # rep retired. Fall back so the user still sees senators.
            log.warning(
                "ZIP override %s -> %s/%s but no active House TrackedMember matches; resolving from official sources",
                cleaned, state, house_pid,
            )
            members = _state_senators(all_state_members)
        else:
            district_resolution_required = False
    else:
        # The legacy ZIP provider has repeatedly returned stale districts and
        # must never decide which House member is shown. Start with the two
        # unambiguous senators, then add a House member only after the official
        # House/Census lookup resolves exactly one district.
        members = _state_senators(all_state_members)
        official_districts, district_source = _resolve_house_districts(cleaned, state)
        resolved_districts = {
            district for district_state, district in official_districts
            if district_state == state
        }
        live_members = _live_congress_members(state, resolved_districts)
        if len(resolved_districts) == 1:
            members = _merge_official_house_member(
                all_state_members,
                members,
                live_members,
            )
            district_resolution_required = not _has_house_member(members)

    # A broken or retired override must also fall back to the authoritative
    # path. Unlike the old state-delegation fallback, this can add only the
    # single officially resolved House member.
    if override and not _has_house_member(members):
        official_districts, district_source = _resolve_house_districts(cleaned, state)
        resolved_districts = {
            district for district_state, district in official_districts
            if district_state == state
        }
        live_members = _live_congress_members(state, resolved_districts)
        if len(resolved_districts) == 1:
            members = _merge_official_house_member(
                all_state_members,
                members,
                live_members,
            )
            district_resolution_required = not _has_house_member(members)

    # A verified contact lookup should not wait on trades, donors, committees,
    # votes, bills, and forecast joins. Those records remain available through
    # each person's full profile; this response supplies the correct offices
    # immediately and is cached for subsequent visits.
    if override and override.get("lightweight") and not district_resolution_required:
        district = int(override["district"])
        representatives = [
            _basic_representative(member, district=district)
            for member in members
        ]
        return _cache_lookup_response(cache_key, {
            "zip_code": cleaned,
            "state": state,
            "districts": [district],
            "district_ambiguous": False,
            "district_resolution_required": False,
            "representative_count": len(representatives),
            "representatives": representatives,
            "source": {
                "districts": {
                    "publisher": "U.S. House of Representatives",
                    "url": _HOUSE_ZIP_URL,
                },
                "members": {
                    "publisher": "Congress.gov",
                    "url": f"{_CONGRESS_API_URL}/member/congress/{_current_congress_number()}/{state}",
                },
            },
            "generated_at": datetime.now(timezone.utc).isoformat(),
        })

    if not members:
        if not live_members:
            official_districts, district_source = _resolve_house_districts(cleaned, state)
            resolved_districts = {district for district_state, district in official_districts if district_state == state}
            live_members = _live_congress_members(state, resolved_districts)
        # A five-digit ZIP can span multiple House districts. In that case
        # the official House service requires a street address, but the two
        # statewide senators are still unambiguous and useful.
        safe_live_members = live_members if len(resolved_districts) == 1 else [
            member for member in live_members
            if str(member.get("chamber") or "").lower() == "senate"
        ]
        if safe_live_members:
            return _cache_lookup_response(cache_key, {
                "zip_code": cleaned,
                "state": state,
                "districts": sorted(resolved_districts),
                "district_ambiguous": len(resolved_districts) > 1,
                "district_resolution_required": district_resolution_required,
                "representative_count": len(safe_live_members),
                "representatives": safe_live_members,
                "source": {
                    "districts": district_source,
                    "members": {"publisher": "Congress.gov", "url": f"{_CONGRESS_API_URL}/member/congress/{_current_congress_number()}/{state}"},
                },
                "generated_at": datetime.now(timezone.utc).isoformat(),
            })
        return _cache_lookup_response(cache_key, {
            "zip_code": cleaned,
            "state": state,
            "representatives": [],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        })

    person_ids = [m.person_id for m in members]
    bioguide_ids = [m.bioguide_id for m in members]
    ninety_days_ago = date.today() - timedelta(days=90)

    # �� 2. Batch: recent trades (last 90 days, up to 10 per member) ��
    all_trades = (
        db.query(CongressionalTrade)
        .filter(
            CongressionalTrade.person_id.in_(person_ids),
            CongressionalTrade.transaction_date >= ninety_days_ago,
        )
        .order_by(desc(CongressionalTrade.transaction_date))
        .all()
    )
    trades_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for t in all_trades:
        bucket = trades_by_pid.get(t.person_id)
        if bucket is not None and len(bucket) < 10:
            bucket.append(t)

    # �� 3. Batch: top donors (top 5 by total amount per member) ��
    # Subquery: sum donations grouped by (person_id, entity_id, entity_type)
    donor_rows = []
    try:
        donor_rows = (
            db.query(
                CompanyDonation.person_id,
                CompanyDonation.entity_id,
                CompanyDonation.entity_type,
                CompanyDonation.committee_name,
                func.sum(CompanyDonation.amount).label("total_amount"),
                func.count(CompanyDonation.id).label("donation_count"),
            )
            .filter(CompanyDonation.person_id.in_(person_ids))
            .group_by(
                CompanyDonation.person_id,
                CompanyDonation.entity_id,
                CompanyDonation.entity_type,
                CompanyDonation.committee_name,
            )
            .order_by(desc("total_amount"))
            .all()
        )
    except OperationalError:
        donor_rows = []

    donors_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for row in donor_rows:
        bucket = donors_by_pid.get(row.person_id)
        if bucket is not None and len(bucket) < 5:
            bucket.append({
                "entity_id": row.entity_id,
                "entity_type": row.entity_type,
                "pac_name": row.committee_name,
                "total_amount": round(row.total_amount, 2) if row.total_amount else 0,
                "donation_count": row.donation_count,
            })

    # �� 4. Batch: committee memberships ��
    memberships = []
    try:
        memberships = (
            db.query(CommitteeMembership, Committee.name, Committee.chamber)
            .join(Committee, Committee.thomas_id == CommitteeMembership.committee_thomas_id)
            .filter(CommitteeMembership.person_id.in_(person_ids))
            .all()
        )
    except OperationalError:
        memberships = []

    committees_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for membership, committee_name, committee_chamber in memberships:
        pid = membership.person_id
        if pid in committees_by_pid:
            committees_by_pid[pid].append({
                "committee_name": committee_name,
                "committee_chamber": committee_chamber,
                "role": membership.role,
                "thomas_id": membership.committee_thomas_id,
            })

    # �� 5. Batch: anomalies ��
    anomaly_rows = []
    try:
        anomaly_rows = (
            db.query(Anomaly)
            .filter(
                Anomaly.entity_id.in_(person_ids),
                Anomaly.entity_type == "person",
            )
            .order_by(desc(Anomaly.score))
            .all()
        )
    except OperationalError:
        anomaly_rows = []

    anomalies_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for a in anomaly_rows:
        bucket = anomalies_by_pid.get(a.entity_id)
        if bucket is not None:
            bucket.append(a)

    # �� 6. Batch: latest recorded votes (up to 12 per member) ��
    # Use bioguide_id for filtering - it's the canonical Congress.gov identifier
    # and more reliably populated than person_id on MemberVote rows.
    bioguide_to_pid = {m.bioguide_id: m.person_id for m in members if m.bioguide_id}
    vote_rows = []
    try:
        vote_rows = (
            db.query(Vote, MemberVote.position, MemberVote.bioguide_id, Bill.title.label("bill_title"))
            .join(MemberVote, MemberVote.vote_id == Vote.id)
            .outerjoin(
                Bill,
                and_(
                    Bill.congress == Vote.related_bill_congress,
                    func.lower(Bill.bill_type) == func.lower(Vote.related_bill_type),
                    Bill.bill_number == Vote.related_bill_number,
                ),
            )
            .filter(
                MemberVote.bioguide_id.in_([bid for bid in bioguide_ids if bid]),
            )
            .order_by(desc(Vote.vote_date))
            .all()
        )
    except OperationalError:
        vote_rows = []

    votes_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for vote, position, bid, bill_title in vote_rows:
        pid = bioguide_to_pid.get(bid)
        bucket = votes_by_pid.get(pid) if pid else None
        if bucket is not None and len(bucket) < 12:
            bucket.append({
                "question": vote.question,
                "bill_title": bill_title,
                "vote_date": str(vote.vote_date) if vote.vote_date else None,
                "result": vote.result,
                "position": position,
                "related_bill": (
                    f"{vote.related_bill_type}{vote.related_bill_number}"
                    if vote.related_bill_type and vote.related_bill_number
                    else None
                ),
                "source_url": vote.source_url,
                "source_name": "Congress.gov",
            })

    # �� 7. Batch: latest sponsored/cosponsored bills ��
    bill_rows = []
    try:
        bill_rows = (
            db.query(MemberBillGroundTruth, Bill)
            .join(Bill, Bill.bill_id == MemberBillGroundTruth.bill_id)
            .filter(MemberBillGroundTruth.bioguide_id.in_([bid for bid in bioguide_ids if bid]))
            .order_by(desc(Bill.latest_action_date), desc(MemberBillGroundTruth.id))
            .all()
        )
    except OperationalError:
        bill_rows = []

    bills_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for relationship, bill in bill_rows:
        pid = bioguide_to_pid.get(relationship.bioguide_id)
        bucket = bills_by_pid.get(pid) if pid else None
        if bucket is None or len(bucket) >= 4:
            continue
        type_paths = {
            "hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution",
            "sjres": "senate-joint-resolution", "hconres": "house-concurrent-resolution",
            "sconres": "senate-concurrent-resolution", "hres": "house-resolution", "sres": "senate-resolution",
        }
        bucket.append({
            "bill_id": bill.bill_id,
            "role": relationship.role,
            "title": bill.title or bill.bill_id,
            "policy_area": bill.policy_area,
            "status": bill.status_bucket,
            "latest_action": bill.latest_action_text,
            "latest_action_date": bill.latest_action_date.isoformat() if bill.latest_action_date else None,
            "source_url": f"https://www.congress.gov/bill/{bill.congress}th-congress/{type_paths.get(bill.bill_type, 'house-bill')}/{bill.bill_number}",
            "source_name": "Congress.gov",
        })

    # �� 8. Connect open election forecasts to candidate names ��
    forecast_rows = []
    try:
        forecast_rows = (
            db.query(ForecastMarket)
            .filter(
                ForecastMarket.market_type == "election",
                ForecastMarket.status == "open",
                ForecastMarket.closes_at > datetime.now(timezone.utc),
            )
            .order_by(ForecastMarket.closes_at.asc())
            .all()
        )
    except OperationalError:
        forecast_rows = []

    forecasts_by_pid: Dict[str, List] = {pid: [] for pid in person_ids}
    for market in forecast_rows:
        options = market.options_json or []
        for member in members:
            matching_option = next(
                (
                    option for option in options
                    if _name_similarity(str(option.get("label") or ""), member.display_name) >= 0.88
                ),
                None,
            )
            if matching_option and len(forecasts_by_pid[member.person_id]) < 2:
                forecasts_by_pid[member.person_id].append({
                    "id": market.id,
                    "question": market.question,
                    "candidate_option": matching_option,
                    "closes_at": market.closes_at.isoformat() if market.closes_at else None,
                    "source_url": market.source_url,
                    "source_name": "Official election source",
                    "forecast_url": "/forecasts",
                })

    # �� 9. Assemble response ��
    representatives = []
    for m in members:
        pid = m.person_id
        member_anomalies = anomalies_by_pid.get(pid, [])
        member_trades = trades_by_pid.get(pid, [])

        # Compute red flag counts
        late_disclosures = sum(
            1 for t in member_trades
            if t.reporting_gap and _parse_gap_days(t.reporting_gap) > 45
        )

        # Committee-stock overlap: trades whose ticker appears in a committee name keyword
        committee_names_lower = [
            c["committee_name"].lower() for c in committees_by_pid.get(pid, [])
        ]
        overlap_count = 0
        for t in member_trades:
            if t.asset_name and any(
                kw in (t.asset_name or "").lower()
                for kw in _extract_sector_keywords(committee_names_lower)
            ):
                overlap_count += 1

        rep = {
            "person_id": pid,
            "name": m.display_name,
            "party": m.party,
            "chamber": m.chamber,
            "state": m.state,
            "photo_url": m.photo_url,
            "bioguide_id": m.bioguide_id,
            "red_flags": {
                "anomaly_count": len(member_anomalies),
                "late_disclosures": late_disclosures,
                "committee_stock_overlaps": overlap_count,
                "top_anomaly": (
                    {
                        "title": member_anomalies[0].title,
                        "score": member_anomalies[0].score,
                        "pattern_type": member_anomalies[0].pattern_type,
                    }
                    if member_anomalies
                    else None
                ),
            },
            "trades": [
                {
                    "ticker": t.ticker,
                    "asset_name": t.asset_name,
                    "transaction_type": t.transaction_type,
                    "amount_range": t.amount_range,
                    "transaction_date": str(t.transaction_date) if t.transaction_date else None,
                    "disclosure_date": str(t.disclosure_date) if t.disclosure_date else None,
                    "reporting_gap": t.reporting_gap,
                    "owner": t.owner,
                }
                for t in member_trades[:5]
            ],
            "donors": donors_by_pid.get(pid, []),
            "committees": committees_by_pid.get(pid, []),
            "anomalies": [
                {
                    "pattern_type": a.pattern_type,
                    "title": a.title,
                    "score": a.score,
                    "description": a.description,
                    "detected_at": a.detected_at.isoformat() if a.detected_at else None,
                }
                for a in member_anomalies[:5]
            ],
            "votes": votes_by_pid.get(pid, []),
            "bills": bills_by_pid.get(pid, []),
            "election_forecasts": forecasts_by_pid.get(pid, []),
            "sources": [
                {"name": "Congress.gov", "url": f"https://www.congress.gov/member/{m.bioguide_id}"},
                {"name": "U.S. House ZIP lookup", "url": _HOUSE_ZIP_URL},
            ],
        }
        representatives.append(rep)

    return _cache_lookup_response(cache_key, {
        "zip_code": cleaned,
        "state": state,
        "districts": sorted(resolved_districts),
        "district_ambiguous": len(resolved_districts) > 1,
        "district_resolution_required": district_resolution_required,
        "representative_count": len(representatives),
        "representatives": representatives,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


# �� Helpers ��

def _parse_gap_days(gap_str: str) -> int:
    """Parse '38 Days'  38. Returns 0 on failure."""
    try:
        return int(gap_str.split()[0])
    except (ValueError, IndexError, AttributeError):
        return 0


# Sector keywords extracted from committee names for overlap detection
_SECTOR_KEYWORDS = {
    "agriculture": ["farm", "agri", "food", "crop"],
    "armed services": ["defense", "military", "weapon"],
    "banking": ["bank", "financial", "credit"],
    "commerce": ["tech", "telecom", "commerce"],
    "energy": ["energy", "oil", "gas", "nuclear", "solar", "wind"],
    "health": ["health", "pharma", "drug", "medical", "biotech"],
    "transportation": ["transport", "airline", "rail", "auto"],
    "finance": ["financ", "insur", "invest", "securities"],
}


def _extract_sector_keywords(committee_names: List[str]) -> List[str]:
    """Given lowercased committee names, return trade-relevant keywords."""
    keywords = []
    for cname in committee_names:
        for sector_key, sector_words in _SECTOR_KEYWORDS.items():
            if any(w in cname for w in [sector_key] + sector_words):
                keywords.extend(sector_words)
    return list(set(keywords))
