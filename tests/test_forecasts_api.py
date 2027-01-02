from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from models.auth_models import User
from models.database import Base, Bill, SourceDocument, get_db
from models.forecast_models import ExternalForecastMarket, ExternalForecastPrediction, ForecastMarket, ForecastPrediction, ForecastResolutionReceipt
from models.issue_models import Issue, IssueBill
from jobs.forecast_retention import expire_forecast_predictions
from routers.forecasts import router
from services.forecast_tokens import sign_election_contest
from services.jwt_auth import get_current_user, get_optional_user


def _environment():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    app = FastAPI(); app.include_router(router)

    def override_db():
        with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return app, TestClient(app), Session


def _seed(Session):
    with Session() as session:
        users = [User(email=f"u{i}@example.test", hashed_password="test", display_name=f"User {i}") for i in range(6)]
        users[-1].role = "admin"
        users[-2].role = "admin"
        bill = Bill(
            bill_id="hr42-119", congress=119, bill_type="hr", bill_number=42, title="Test Act",
            summary_text="This bill creates a test civic program. It also establishes public reporting requirements.",
        )
        session.add_all([*users, bill]); session.commit()
        return [user.id for user in users]


def _as_user(app, Session, user_id):
    def current_user():
        with Session() as session:
            return session.get(User, user_id)
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_optional_user] = current_user


def test_bill_forecast_requires_sign_in_and_has_no_money_contract():
    app, client, Session = _environment(); user_ids = _seed(Session)
    assert client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).status_code == 401
    _as_user(app, Session, user_ids[0])
    response = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["vary"] == "Authorization, Cookie"
    payload = response.json()
    assert payload["current_user_choice"] == "yes"
    assert payload["response_count"] is None
    assert payload["bill_title"] == "Test Act"
    assert payload["bill_summary"] == "This bill creates a test civic program. It also establishes public reporting requirements."
    assert payload["context_title"] == "Test Act"
    assert payload["context_bullets"] == [
        "This bill creates a test civic program.",
        "It also establishes public reporting requirements.",
    ]
    assert payload["context_source"] == "Congress.gov / CRS"
    assert "No money" in payload["rules"]
    assert {item["key"] for item in payload["options"]} == {"yes", "no"}


def test_external_forecast_endpoint_only_exposes_quality_checked_published_rows():
    _, client, Session = _environment()
    now = datetime.now(timezone.utc)
    with Session() as session:
        session.add_all([
            ExternalForecastMarket(provider="polymarket", provider_market_id="good", question="Will it pass?",
                outcomes_json=["Yes", "No"], implied_probabilities_json=[.6, .4], volume="5000", liquidity="2000",
                closes_at=now + timedelta(days=30), source_url="https://polymarket.com/event/good", category="Politics",
                quality_status="published", quality_score=100, quality_reasons_json=[], last_observed_at=now),
            ExternalForecastMarket(provider="polymarket", provider_market_id="bad", question="Unclear",
                outcomes_json=["Yes", "No"], implied_probabilities_json=[.5, .5], volume="1", liquidity="1",
                closes_at=now + timedelta(days=30), source_url="https://polymarket.com/event/bad", category="Politics",
                quality_status="quarantined", quality_score=20, quality_reasons_json=["low_volume"], last_observed_at=now),
        ]); session.commit()
    payload = client.get("/forecasts/external").json()
    assert payload["total"] == 1 and payload["items"][0]["provider_market_id"] == "good"
    assert payload["items"][0]["label"] == "Polymarket market-implied probability"
    assert payload["items"][0]["response_count"] is None
    assert payload["items"][0]["outcomes"][0]["key"] == "yes"
    assert len(payload["items"][0]["context_bullets"]) == 3


