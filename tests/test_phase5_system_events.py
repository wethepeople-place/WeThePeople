from datetime import date, datetime, timezone
import json

from models.database import TrackedMember
from models.finance_models import SECFiling, TrackedInstitution
from models.energy_models import EnergyEmission, TrackedEnergyCompany
from models.fara_models import FARAForeignPrincipal, FARARegistrant, FARAShortForm
from models.health_models import FDARecall, TrackedCompany
from models.social_models import SystemEvent
from models.transportation_models import NHTSARecall, TrackedTransportationCompany
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.phase5_system_events import (
    reconcile_phase5_recall_events,
    reconcile_phase5_sanction_events,
)
from services.phase5_sec_events import reconcile_phase5_sec_filing_events
from services.phase5_emission_events import reconcile_phase5_emission_events
from services.phase5_fara_events import reconcile_phase5_fara_events


def test_recall_reconciliation_is_durable_density_limited_and_idempotent(db_session):
    health = TrackedCompany(
        company_id="phase5-health",
        display_name="Phase Five Health",
        sector_type="pharma",
        is_active=1,
    )
    transport = TrackedTransportationCompany(
        company_id="phase5-transport",
        display_name="Phase Five Motors",
        sector_type="automotive",
        is_active=1,
    )
    fda_material = FDARecall(
        company_id=health.company_id,
        recall_number="F-1000-2026",
        classification="Class I",
        recall_initiation_date=date(2026, 12, 10),
        product_description="Example medicine",
        reason_for_recall="Potential contamination",
        status="Ongoing",
        dedupe_hash="a" * 64,
    )
    fda_low_value = FDARecall(
        company_id=health.company_id,
        recall_number="F-1001-2026",
        classification="Class III",
        recall_initiation_date=date(2026, 12, 9),
        product_description="Example packaging",
        reason_for_recall="Label formatting",
        status="Ongoing",
        dedupe_hash="b" * 64,
    )
    nhtsa = NHTSARecall(
        company_id=transport.company_id,
        recall_number="26V999000",
        make="Phase",
        model="Five",
        model_year=2026,
        recall_date="2026-12-11",
        component="AIR BAGS",
        summary="Air bag may not deploy.",
        consequence="Increased injury risk.",
        remedy="Dealers will replace the part.",
        dedupe_hash="c" * 64,
    )
    db_session.add_all([health, transport, fda_material, fda_low_value, nhtsa])
    db_session.commit()

    first = reconcile_phase5_recall_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")
    db_session.commit()
    second = reconcile_phase5_recall_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")

    assert first["published"] == 1
    assert first["suppressed"] == 2
    assert second["existing"] == 3
    assert db_session.query(SystemEvent).filter_by(event_type="product_recall").count() == 3
    assert db_session.query(SystemEvent).filter_by(event_key=f"recall:fda:{'b' * 64}").one().suppression_reason == "below_materiality_threshold"
    assert db_session.query(SystemEvent).filter_by(event_key=f"recall:fda:{'a' * 64}").one().suppression_reason == "batch_density_limit"
    published = db_session.query(SystemEvent).filter_by(event_key=f"recall:nhtsa:{'c' * 64}").one()
    assert published.publish_state == "published"
    assert "Phase Five Motors" in published.payload_json
    accountability = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="accountability")
    assert accountability.filter(SystemEvent.event_type == "product_recall").count() == 1


def test_recall_event_ids_are_valid_for_engagement():
    _validate_event_id(f"recall:fda:{'d' * 64}")
    _validate_event_id(f"recall:nhtsa:{'e' * 64}")


