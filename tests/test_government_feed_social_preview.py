from datetime import datetime, timezone
from urllib.parse import quote
import pytest

from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event
from routers.government_feed import _system_event_share_svg


@pytest.mark.parametrize(("name", "mark", "host", "version"), [
    ("WeThePeople", "WTP", "wethepeople.place", 3),
    ("PoliticsGram", "PG", "politicsgram.com", 4),
])
def test_system_update_permalink_serves_exact_event_and_social_metadata(client, db_session, monkeypatch, name, mark, host, version):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", name)
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_MARK", mark)
    monkeypatch.setattr("routers.government_feed.PUBLIC_WEB_ORIGIN", f"https://{host}")
    monkeypatch.setattr("routers.government_feed.PUBLIC_API_ORIGIN", f"https://api.{host}")
    event_id = f"enforcement:{'a' * 64}"
    occurred_at = datetime(2026, 12, 22, 10, 30, tzinfo=timezone.utc)
    publish_system_event(db_session, SystemEventDraft(
        event_key=event_id,
        event_type="enforcement_action",
        source_type="enforcement",
        source_record_id="social-preview-record",
        source_label="Department of Justice",
        source_url="https://www.justice.gov/example-record",
        occurred_at=occurred_at,
        payload={
            "label": "Official enforcement action",
            "headline": "General <Atomics> & Co. enters a public consent decree",
            "summary": "The official source reports a proposed consent decree and a public comment period.",
            "influence_entity_name": "General Atomics",
            "influence_path": "/defense/general-atomics",
            "influence_agency": "DOJ",
            "issue": {"slug": "wars", "title": "Wars"},
        },
    ))
    db_session.commit()

    try:
        encoded_id = quote(event_id, safe="")
        detail = client.get(f"/feed/government/{encoded_id}")
        assert detail.status_code == 200
        assert detail.json()["id"] == event_id
        assert detail.json()["headline"] == "General <Atomics> & Co. enters a public consent decree"

        preview = client.get(f"/feed/government/{encoded_id}/preview")
        assert preview.status_code == 200
        assert 'property="og:type" content="article"' in preview.text
        assert 'property="og:title" content="General &lt;Atomics&gt; &amp; Co. enters a public consent decree"' in preview.text
        assert f'property="og:site_name" content="{name}"' in preview.text
        assert f"https://api.{host}/feed/government/{encoded_id}/image.png" in preview.text
        assert f"&amp;card={version}" in preview.text
        assert f"https://{host}/?system={encoded_id}" in preview.text
        assert "window.location.replace" in preview.text
        assert "Department of Justice" in preview.text

        image = client.get(f"/feed/government/{encoded_id}/image.png")
        assert image.status_code == 200
        assert image.headers["content-type"] in {"image/png", "image/svg+xml"}
        assert len(image.content) > 1_000
        artwork = _system_event_share_svg(detail.json())
        for label in (name, mark, host):
            assert f">{label}</text>" in artwork
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_id).delete()
        db_session.commit()


def test_system_update_permalink_rejects_unpublished_or_invalid_events(client, db_session):
    event_id = f"enforcement:{'b' * 64}"
    row = publish_system_event(db_session, SystemEventDraft(
        event_key=event_id,
        event_type="enforcement_action",
        source_type="enforcement",
        source_record_id="hidden-social-preview-record",
        source_label="Official source",
        source_url="https://example.gov/hidden-record",
        occurred_at=datetime(2026, 12, 22, tzinfo=timezone.utc),
        payload={"headline": "Hidden event", "summary": "Not public."},
    ))
    row.publish_state = "suppressed"
    db_session.commit()

    try:
        encoded_id = quote(event_id, safe="")
        assert client.get(f"/feed/government/{encoded_id}").status_code == 404
        assert client.get(f"/feed/government/{encoded_id}/preview").status_code == 404
        assert client.get("/feed/government/not-a-valid-event/preview").status_code == 404
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_id).delete()
        db_session.commit()


def test_default_social_image_uses_current_generated_branding(client):
    image = client.get("/og/default.png")
    assert image.status_code == 200
    assert image.headers["content-type"] in {"image/png", "image/svg+xml"}
    assert len(image.content) > 1_000


def test_legislation_share_poster_uses_bill_number_and_status_instead_of_a_paragraph():
    svg = _system_event_share_svg({
        "event_type": "bill_action",
        "label": "Passed Congress",
        "headline": "S. 3923: Weather <Research> & Forecasting",
        "summary": "Reauthorizes federal weather forecasting programs through FY2031.",
        "bill_display": "S. 3923",
        "bill_title": "Weather Research and Forecasting Innovation Reauthorization Act of 2026",
        "source_label": "Congress.gov & public record",
        "issue": {"title": "Environment & Climate"},
    })

    assert "S. 3923" in svg
    assert "PASSED CONGRESS" in svg
    assert "Weather Research and Forecasting Innovation" in svg
    assert "Reauthorizes federal weather forecasting" not in svg
    assert "Environment &amp; Climate" in svg
    assert "Congress.gov &amp; public record" in svg
    assert "<Research>" not in svg


def test_lobbying_share_poster_makes_amount_and_quarter_the_focal_point():
    svg = _system_event_share_svg({
        "event_type": "lobbying_filing",
        "label": "Lobbying disclosure",
        "headline": "S&amp;P Global reported lobbying activity",
        "summary": "This deliberately long paragraph must not be printed inside the image.",
        "influence_entity_name": "S&P Global Inc.",
        "influence_amount": 2_380_000,
        "influence_period": "1st Quarter (Jan 1 - Mar 31) 2026",
        "source_label": "LDA filing",
        "issue": {"title": "Economy"},
    })

    assert "$2.38M" in svg
    assert "FEDERAL LOBBYING" in svg
    assert "Q1 2026" in svg
    assert "S&amp;P Global Inc." in svg
    assert "deliberately long paragraph" not in svg


def test_contract_enforcement_and_trade_share_posters_use_their_key_facts():
    contract = _system_event_share_svg({
        "event_type": "government_contract_award", "label": "Federal contract award",
        "influence_entity_name": "Example Industries", "influence_amount": 30_000_000,
        "influence_agency": "Department of Energy", "influence_period": "2026-12-20",
    })
    enforcement = _system_event_share_svg({
        "event_type": "enforcement_action", "label": "Official enforcement action",
        "influence_entity_name": "Example Corp", "influence_amount": 10_000_000,
        "influence_agency": "DOJ", "influence_period": "2026-11-30",
    })
    trades = _system_event_share_svg({
        "event_type": "congressional_trade_batch", "label": "Congressional trade disclosure",
        "influence_entity_name": "Representative Example", "influence_record_count": 4,
        "influence_period": "2026-12-18",
    })

    assert "$30M" in contract and "FEDERAL AWARD" in contract and "Department of Energy" in contract
    assert "$10M" in enforcement and "PENALTY / ENFORCEMENT" in enforcement and "DOJ" in enforcement
    assert ">4<" in trades and "STOCK TRANSACTIONS DISCLOSED" in trades and "DEC 18, 2026" in trades
