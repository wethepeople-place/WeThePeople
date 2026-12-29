import pytest
from routers import lookup


@pytest.fixture(autouse=True)
def term_119(monkeypatch):
    monkeypatch.setattr(lookup, "_current_congress_number", lambda: 119)


class Member:
    def __init__(self, person_id, bioguide_id, chamber):
        self.person_id = person_id
        self.bioguide_id = bioguide_id
        self.chamber = chamber


def test_official_house_zip_parser_handles_current_district(monkeypatch):
    class Response:
        text = '<script>var districts=["MD02"];</script>'

        def raise_for_status(self):
            return None

    monkeypatch.setattr(lookup.requests, "get", lambda *args, **kwargs: Response())
    assert lookup._official_house_districts("21136") == [("MD", 2)]


def test_census_zip_crosswalk_resolves_current_district(monkeypatch):
    class Response:
        text = "\n".join([
            "OID_CD119_20|GEOID_CD119_20|NAMELSAD_CD119_20|AREALAND_CD119_20|AREAWATER_CD119_20|MTFCC_CD119_20|FUNCSTAT_CD119_20|OID_ZCTA5_20|GEOID_ZCTA5_20",
            "1|2407|Congressional District 7|1|0|G5200|N|2|21201",
            "1|2407|Congressional District 7|1|0|G5200|N|3|21202",
        ])

        def raise_for_status(self):
            return None

    monkeypatch.setattr(lookup.requests, "get", lambda *args, **kwargs: Response())
    assert lookup._census_house_districts("21201", "MD") == [("MD", 7)]


def test_resolver_falls_back_to_census_and_reports_source(monkeypatch):
    monkeypatch.setattr(lookup, "_official_house_districts", lambda zip_code: [])
    monkeypatch.setattr(lookup, "_census_house_districts", lambda zip_code, state: [("MD", 7)])

    districts, source = lookup._resolve_house_districts("21201", "MD")

    assert districts == [("MD", 7)]
    assert source["publisher"].startswith("U.S. Census Bureau")


def test_house_clerk_roster_resolves_bioguide(monkeypatch):
    class Response:
        content = b"""<?xml version="1.0"?>
        <MemberData><title-info><congress-num>119</congress-num></title-info><members><member><statedistrict>MD07</statedistrict>
        <member-info><namelist>Mfume, Kweisi</namelist><bioguideID>M000687</bioguideID>
        <official-name>Kweisi Mfume</official-name><party>D</party></member-info>
        </member></members></MemberData>"""

        def raise_for_status(self):
            return None

    monkeypatch.setattr(lookup.requests, "get", lambda *args, **kwargs: Response())
    members = lookup._house_clerk_members("MD", {7})

    assert [(member["bioguide_id"], member["district"]) for member in members] == [("M000687", 7)]
    assert members[0]["name"] == "Kweisi Mfume"
    assert members[0]["source"]["publisher"] == "Office of the Clerk, U.S. House"


def test_live_congress_members_returns_senators_and_resolved_house_member(monkeypatch):
    class Response:
        def __init__(self, items):
            self.items = items

        def raise_for_status(self):
            return None

        def json(self):
            return {"members": self.items}

    def member(bioguide, name, chamber):
        return {
            "bioguideId": bioguide,
            "name": name,
            "partyName": "Democratic",
            "terms": {"item": [{"chamber": chamber, "startYear": 2025}]},
            "url": f"https://api.congress.gov/v3/member/{bioguide}",
        }

    def get(url, **kwargs):
        assert kwargs["params"]["api_key"] == "test-key"
        assert "headers" not in kwargs
        if url.endswith("/member/congress/119/MD"):
            return Response([
                member("V000128", "Van Hollen, Chris", "Senate"),
                member("A000382", "Alsobrooks, Angela D.", "Senate"),
            ])
        if url.endswith("/member/congress/119/MD/2"):
            return Response([
                member("O000176", "Olszewski, Johnny", "House of Representatives"),
            ])
        raise AssertionError(f"Unexpected Congress.gov URL: {url}")

    monkeypatch.setenv("CONGRESS_API_KEY", "test-key")
    monkeypatch.setattr(lookup, "_house_clerk_members", lambda state, districts: [])
    monkeypatch.setattr(lookup.requests, "get", get)
    members = lookup._live_congress_members("MD", {2})

    assert {(member["bioguide_id"], member["chamber"]) for member in members} == {
        ("O000176", "house"),
        ("V000128", "senate"),
        ("A000382", "senate"),
    }
    assert all(member["source"]["publisher"] == "Congress.gov" for member in members)
    assert all(member["profile_available"] is False for member in members)

    lookup._congress_member_cache.clear()
    senators = lookup._live_congress_members("MD", set())
    assert {member["bioguide_id"] for member in senators} == {"V000128", "A000382"}
    assert all(member["chamber"] == "senate" for member in senators)


def test_official_house_identity_repairs_senators_only_legacy_result():
    alsobrooks = Member("angela_d_alsobrooks", "A000382", "senate")
    van_hollen = Member("chris_van_hollen", "V000128", "senate")
    mfume = Member("kweisi_mfume", "M000687", "house")
    members = lookup._merge_official_house_member(
        [alsobrooks, van_hollen, mfume],
        [alsobrooks, van_hollen],
        [
            {"bioguide_id": "A000382", "chamber": "senate"},
            {"bioguide_id": "V000128", "chamber": "senate"},
            {"bioguide_id": "M000687", "chamber": "house"},
        ],
    )

    assert [member.person_id for member in members] == [
        "angela_d_alsobrooks",
        "chris_van_hollen",
        "kweisi_mfume",
    ]
    assert lookup._has_house_member(members) is True


def test_zip_crossing_house_districts_still_returns_senators(monkeypatch):
    class EmptyQuery:
        def filter(self, *args):
            return self

        def order_by(self, *args):
            return self

        def all(self):
            return []

    class EmptyDB:
        def query(self, *args):
            return EmptyQuery()

    senators = [
        {"person_id": "a000382", "name": "Angela D. Alsobrooks", "chamber": "senate"},
        {"person_id": "v000128", "name": "Chris Van Hollen", "chamber": "senate"},
    ]
    monkeypatch.setattr(lookup, "_zip_to_state", lambda zip_code: "MD")
    monkeypatch.setattr(lookup, "_cached_district_lookup", lambda zip_code: None)
    monkeypatch.setattr(lookup, "_resolve_house_districts", lambda zip_code, state: ([], {
        "publisher": "Official sources",
        "url": "https://example.test",
    }))
    monkeypatch.setattr(lookup, "_live_congress_members", lambda state, districts: senators)

    response = lookup.zip_lookup("21208", EmptyDB())

    assert response["districts"] == []
    assert response["district_resolution_required"] is True
    assert response["representative_count"] == 2
    assert response["representatives"] == senators