def test_sanctions_reconciliation_requires_source_detail_and_is_density_limited(db_session):
    member = TrackedMember(
        person_id="phase5-member",
        bioguide_id="P500001",
        display_name="Phase Five Member",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
        sanctions_status="sdn",
        sanctions_data=json.dumps({
            "ent_num": "12345",
            "sdn_name": "PHASE FIVE MEMBER",
            "sdn_type": "individual",
            "program": "GLOMAG",
        }),
        sanctions_checked_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    institution = TrackedInstitution(
        institution_id="phase5-bank",
        display_name="Phase Five Bank",
        sector_type="bank",
        is_active=1,
        sanctions_status="multi",
        sanctions_data=json.dumps({
            "opensanctions_id": "ofac-67890",
            "datasets": "US OFAC SDN; EU CFSP",
            "sanctions": "US and EU programs",
        }),
        sanctions_checked_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
    )
    unsupported = TrackedInstitution(
        institution_id="phase5-pep",
        display_name="Phase Five PEP",
        sector_type="bank",
        is_active=1,
        sanctions_status="pep",
        sanctions_checked_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
    )
    db_session.add_all([member, institution, unsupported])
    db_session.commit()

    first = reconcile_phase5_sanction_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()
    second = reconcile_phase5_sanction_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert first == {"published": 1, "suppressed": 2, "existing": 0, "scanned": 3}
    assert second["existing"] == 3
    events = db_session.query(SystemEvent).filter_by(event_type="sanctions_match").all()
    assert len(events) == 3
    published = next(event for event in events if event.publish_state == "published")
    assert published.person_id == member.person_id
    assert published.source_url.endswith("Details.aspx?id=12345")
    assert "does not independently establish wrongdoing" in published.payload_json
    assert {event.suppression_reason for event in events if event.publish_state == "suppressed"} == {
        "batch_density_limit",
        "not_a_sanctions_designation",
    }
    accountability = _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="accountability"
    )
    assert accountability.filter(SystemEvent.event_type == "sanctions_match").count() == 1


def test_sanction_event_ids_are_valid_for_engagement():
    _validate_event_id(f"sanction:politics:phase5-member:{'f' * 64}")


def test_sec_filing_reconciliation_groups_issuer_day_and_suppresses_noise(db_session):
    institutions = [
        TrackedInstitution(
            institution_id=f"phase5-sec-{suffix}",
            display_name=f"Phase Five {suffix.upper()} Bank",
            sector_type="bank",
            is_active=1,
        )
        for suffix in ("a", "b", "c", "d", "e")
    ]
    db_session.add_all(institutions)
    db_session.flush()

    filings = [
        SECFiling(institution_id="phase5-sec-a", accession_number="0000000001-26-000001", form_type="10-K", filing_date=date(2026, 12, 12), filing_url="https://www.sec.gov/Archives/a-10k", description="Annual report", dedupe_hash="a1"),
        SECFiling(institution_id="phase5-sec-a", accession_number="0000000001-26-000002", form_type="8-K", filing_date=date(2026, 12, 12), filing_url="https://www.sec.gov/Archives/a-8k", description="Current report", dedupe_hash="a2"),
        SECFiling(institution_id="phase5-sec-a", accession_number="0000000001-26-000003", form_type="10-Q", filing_date=date(2026, 12, 12), filing_url="https://www.sec.gov/Archives/a-10q", description="Quarterly report", dedupe_hash="a3"),
        SECFiling(institution_id="phase5-sec-a", accession_number="0000000001-26-000004", form_type="DEF 14A", filing_date=date(2026, 12, 12), filing_url="https://www.sec.gov/Archives/a-proxy", description="Proxy statement", dedupe_hash="a4"),
        SECFiling(institution_id="phase5-sec-b", accession_number="0000000002-26-000001", form_type="10-Q", filing_date=date(2026, 12, 11), filing_url="https://www.sec.gov/Archives/b-10q", description="Quarterly report", dedupe_hash="b1"),
        SECFiling(institution_id="phase5-sec-c", accession_number="0000000003-26-000001", form_type="4", filing_date=date(2026, 12, 10), filing_url="https://www.sec.gov/Archives/c-form4", description="Insider ownership filing", dedupe_hash="c1"),
        SECFiling(institution_id="phase5-sec-d", accession_number="0000000004-26-000001", form_type="10-Q/A", filing_date=date(2026, 12, 9), filing_url="https://www.sec.gov/Archives/d-amendment", description="Amended quarterly report", dedupe_hash="d1"),
        SECFiling(institution_id="phase5-sec-e", accession_number="0000000005-26-000001", form_type="10-K", filing_date=date(2026, 1, 1), filing_url="https://www.sec.gov/Archives/e-old", description="Old annual report", dedupe_hash="e1"),
    ]
    db_session.add_all(filings)
    db_session.commit()

    first = reconcile_phase5_sec_filing_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()

    assert first == {"published": 1, "suppressed": 4, "existing": 0, "scanned": 5}
    events = db_session.query(SystemEvent).filter_by(event_type="sec_filing_batch").all()
    assert len(events) == 5
    published = next(event for event in events if event.publish_state == "published")
    payload = json.loads(published.payload_json)
    assert published.source_type == "sec_edgar"
    assert payload["sec_filing_count"] == 4
    assert {item["form_type"] for item in payload["sec_filings"]} == {"10-K", "8-K", "10-Q", "DEF 14A"}
    assert {event.suppression_reason for event in events if event.publish_state == "suppressed"} == {
        "batch_density_limit",
        "below_materiality_threshold",
        "amendment_only",
        "stale_source_record",
    }

    db_session.add(SECFiling(
        institution_id="phase5-sec-a",
        accession_number="0000000001-26-000005",
        form_type="S-1",
        filing_date=date(2026, 12, 12),
        filing_url="https://www.sec.gov/Archives/a-s1",
        description="Registration statement",
        dedupe_hash="a5",
    ))
    db_session.commit()
    second = reconcile_phase5_sec_filing_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()

    assert second["existing"] == 5
    refreshed = db_session.query(SystemEvent).filter_by(event_key=published.event_key).one()
    assert json.loads(refreshed.payload_json)["sec_filing_count"] == 5
    accountability = _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="accountability"
    )
    assert accountability.filter(SystemEvent.event_type == "sec_filing_batch").count() == 1


