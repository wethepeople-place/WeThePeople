import json

import pytest
from sqlalchemy import CheckConstraint, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.government_directory import CivicAddressLookupCache, CivicProviderLookupAudit
from services import government_directory


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    CivicAddressLookupCache.__table__.create(engine)
    CivicProviderLookupAudit.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        yield db


def _enable(monkeypatch, *, daily_limit="25"):
    monkeypatch.setenv("WTP_JWT_SECRET", "test-cache-secret")
    monkeypatch.setenv("WTP_CICERO_DAILY_CREDIT_LIMIT", daily_limit)
    monkeypatch.setenv("WTP_CIVIC_ADDRESS_CACHE_DAYS", "30")
    monkeypatch.setattr(government_directory, "cicero_configured", lambda: True)
    monkeypatch.setattr(government_directory, "cicero_enabled", lambda: True)
    monkeypatch.setattr(government_directory, "_safe_districts", lambda _address: {})


def test_lookup_audit_model_preserves_canonical_status_constraint():
    constraints = {
        constraint.name: str(constraint.sqltext)
        for constraint in CivicProviderLookupAudit.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert constraints["ck_civic_provider_lookup_audit_status"] == (
        "status IN ('attempted','succeeded','failed')"
    )


def test_paid_lookup_is_cached_without_raw_address(monkeypatch, session):
    _enable(monkeypatch)
    calls = []

    def lookup(**address):
        calls.append(address)
        return [{"id": "cicero:1", "group": "statewide", "display_name": "Test Governor"}]

    monkeypatch.setattr(government_directory, "lookup_officials", lookup)
    address = {"street": "123 Private Home Road", "city": "Reisterstown", "state": "MD", "zip_code": "21136"}

    first = government_directory.lookup_government(session, **address)
    second = government_directory.lookup_government(session, **address)

    assert len(calls) == 1
    assert first["cache"]["hit"] is False
    assert second["cache"]["hit"] is True
    assert session.query(CivicProviderLookupAudit).count() == 1
    cache = session.query(CivicAddressLookupCache).one()
    assert cache.address_hash != address["street"]
    assert address["street"] not in cache.payload_json
    assert address["street"] not in json.dumps(second)


def test_daily_credit_limit_blocks_a_second_uncached_address(monkeypatch, session):
    _enable(monkeypatch, daily_limit="1")
    monkeypatch.setattr(government_directory, "lookup_officials", lambda **_address: [])

    government_directory.lookup_government(
        session, street="1 First Street", city="Example", state="MD", zip_code="21136"
    )

    with pytest.raises(government_directory.CivicLookupBudgetExceeded):
        government_directory.lookup_government(
            session, street="2 Second Street", city="Example", state="MD", zip_code="21136"
        )

    assert session.query(CivicProviderLookupAudit).count() == 1
