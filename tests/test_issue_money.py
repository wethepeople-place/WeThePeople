import json
from datetime import datetime, timezone
from unittest.mock import patch

from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH, load_fixture
from services.issue_money import MONEY_RULES, agenda_money_series, clear_issue_money_cache, money_rule_for_slug
from routers.issues import get_issue_money
from tests.test_housing_rent_api import _client


def _treasury_rows(_year):
    return [
        {
            "classification_desc": rule.function_name,
            "current_fytd_rcpt_outly_amt": "125000000000.0",
        }
        for rule in {item.function_name: item for item in MONEY_RULES.values()}.values()
    ]


def test_every_agenda_topic_has_a_sourced_federal_money_series():
    payload = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    topic_slugs = {item["slug"] for item in payload["items"]} | {"hemp-cannabis"}
    assert topic_slugs == {"immigration", *MONEY_RULES}

    clear_issue_money_cache()
    clock = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with patch("services.issue_money.get_outlays_by_function", side_effect=_treasury_rows):
        for slug in topic_slugs:
            series = agenda_money_series(slug, now=clock)
            assert series is not None
            assert series["unit"] == "$ billions"
            assert len(series["observations"]) == 5
            assert series["source"]["url"].startswith("https://")
            assert all(row["source"] == series["source"] for row in series["observations"])


def test_issue_money_endpoint_returns_the_shared_series_contract():
    _, Session = _client()
    payload = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    with Session() as session:
        load_fixture(payload, session)

    mock_series = {
        "key": "treasury-mts-economy-outlays",
        "title": "Commerce and housing credit outlays",
        "unit": "$ billions",
        "geography": {"type": "country", "id": "US"},
        "source": {"url": "https://fiscaldata.treasury.gov/", "publisher": "U.S. Treasury", "retrieved_at": "2026-12-01T00:00:00Z"},
        "context_note": "Federal-dollar context.",
        "observations": [],
    }
    with Session() as session, patch("routers.issues.agenda_money_series", return_value=mock_series):
        response = get_issue_money("economy", db=session)
    assert response["series"]["key"] == "treasury-mts-economy-outlays"


def test_new_agendas_receive_a_deterministic_closest_treasury_function():
    assert money_rule_for_slug("food-quality").function_name == "Agriculture"
    assert money_rule_for_slug("quality-of-life").function_name == "Income Security"
    assert money_rule_for_slug("new-community-topic").function_name == "General Government"

    clear_issue_money_cache()
    clock = datetime(2026, 12, 1, tzinfo=timezone.utc)
    with patch("services.issue_money.get_outlays_by_function", side_effect=_treasury_rows):
        assert agenda_money_series("food-quality", now=clock) is not None
        assert agenda_money_series("quality-of-life", now=clock) is not None