def test_sec_filing_event_ids_are_valid_for_engagement():
    _validate_event_id(f"sec-filings:{'a' * 64}")


def test_emissions_reconciliation_groups_facilities_and_limits_feed_density(db_session):
    companies = [
        TrackedEnergyCompany(company_id=f"phase5-energy-{suffix}", display_name=f"Phase Five Energy {suffix.upper()}", sector_type="energy", is_active=1)
        for suffix in ("a", "b")
    ]
    db_session.add_all(companies)
    db_session.flush()
    rows = []
    for company_index, company in enumerate(companies):
        for year, base in ((2022, 250_000), (2023, 450_000)):
            for facility_index in range(4):
                rows.append(EnergyEmission(
                    company_id=company.company_id,
                    facility_name=f"Facility {company_index}-{facility_index}",
                    facility_id_epa=f"{company_index}{facility_index}",
                    facility_state="TX",
                    reporting_year=year,
                    total_emissions=base + facility_index * 10_000,
                    emission_type="Total GHG",
                    source_url=f"https://ghgdata.epa.gov/facility/{company_index}{facility_index}",
                    dedupe_hash=f"{company_index}-{facility_index}-{year}",
                ))
    db_session.add_all(rows)
    db_session.commit()

    first = reconcile_phase5_emission_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")
    db_session.commit()
    second = reconcile_phase5_emission_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")

    assert first == {"published": 1, "suppressed": 1, "existing": 0, "scanned": 2}
    assert second["existing"] == 2
    events = db_session.query(SystemEvent).filter_by(event_type="emissions_report").all()
    assert len(events) == 2
    published = next(event for event in events if event.publish_state == "published")
    payload = json.loads(published.payload_json)
    assert payload["emission_facility_count"] == 4
    assert len(payload["emission_facilities"]) == 4
    assert payload["emission_reporting_year"] == 2023
    assert payload["emission_previous_year"] == 2022
    assert "not ownership-adjusted" in payload["summary"]
    assert next(event for event in events if event.publish_state == "suppressed").suppression_reason == "batch_density_limit"
    accountability = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="accountability")
    assert accountability.filter(SystemEvent.event_type == "emissions_report").count() == 1


