from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH, load_fixture as load_agenda
from jobs.load_housing_rent_slice import load_fixture
import json
from models.database import Base, get_db
from routers.issues import router
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS
from tests.test_housing_rent_loader import _fixture


def _client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), Session


def test_issue_api_empty_state_and_missing_issue():
    client, Session = _client()
    assert client.get("/issues/housing-rent").status_code == 404

    agenda = client.get("/issues")
    assert agenda.status_code == 200
    assert agenda.json()["total"] == 0
    assert agenda.json()["items"] == []
    assert agenda.json()["posting_topics"] == []

    with Session() as session:
        from models.issue_models import Issue

        session.add(Issue(slug="housing-rent", title="Housing & Rent"))
        session.commit()

    summary = client.get("/issues/housing-rent").json()
    assert summary["evidence_series_count"] == 1
    assert summary["bill_count"] == 0
    assert client.get("/issues/housing-rent/evidence").json() == {
        "issue_slug": "housing-rent",
        "total": 1,
        "series": [client.get("/issues/housing-rent/evidence").json()["series"][0]],
    }
    assert client.get("/issues/housing-rent/bills").json() == {
        "issue_slug": "housing-rent",
        "total": 0,
        "bills": [],
    }
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert {"IssueSummaryResponse", "IssueEvidenceResponse", "IssueBillsResponse"} <= set(schemas)


def test_housing_rent_api_preserves_exact_scope_identifiers_and_provenance():
    client, Session = _client()
    payload = _fixture()
    with Session() as session:
        load_fixture(payload, session)

    summary = client.get("/issues/housing-rent").json()
    evidence = client.get("/issues/housing-rent/evidence").json()
    bills = client.get("/issues/housing-rent/bills").json()

    assert summary == {
        "slug": "housing-rent",
        "title": "Housing & Rent",
        "summary": None,
        "evidence_series_count": 4,
        "bill_count": 7,
    }
    assert evidence["total"] == 4
    assert {item["key"] for item in evidence["series"]} == {"apnorc-2026-public-priority-share", "hud_fmr_2br_proxy", "rent_cpi", "avg_wage"}
    assert bills["total"] == 7
    assert {item["bill_id"] for item in bills["bills"]} == {
        "hr1-119", "hr6644-119", "s968-119", "hr6124-119",
        "s3207-119", "hr2725-119", "s1515-119",
    }
    assert {item["phase"] for item in bills["bills"]} == {"upcoming"}

    for source in [
        *(item["source"] for item in evidence["series"]),
        *(obs["source"] for item in evidence["series"] for obs in item["observations"]),
        *(item["source"] for item in bills["bills"]),
    ]:
        assert source["url"].startswith("https://")
        assert source["publisher"]
        assert datetime.fromisoformat(source["retrieved_at"]).replace(tzinfo=timezone.utc)


def test_issue_bill_api_accepts_enacted_phase():
    client, Session = _client()
    payload = _fixture()
    payload["bills"][0]["phase"] = "enacted"
    with Session() as session:
        load_fixture(payload, session)
    response = client.get("/issues/housing-rent/bills")
    assert response.status_code == 200
    assert "enacted" in {item["phase"] for item in response.json()["bills"]}


def test_issue_agenda_returns_one_native_member_ranked_topic_list():
    client, Session = _client()
    with Session() as session:
        load_fixture(_fixture(), session)
        load_agenda(json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8")), session)
        from models.issue_models import Issue

        session.add_all(
            Issue(slug=topic["slug"], title=topic["title"], summary=topic["summary"])
            for topic in ADDITIONAL_AGENDA_TOPICS
        )
        session.commit()

    response = client.get("/issues")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 24
    assert payload["items"][0]["agenda_number"] == 1
    assert [item["slug"] for item in payload["items"][:4]] == [
        "police-conduct",
        "ai-safety",
        "hemp-cannabis",
        "wars",
    ]
    housing = next(item for item in payload["items"] if item["slug"] == "housing-rent")
    assert housing["agenda_number"] == 10
    assert housing["yes_count"] == 0
    assert housing["no_count"] == 0
    assert {"Police Conduct", "AI Safety", "Hemp & Cannabis", "Wars"} <= {
        item["title"] for item in payload["items"]
    }
    assert set(payload) == {"total", "items", "posting_topics"}
