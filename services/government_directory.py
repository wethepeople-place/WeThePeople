"""Nationwide address-to-government orchestration with cost guardrails."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from connectors.cicero import (
    CiceroNotConfiguredError,
    CiceroUnavailableError,
    cicero_configured,
    cicero_enabled,
    lookup_officials,
)
from connectors.google_civic import get_all_districts
from models.government_directory import CivicAddressLookupCache, CivicProviderLookupAudit
from utils.secrets import get_secret


PROVIDER = "cicero"
SCHEMA_VERSION = 4
_paid_lookup_lock = threading.Lock()


class CivicLookupBudgetExceeded(RuntimeError):
    pass


def _cache_days() -> int:
    return max(1, min(90, int(os.getenv("WTP_CIVIC_ADDRESS_CACHE_DAYS", "30"))))


def _daily_limit() -> int:
    return max(0, int(os.getenv("WTP_CICERO_DAILY_CREDIT_LIMIT", "25")))


def _address_secret() -> str:
    return get_secret("WTP_CIVIC_ADDRESS_CACHE_SECRET") or get_secret("WTP_JWT_SECRET", required=True)


def normalize_address(*, street: str, city: str, state: str, zip_code: str) -> str:
    parts = (street, city, state, zip_code)
    return "|".join(" ".join(str(part).strip().casefold().split()) for part in parts)


def address_digest(*, street: str, city: str, state: str, zip_code: str) -> str:
    normalized = normalize_address(street=street, city=city, state=state, zip_code=zip_code)
    return hmac.new(_address_secret().encode(), normalized.encode(), hashlib.sha256).hexdigest()


def _today_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _as_utc(value: datetime) -> datetime:
    """SQLite returns timezone columns as naive datetimes; PostgreSQL does not."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def provider_status(db: Session) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    start, end = _today_bounds(now)
    used = (
        db.query(CivicProviderLookupAudit)
        .filter(
            CivicProviderLookupAudit.provider == PROVIDER,
            CivicProviderLookupAudit.created_at >= start,
            CivicProviderLookupAudit.created_at < end,
        )
        .count()
    )
    limit = _daily_limit()
    return {
        "provider": PROVIDER,
        "enabled": cicero_enabled(),
        "configured": cicero_configured(),
        "daily_credit_limit": limit,
        "paid_lookups_today": used,
        "remaining_today": max(0, limit - used),
        "cache_days": _cache_days(),
        "privacy": {"raw_address_stored": False, "address_loggable": False},
    }


def _safe_districts(address: str) -> dict[str, Any]:
    try:
        districts = get_all_districts(address)
    except Exception:
        return {}
    if not isinstance(districts, dict) or districts.get("error"):
        return {}
    districts.pop("normalized_address", None)
    return districts


def _group_officials(officials: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups = {"county_city": [], "school": [], "judicial": [], "statewide": [], "state_legislature": [], "other": []}
    for official in officials:
        groups.setdefault(str(official.get("group") or "other"), []).append(official)
    return groups


def _response_payload(*, state: str, zip_code: str, officials: list[dict[str, Any]], districts: dict[str, Any]) -> dict[str, Any]:
    return {
        "jurisdiction": {"state": state.upper(), "zip_code": zip_code},
        "officials": officials,
        "groups": _group_officials(officials),
        "districts": districts,
        "coverage": {
            "status": "available",
            "provider": PROVIDER,
            "notes": [
                "Local-office coverage varies by jurisdiction.",
                "School districts may be returned without an elected school-board official.",
            ],
        },
        "privacy": {
            "raw_address_stored": False,
            "raw_address_logged": False,
            "address_hash_stored": True,
        },
        "source": {"name": "Cicero", "url": "https://www.cicerodata.com/"},
    }


def lookup_government(
    db: Session,
    *,
    street: str,
    city: str,
    state: str,
    zip_code: str,
) -> dict[str, Any]:
    if not cicero_configured():
        raise CiceroNotConfiguredError("Local government lookup is not configured")

    now = datetime.now(timezone.utc)
    digest = address_digest(street=street, city=city, state=state, zip_code=zip_code)
    cached = db.query(CivicAddressLookupCache).filter(CivicAddressLookupCache.address_hash == digest).one_or_none()
    if cached and cached.schema_version == SCHEMA_VERSION and _as_utc(cached.expires_at) > now:
        cached.hit_count = int(cached.hit_count or 0) + 1
        cached.last_accessed_at = now
        db.commit()
        payload = json.loads(cached.payload_json)
        payload["cache"] = {"hit": True, "expires_at": _as_utc(cached.expires_at).isoformat()}
        return payload

    with _paid_lookup_lock:
        # Recheck after acquiring the spend lock so simultaneous requests for
        # one address cannot both consume a credit.
        db.expire_all()
        cached = db.query(CivicAddressLookupCache).filter(CivicAddressLookupCache.address_hash == digest).one_or_none()
        if cached and cached.schema_version == SCHEMA_VERSION and _as_utc(cached.expires_at) > now:
            payload = json.loads(cached.payload_json)
            payload["cache"] = {"hit": True, "expires_at": _as_utc(cached.expires_at).isoformat()}
            return payload

        status = provider_status(db)
        if status["remaining_today"] <= 0:
            raise CivicLookupBudgetExceeded("Daily Cicero credit limit reached")

        audit = CivicProviderLookupAudit(provider=PROVIDER, address_hash=digest, status="attempted")
        db.add(audit)
        db.commit()
        try:
            officials = lookup_officials(street=street, city=city, state=state, zip_code=zip_code)
            one_line_address = f"{street}, {city}, {state} {zip_code}"
            districts = _safe_districts(one_line_address)
            payload = _response_payload(state=state, zip_code=zip_code, officials=officials, districts=districts)
            expires_at = now + timedelta(days=_cache_days())
            if cached is None:
                cached = CivicAddressLookupCache(
                    address_hash=digest,
                    provider=PROVIDER,
                    schema_version=SCHEMA_VERSION,
                    payload_json=json.dumps(payload, separators=(",", ":")),
                    fetched_at=now,
                    expires_at=expires_at,
                    last_accessed_at=now,
                    hit_count=0,
                )
                db.add(cached)
            else:
                cached.provider = PROVIDER
                cached.schema_version = SCHEMA_VERSION
                cached.payload_json = json.dumps(payload, separators=(",", ":"))
                cached.fetched_at = now
                cached.expires_at = expires_at
                cached.last_accessed_at = now
            audit.status = "succeeded"
            audit.result_count = len(officials)
            db.commit()
        except (CiceroNotConfiguredError, CiceroUnavailableError):
            audit.status = "failed"
            db.commit()
            if cached:
                payload = json.loads(cached.payload_json)
                payload["coverage"]["status"] = "stale"
                payload["cache"] = {"hit": True, "stale": True, "expires_at": _as_utc(cached.expires_at).isoformat()}
                return payload
            raise

    payload["cache"] = {"hit": False, "expires_at": expires_at.isoformat()}
    return payload