def test_emissions_event_ids_are_valid_for_engagement():
    _validate_event_id(f"emissions:{'b' * 64}")


def test_fara_reconciliation_groups_principals_and_suppresses_stale_or_terminated_rows(db_session):
    registrants = [
        FARARegistrant(
            registration_number="7001",
            registrant_name="Phase Five Public Affairs",
            registration_date="12/12/2026",
            status="Active",
            dedupe_hash="fara-registrant-7001",
        ),
        FARARegistrant(
            registration_number="7002",
            registrant_name="Phase Five Global Counsel",
            registration_date="12/11/2026",
            status="Active",
            dedupe_hash="fara-registrant-7002",
        ),
        FARARegistrant(
            registration_number="7003",
            registrant_name="Phase Five Old Counsel",
            registration_date="01/01/2024",
            status="Active",
            dedupe_hash="fara-registrant-7003",
        ),
        FARARegistrant(
            registration_number="7004",
            registrant_name="Phase Five Former Counsel",
            registration_date="12/10/2026",
            termination_date="12/12/2026",
            status="Terminated",
            dedupe_hash="fara-registrant-7004",
        ),
    ]
    principals = []
    for index in range(4):
        principals.append(FARAForeignPrincipal(
            registration_number="7001",
            registrant_name="Phase Five Public Affairs",
            foreign_principal_name=f"Foreign Principal {index + 1}",
            country="Exampleland" if index < 2 else "Test Republic",
            principal_registration_date="12/12/2026",
            status="Active",
            dedupe_hash=f"fara-principal-7001-{index}",
        ))
    principals.extend([
        FARAForeignPrincipal(
            registration_number="7002",
            registrant_name="Phase Five Global Counsel",
            foreign_principal_name="Density Limited Principal",
            country="Exampleland",
            principal_registration_date="12/11/2026",
            status="Active",
            dedupe_hash="fara-principal-7002",
        ),
        FARAForeignPrincipal(
            registration_number="7003",
            registrant_name="Phase Five Old Counsel",
            foreign_principal_name="Stale Principal",
            country="Exampleland",
            principal_registration_date="01/01/2024",
            status="Active",
            dedupe_hash="fara-principal-7003",
        ),
        FARAForeignPrincipal(
            registration_number="7004",
            registrant_name="Phase Five Former Counsel",
            foreign_principal_name="Terminated Principal",
            country="Exampleland",
            principal_registration_date="12/10/2026",
            status="Active",
            dedupe_hash="fara-principal-7004",
        ),
    ])
    agents = [
        FARAShortForm(
            registration_number="7001",
            registrant_name="Phase Five Public Affairs",
            agent_name=f"Registered Agent {index + 1}",
            short_form_date="12/12/2026",
            status="Active",
            dedupe_hash=f"fara-agent-7001-{index}",
        )
        for index in range(2)
    ]
    db_session.add_all([*registrants, *principals, *agents])
    db_session.commit()

    first = reconcile_phase5_fara_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()
    second = reconcile_phase5_fara_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert first == {"published": 1, "suppressed": 3, "existing": 0, "scanned": 4}
    assert second["existing"] == 4
    events = db_session.query(SystemEvent).filter_by(event_type="fara_registration_batch").all()
    assert len(events) == 4
    published = next(event for event in events if event.publish_state == "published")
    payload = json.loads(published.payload_json)
    assert published.source_type == "doj_fara"
    assert payload["fara_registration_number"] == "7001"
    assert payload["fara_foreign_principal_count"] == 4
    assert payload["fara_country_count"] == 2
    assert payload["fara_agent_count"] == 2
    assert "does not by itself establish wrongdoing" in payload["summary"]
    assert {event.suppression_reason for event in events if event.publish_state == "suppressed"} == {
        "batch_density_limit",
        "stale_source_record",
        "terminated_registrant",
    }
    accountability = _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="accountability"
    )
    assert accountability.filter(SystemEvent.event_type == "fara_registration_batch").count() == 1


def test_fara_event_ids_are_valid_for_engagement():
    _validate_event_id(f"fara:{'c' * 64}")