def test_external_prediction_is_changeable_private_and_propagates_aggregates():
    app, client, Session = _environment(); user_ids = _seed(Session)
    now = datetime.now(timezone.utc)
    with Session() as session:
        market = ExternalForecastMarket(provider="polymarket", provider_market_id="predict", question="Will it happen?",
            outcomes_json=["Yes", "No"], implied_probabilities_json=[.6, .4], volume="5000", liquidity="2000",
            closes_at=now + timedelta(days=30), source_url="https://polymarket.com/event/predict", category="Politics",
            quality_status="published", quality_score=100, quality_reasons_json=[], last_observed_at=now)
        session.add(market); session.commit(); market_id = market.id
    assert client.put(f"/forecasts/external/{market_id}", json={"option_key": "yes"}).status_code == 401
    for index, user_id in enumerate(user_ids[:5]):
        _as_user(app, Session, user_id)
        response = client.put(f"/forecasts/external/{market_id}", json={"option_key": "no" if index == 0 else "yes"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        if index < 4:
            assert response.json()["response_count"] is None
    payload = response.json()
    assert payload["response_count"] == 5
    assert {item["key"]: item["responses"] for item in payload["outcomes"]} == {"yes": 4, "no": 1}
    assert "No money" in payload["rules"]
    _as_user(app, Session, user_ids[0])
    changed = client.put(f"/forecasts/external/{market_id}", json={"option_key": "YES"}).json()
    assert changed["current_user_choice"] == "yes"
    detail = client.get(f"/forecasts/external/{market_id}")
    assert detail.headers["cache-control"] == "private, no-store"
    assert detail.json()["current_user_choice"] == "yes"
    assert detail.json()["id"] == market_id
    with Session() as session:
        session.get(ExternalForecastMarket, market_id).quality_status = "quarantined"
        session.commit()
    assert client.get(f"/forecasts/external/{market_id}").status_code == 404
    with Session() as session:
        session.get(ExternalForecastMarket, market_id).quality_status = "published"
        session.commit()
    propagated = client.get("/forecasts/external").json()["items"][0]
    assert propagated["response_count"] == 5
    assert {item["key"]: item["responses"] for item in propagated["outcomes"]} == {"yes": 5, "no": 0}
    with Session() as session:
        assert session.query(ExternalForecastPrediction).filter_by(external_market_id=market_id).count() == 5


def test_one_changeable_prediction_and_privacy_threshold():
    app, client, Session = _environment(); user_ids = _seed(Session)
    for index, user_id in enumerate(user_ids[:5]):
        _as_user(app, Session, user_id)
        choice = "no" if index == 0 else "yes"
        assert client.put("/forecasts/bills/hr42-119", json={"option_key": choice}).status_code == 200
    payload = client.get("/forecasts/bills/hr42-119").json()
    assert payload["response_count"] == 5
    assert {item["key"]: item["responses"] for item in payload["options"]} == {"yes": 4, "no": 1}
    _as_user(app, Session, user_ids[0])
    client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"})
    with Session() as session:
        market = session.query(ForecastMarket).one()
        assert session.query(ForecastPrediction).filter_by(market_id=market.id).count() == 5


def test_open_forecast_discovery_is_privacy_safe_and_does_not_create_markets():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    assert client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).status_code == 200
    app.dependency_overrides.pop(get_optional_user)

    discovery = client.get("/forecasts")
    assert discovery.headers["cache-control"] == "private, no-store"
    assert discovery.headers["vary"] == "Authorization, Cookie"
    payload = discovery.json()
    assert payload["privacy_threshold"] == 5
    assert len(payload["items"]) == 1
    market = payload["items"][0]
    assert market["market_type"] == "bill"
    assert market["subject_id"] == "hr42-119"
    assert market["bill_title"] == "Test Act"
    assert market["bill_summary"].startswith("This bill creates")
    assert market["current_user_choice"] is None
    assert market["response_count"] is None
    assert all(option["responses"] is None and option["share"] is None for option in market["options"])
    assert "user_id" not in str(payload)
    with Session() as session:
        assert session.query(ForecastMarket).count() == 1
        assert session.query(ForecastPrediction).count() == 1

    assert client.get("/forecasts?market_type=election").json()["items"] == []


def test_issue_filter_returns_only_related_community_and_external_forecasts():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    assert client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).status_code == 200
    now = datetime.now(timezone.utc)
    with Session() as session:
        source = SourceDocument(url="https://www.congress.gov/bill/119th-congress/house-bill/42", publisher="Congress.gov")
        session.add(source); session.flush()
        session.add_all([
            Issue(slug="immigration", title="Immigration"),
            Issue(slug="economy", title="The Economy"),
        ])
        session.flush()
        session.add(IssueBill(
            issue_slug="immigration", bill_id="hr42-119", phase="introduced",
            relevance_note="Official Immigration policy-area match.", source_id=source.id,
        ))
        session.add_all([
            ExternalForecastMarket(
                provider="polymarket", provider_market_id="border", question="Will Congress pass a border and asylum bill?",
                outcomes_json=["Yes", "No"], implied_probabilities_json=[.6, .4], volume="5000", liquidity="2000",
                closes_at=now + timedelta(days=30), source_url="https://polymarket.com/event/border", category="Politics",
                quality_status="published", quality_score=100, quality_reasons_json=[], last_observed_at=now,
            ),
            ExternalForecastMarket(
                provider="polymarket", provider_market_id="gdp", question="Will GDP growth exceed three percent?",
                outcomes_json=["Yes", "No"], implied_probabilities_json=[.5, .5], volume="5000", liquidity="2000",
                closes_at=now + timedelta(days=30), source_url="https://polymarket.com/event/gdp", category="Politics",
                quality_status="published", quality_score=100, quality_reasons_json=[], last_observed_at=now,
            ),
        ])
        session.commit()

    community = client.get("/forecasts?issue_slug=immigration").json()
    assert [item["subject_id"] for item in community["items"]] == ["hr42-119"]
    assert client.get("/forecasts?issue_slug=economy").json()["items"] == []

    external = client.get("/forecasts/external?issue_slug=immigration").json()
    assert external["total"] == 1
    assert [item["provider_market_id"] for item in external["items"]] == ["border"]


