from datetime import date
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.database import Base, Bill, MemberVote, TrackedMember, Vote
from routers import lookup


def test_latest_vote_includes_related_bill_title(monkeypatch):
    monkeypatch.setattr(lookup, "_current_congress_number", lambda: 119)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        member = TrackedMember(
            person_id="andy_harris",
            bioguide_id="H001052",
            display_name="Andy Harris",
            chamber="house",
            state="MD",
            party="R",
            is_active=1,
        )
        bill = Bill(
            bill_id="hres1075-119",
            congress=119,
            bill_type="hres",
            bill_number=1075,
            title="Stop Insider Trading Act",
        )
        vote = Vote(
            congress=119,
            chamber="house",
            roll_number=42,
            question="HRES1075",
            vote_date=date(2026, 2, 24),
            related_bill_congress=119,
            related_bill_type="HRES",
            related_bill_number=1075,
            result="Passed",
            source_url="https://www.congress.gov/vote/119th-congress/house-vote/42",
        )
        session.add_all([member, bill, vote])
        session.flush()
        session.add(MemberVote(
            vote_id=vote.id,
            person_id=member.person_id,
            bioguide_id=member.bioguide_id,
            member_name=member.display_name,
            party=member.party,
            state=member.state,
            position="Yea",
        ))
        session.commit()

        monkeypatch.setattr(lookup, "_zip_overrides", {
            "99999": {"state": "MD", "house_person_id": "andy_harris"},
        })
        response = lookup.zip_lookup("99999", session)

    latest_vote = response["representatives"][0]["votes"][0]
    assert latest_vote["bill_title"] == "Stop Insider Trading Act"
    assert latest_vote["related_bill"] == "HRES1075"


def test_connected_record_reuses_contact_office_panel():
    source = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "pages" / "RepresentativeLookupPage.tsx").read_text(encoding="utf-8")
    assert 'buttonVariant="compact"' in source
    assert "issueSlug={issueSlug}" in source


def test_authoritative_district_rejects_stale_state_house_members(monkeypatch):
    monkeypatch.setattr(lookup, "_current_congress_number", lambda: 119)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        session.add_all([
            TrackedMember(
                person_id="maria_elvira_salazar",
                bioguide_id="S000168",
                display_name="Maria Elvira Salazar",
                chamber="house",
                state="FL",
                party="R",
                is_active=1,
            ),
            TrackedMember(
                person_id="anna_paulina_luna",
                bioguide_id="L000596",
                display_name="Anna Paulina Luna",
                chamber="house",
                state="FL",
                party="R",
                is_active=1,
            ),
            TrackedMember(
                person_id="rick_scott",
                bioguide_id="S001217",
                display_name="Rick Scott",
                chamber="senate",
                state="FL",
                party="R",
                is_active=1,
            ),
            TrackedMember(
                person_id="ashley_moody",
                bioguide_id="M001242",
                display_name="Ashley Moody",
                chamber="senate",
                state="FL",
                party="R",
                is_active=1,
            ),
        ])
        session.commit()

        lookup._lookup_response_cache.clear()
        monkeypatch.setattr(lookup, "_zip_overrides", {})
        monkeypatch.setattr(lookup, "_zip_to_state", lambda zip_code: "FL")
        monkeypatch.setattr(
            lookup,
            "_cached_district_lookup",
            lambda zip_code: (_ for _ in ()).throw(AssertionError("legacy ZIP provider must not be used")),
        )
        monkeypatch.setattr(
            lookup,
            "_resolve_house_districts",
            lambda zip_code, state: ([('FL', 27)], {"publisher": "U.S. House", "url": "https://house.gov"}),
        )
        monkeypatch.setattr(
            lookup,
            "_live_congress_members",
            lambda state, districts: [{"bioguide_id": "S000168", "chamber": "house"}],
        )

        response = lookup.zip_lookup("33131", session)
        lookup._lookup_response_cache.clear()

    assert response["districts"] == [27]
    assert response["district_resolution_required"] is False
    assert {member["person_id"] for member in response["representatives"]} == {
        "maria_elvira_salazar",
        "rick_scott",
        "ashley_moody",
    }
    assert all(member["person_id"] != "anna_paulina_luna" for member in response["representatives"])


def test_verified_fast_path_skips_slow_public_record_joins(monkeypatch):
    monkeypatch.setattr(lookup, "_current_congress_number", lambda: 119)
    members = [
        SimpleNamespace(
            person_id="maria_elvira_salazar", bioguide_id="S000168",
            display_name="Maria Elvira Salazar", chamber="house",
            state="FL", party="R", photo_url=None,
        ),
        SimpleNamespace(
            person_id="anna_paulina_luna", bioguide_id="L000596",
            display_name="Anna Paulina Luna", chamber="house",
            state="FL", party="R", photo_url=None,
        ),
        SimpleNamespace(
            person_id="rick_scott", bioguide_id="S001217",
            display_name="Rick Scott", chamber="senate",
            state="FL", party="R", photo_url=None,
        ),
        SimpleNamespace(
            person_id="ashley_moody", bioguide_id="M001244",
            display_name="Ashley Moody", chamber="senate",
            state="FL", party="R", photo_url=None,
        ),
    ]

    class MemberQuery:
        def filter(self, *args):
            return self

        def order_by(self, *args):
            return self

        def all(self):
            return members

    class OneQueryDB:
        query_count = 0

        def query(self, *args):
            self.query_count += 1
            if self.query_count > 1:
                raise AssertionError("lightweight lookup must skip public-record enrichment queries")
            return MemberQuery()

    lookup._lookup_response_cache.clear()
    monkeypatch.setattr(lookup, "_zip_overrides", {
        "33131": {
            "state": "FL",
            "district": 27,
            "house_person_id": "maria_elvira_salazar",
            "lightweight": True,
        },
    })

    response = lookup.zip_lookup("33131", OneQueryDB())
    lookup._lookup_response_cache.clear()

    assert response["districts"] == [27]
    assert response["district_resolution_required"] is False
    assert {member["person_id"] for member in response["representatives"]} == {
        "maria_elvira_salazar",
        "rick_scott",
        "ashley_moody",
    }
    assert all(member["votes"] == [] for member in response["representatives"])
