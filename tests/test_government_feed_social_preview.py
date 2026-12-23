from datetime import datetime, timezone
from urllib.parse import quote

from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event
from routers.government_feed import _system_event_share_svg


def test_system_update_permalink_serves_exact_event_and_social_metadata(client, db_session):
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
        assert f"https://api.wethepeople.place/feed/government/{encoded_id}/image.png" in preview.text
        assert "&amp;card=2" in preview.text
        assert f"https://wethepeople.place/?system={encoded_id}" in preview.text
        assert "window.location.replace" in preview.text
        assert "Department of Justice" in preview.text

        image = client.get(f"/feed/government/{encoded_id}/image.png")
        assert image.status_code == 200
        assert image.headers["content-type"] in {"image/png", "image/svg+xml"}
        assert len(image.content) > 1_000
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


def test_system_update_share_card_includes_context_and_escapes_source_data():
    svg = _system_event_share_svg({
        "label": "Passed Congress",
        "headline": "S. 3923: Weather <Research> & Forecasting",
        "summary": "Reauthorizes federal weather forecasting programs through FY2031.",
        "bill_current_status": "Passed both chambers",
        "source_label": "Congress.gov & public record",
        "money_entity_name": "United States Congress",
        "issue": {"title": "Environment & Climate"},
    })

    assert "AT A GLANCE" in svg
    assert "Passed both chambers" in svg
    assert "Reauthorizes federal weather forecasting" in svg
    assert "View the public record" in svg
    assert "Environment &amp; Climate" in svg
    assert "Congress.gov &amp; public record" in svg
    assert "<Research>" not in svg