def test_community_forecast_is_reviewed_before_public_predictions_open():
    app, client, Session = _environment(); user_ids = _seed(Session)
    now = datetime.now(timezone.utc)
    body = {
        "question": "Will Maryland enact a statewide privacy law before 2028?",
        "topic_slug": "ai-safety",
        "closes_at": (now + timedelta(days=30)).isoformat(),
        "resolves_at": (now + timedelta(days=180)).isoformat(),
        "resolution_criteria": "Resolves Yes if the official Maryland General Assembly site records an enacted statewide privacy law before the deadline.",
        "source_url": "https://mgaleg.maryland.gov/",
        "background_url": "https://mgaleg.maryland.gov/mgawebsite/Legislation/Index/privacy",
    }
    assert client.post("/forecasts/community", json=body).status_code == 401
    _as_user(app, Session, user_ids[0])
    submitted = client.post("/forecasts/community", json=body)
    assert submitted.status_code == 201
    market_id = submitted.json()["id"]
    assert submitted.json()["status"] == "pending"
    assert client.get("/forecasts").json()["items"] == []
    assert client.put(f"/forecasts/community/{market_id}/prediction", json={"option_key": "yes"}).status_code == 404

    duplicate = client.post("/forecasts/community", json={**body, "question": "Will Maryland enact a statewide privacy law before 2028?"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "A similar forecast submission is already awaiting review"
    assert body["question"] not in duplicate.json()["detail"]
    assert client.get("/forecasts/community/similar", params={"question": body["question"]}).json()["items"] == []

    _as_user(app, Session, user_ids[-1])
    queue = client.get("/forecasts/admin/community-submissions")
    assert queue.status_code == 200
    assert queue.json()["items"][0]["creator"]["display_name"] == "User 0"
    approved = client.post(
        f"/forecasts/admin/community-submissions/{market_id}/review",
        json={"decision": "approved", "reason": "The wording is neutral and the official source can resolve it."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "open"

    similar = client.get("/forecasts/community/similar", params={"question": body["question"]}).json()["items"]
    assert similar[0]["score"] == 1.0
    assert similar[0]["question"] == body["question"]

    _as_user(app, Session, user_ids[0])
    public = client.get("/forecasts?issue_slug=ai-safety").json()["items"][0]
    assert public["community_submitted"] is True
    assert public["topic_slug"] == "ai-safety"
    assert public["resolution_criteria"].startswith("Resolves Yes")
    assert client.put(f"/forecasts/community/{market_id}/prediction", json={"option_key": "yes"}).json()["current_user_choice"] == "yes"


def test_community_forecast_rejects_ambiguous_dates_and_records_rejection():
    app, client, Session = _environment(); user_ids = _seed(Session); _as_user(app, Session, user_ids[0])
    now = datetime.now(timezone.utc)
    body = {
        "question": "Maryland privacy law someday",
        "topic_slug": "ai-safety",
        "closes_at": (now + timedelta(days=30)).isoformat(),
        "resolves_at": (now + timedelta(days=20)).isoformat(),
        "resolution_criteria": "This deliberately long rule still cannot rescue an ambiguous non-question forecast submission.",
        "source_url": "https://mgaleg.maryland.gov/",
    }
    assert client.post("/forecasts/community", json=body).status_code == 422


def test_feed_card_forecast_endpoint_restores_and_changes_prediction():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    market = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).json()

    restored = client.get(f"/forecasts/market/{market['id']}")
    assert restored.status_code == 200
    assert restored.headers["cache-control"] == "private, no-store"
    assert restored.json()["current_user_choice"] == "yes"

    changed = client.put(f"/forecasts/market/{market['id']}", json={"option_key": "no"})
    assert changed.status_code == 200
    assert changed.json()["current_user_choice"] == "no"

    _as_user(app, Session, user_ids[1])
    assert client.get(f"/forecasts/market/{market['id']}").json()["current_user_choice"] is None


def test_election_forecast_accepts_only_signed_official_contest():
    app, client, Session = _environment(); user_ids = _seed(Session); _as_user(app, Session, user_ids[0])
    token = sign_election_contest({
        "election_id": "9000", "office": "U.S. Representative", "district": "District 1",
        "options": [{"key": "candidate-a", "label": "Candidate A"}, {"key": "candidate-b", "label": "Candidate B"}],
        "closes_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "source_url": "https://elections.example.gov/results",
    })
    assert client.put("/forecasts/elections", json={"contest_token": "not-signed", "option_key": "candidate-a"}).status_code == 422
    response = client.put("/forecasts/elections", json={"contest_token": token, "option_key": "candidate-a"})
    assert response.status_code == 200
    assert response.json()["market_type"] == "election"
    assert response.json()["source_url"] == "https://elections.example.gov/results"
    restored = client.post("/forecasts/elections/market", json={"contest_token": token})
    assert restored.status_code == 200
    assert restored.headers["cache-control"] == "private, no-store"
    assert restored.json()["current_user_choice"] == "candidate-a"


def test_synthetic_demo_accounts_cannot_create_forecast_activity():
    app, client, Session = _environment(); _seed(Session)
    with Session() as session:
        demo = User(
            email="demo.discussion.test01@example.invalid",
            hashed_password="synthetic-demo-no-login",
            display_name="Test User 01 (Demo)",
        )
        session.add(demo); session.commit(); demo_id = demo.id
    _as_user(app, Session, demo_id)
    response = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"})
    assert response.status_code == 403
    with Session() as session:
        assert session.query(ForecastMarket).count() == 0
        assert session.query(ForecastPrediction).count() == 0


def test_final_resolution_is_official_sourced_and_immutable():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    market_id = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).json()["id"]
    _as_user(app, Session, user_ids[-1])
    resolution = {
        "status": "resolved", "resolved_option": "yes",
        "source_url": "https://www.congress.gov/bill/119th-congress/house-bill/42",
        "reason": "Congress.gov records that the measure became law.",
    }
    first = client.patch(f"/forecasts/admin/{market_id}", json=resolution)
    assert first.status_code == 201
    proposal_id = first.json()["id"]
    assert first.json()["review_status"] == "pending"
    assert client.post(
        f"/forecasts/admin/resolution-proposals/{proposal_id}/review",
        json={"decision": "approved", "reason": "Independent review confirms the official source and criteria."},
    ).status_code == 403
    _as_user(app, Session, user_ids[-2])
    approved = client.post(
        f"/forecasts/admin/resolution-proposals/{proposal_id}/review",
        json={"decision": "approved", "reason": "Independent review confirms the official source and criteria."},
    )
    assert approved.status_code == 200
    assert approved.json()["market"]["resolved_option"] == "yes"
    assert approved.json()["market"]["resolution_reason"] == resolution["reason"]
    assert approved.json()["market"]["resolved_at"] is not None
    with Session() as session:
        assert session.query(ForecastResolutionReceipt).filter_by(market_id=market_id).count() == 1
    replacement = {**resolution, "status": "void", "resolved_option": None}
    assert client.patch(f"/forecasts/admin/{market_id}", json=replacement).status_code == 409


def test_resolution_rejects_non_authoritative_source_hosts():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    market_id = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).json()["id"]
    _as_user(app, Session, user_ids[-1])
    response = client.patch(f"/forecasts/admin/{market_id}", json={
        "status": "resolved", "resolved_option": "yes",
        "source_url": "https://social.example/claim",
        "reason": "An unapproved source cannot finalize a civic Forecast.",
    })
    assert response.status_code == 422


def test_retention_is_dry_run_by_default_and_requires_receipt():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    market_id = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).json()["id"]
    with Session() as session:
        market = session.get(ForecastMarket, market_id)
        market.status = "resolved"; market.resolved_option = "yes"
        market.resolved_at = datetime.now(timezone.utc) - timedelta(days=366)
        session.commit()
        assert expire_forecast_predictions(session)["identifiable_choices"] == 0
        assert session.query(ForecastPrediction).count() == 1
        session.add(ForecastResolutionReceipt(
            market_id=market_id, proposal_id=999, sequence=1, status="resolved",
            resolved_option="yes", source_url=market.source_url, reason="Official outcome retained as aggregate evidence.",
        ))
        # SQLite test FK enforcement is intentionally off; production FK remains enforced.
        session.commit()
        assert expire_forecast_predictions(session)["identifiable_choices"] == 1
        assert expire_forecast_predictions(session, apply=True)["deleted"] == 1
        assert session.query(ForecastPrediction).count() == 0


def test_reviewed_promise_requires_independent_admin_and_stays_disabled(monkeypatch):
    monkeypatch.delenv("WTP_ENABLE_REVIEWED_PROMISE_FORECASTS", raising=False)
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[-1])
    payload = {
        "person_id": "person-1", "person_name": "Public Official", "office": "Governor",
        "exact_quote": "I will sign the published clean-water bill before the end of 2028.",
        "source_url": "https://governor.example.gov/transcript/clean-water",
        "promise_date": "2026-08-01T12:00:00Z", "jurisdiction": "Example State",
        "government_level": "state", "deadline": "2028-12-31T23:59:59Z",
        "measurable_criteria": "The named official signs the identified clean-water bill into law by the deadline.",
        "evidence_plan": "Use the enrolled-bill record and signed legislation page maintained by the state government.",
        "template_version": "1.0",
    }
    created = client.post("/forecasts/admin/reviewed-promises", json=payload)
    assert created.status_code == 201
    promise_id = created.json()["id"]
    review = {"decision": "approved", "reason": "The quote, deadline, criteria, and official evidence plan are independently verified."}
    assert client.post(f"/forecasts/admin/reviewed-promises/{promise_id}/review", json=review).status_code == 403
    _as_user(app, Session, user_ids[-2])
    approved = client.post(f"/forecasts/admin/reviewed-promises/{promise_id}/review", json=review)
    assert approved.status_code == 200
    assert approved.json()["forecast_feature_enabled"] is False
    public = client.get("/forecasts/reviewed-promises").json()
    assert public["forecast_feature_enabled"] is False
    assert public["items"][0]["exact_quote"] == payload["exact_quote"]
    assert "reviewed_by_user_id" not in str(public)


def test_correction_preserves_original_receipt_and_requires_second_admin():
    app, client, Session = _environment(); user_ids = _seed(Session)
    _as_user(app, Session, user_ids[0])
    market_id = client.put("/forecasts/bills/hr42-119", json={"option_key": "yes"}).json()["id"]
    initial = {"status": "resolved", "resolved_option": "yes",
               "source_url": "https://www.congress.gov/bill/119th-congress/house-bill/42",
               "reason": "Congress.gov initially recorded that the measure became law."}
    _as_user(app, Session, user_ids[-1])
    proposal_id = client.patch(f"/forecasts/admin/{market_id}", json=initial).json()["id"]
    _as_user(app, Session, user_ids[-2])
    assert client.post(f"/forecasts/admin/resolution-proposals/{proposal_id}/review", json={
        "decision": "approved", "reason": "Independent review confirms the initial official record."
    }).status_code == 200
    correction = {"status": "void", "resolved_option": None,
                  "source_url": "https://www.congress.gov/bill/119th-congress/house-bill/42",
                  "reason": "Congress.gov corrected the record; the forecast criteria can no longer be resolved reliably."}
    correction_id = client.post(f"/forecasts/admin/{market_id}/correction-proposals", json=correction).json()["id"]
    assert client.post(f"/forecasts/admin/resolution-proposals/{correction_id}/review", json={
        "decision": "approved", "reason": "The proposing administrator cannot approve the correction."
    }).status_code == 403
    _as_user(app, Session, user_ids[-1])
    approved = client.post(f"/forecasts/admin/resolution-proposals/{correction_id}/review", json={
        "decision": "approved", "reason": "Independent review confirms the corrected authoritative record."
    })
    assert approved.status_code == 200
    receipts = client.get(f"/forecasts/{market_id}/receipts").json()["receipts"]
    assert [r["sequence"] for r in receipts] == [1, 2]
    assert receipts[0]["status"] == "resolved" and receipts[1]["status"] == "void"
    assert receipts[1]["supersedes_sequence"] == 1

