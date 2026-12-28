from datetime import datetime, timezone
from typing import get_args
from urllib.parse import quote
from xml.etree import ElementTree

import pytest

from models.social_models import SystemEvent
from routers import government_feed as feed
from services.system_events import SystemEventDraft, publish_system_event


@pytest.fixture(autouse=True)
def politicsgram(monkeypatch):
    monkeypatch.setattr(feed, "PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr(feed, "PUBLIC_APP_MARK", "PG")
    monkeypatch.setattr(feed, "PUBLIC_WEB_ORIGIN", "https://politicsgram.com")
    monkeypatch.setattr(feed, "_svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))


@pytest.mark.parametrize("kind", get_args(feed.GovernmentFeedEvent.model_fields["event_type"].annotation))
def test_every_event_type_has_branded_artwork_even_for_sparse_records(kind):
    svg = feed._system_event_share_svg(dict(
        event_type=kind, headline="A & B <example>", summary="A public update",
        occurred_at="2026-12-10", source_label="House & Senate",
    ))
    root = ElementTree.fromstring(svg)
    assert (root.get("width"), root.get("height")) == ("1200", "630")
    assert "PoliticsGram" in svg and "Visit politicsgram.com" in svg
    assert "#F9F6EF" in svg or "#F8F6F0" in svg
    assert "linearGradient" not in svg and "<example>" not in svg


def test_bill_status_clears_the_action_line():
    root = ElementTree.fromstring(feed._system_event_share_svg(dict(
        event_type="bill_introduced", bill_display="H.R. 11619", bill_title="PAID Act",
        bill_current_status="Introduced", summary="Referred to the House Committee on Financial Services.",
    )))
    badge = root.find(".//{*}rect[@fill='#EBD793']")
    action = next(t for t in root.findall(".//{*}text") if "Financial Services" in (t.text or ""))
    assert int(badge.get("y")) + int(badge.get("height")) < int(action.get("y")) - int(action.get("font-size"))


@pytest.mark.parametrize("key,kind,fields,expected", [
    ("sanction:finance:sample:" + "a" * 64, "sanctions_match",
     dict(sanction_record_name="Example", sanction_authority="OFAC", sanction_status="Name match"),
     "cannot confirm identity"),
    ("reg-comment:" + "b" * 64, "regulatory_comment",
     dict(influence_agency="EPA", influence_records=[dict(docket_id="EPA-123", title="Water quality")]),
     "EPA-123"),
    ("forecast-result:" + "c" * 24 + ":" + "d" * 12, "forecast_resolved",
     dict(forecast_status="void", forecast_resolved_option="Yes"), "No result"),
    ("forecast-result:" + "c" * 24 + ":" + "e" * 12, "forecast_resolved",
     dict(forecast_status="resolved", forecast_resolved_option="Option A"), "Option A"),
    ("forecast-move:" + "a" * 24 + ":" + "d" * 16, "forecast_movement",
     dict(forecast_options=[dict(label="No", probability_before=.6, probability_after=.45),
                            dict(label="Yes", probability_before=.4, probability_after=.55)]), "55%"),
    ("external-forecast:" + "a" * 24, "forecast_opened",
     dict(forecast_options=[dict(label="Yes", probability=.625), dict(label="No", probability=.375)]), "62.5%"),
    ("petition:222:petition_updated", "petition_updated",
     dict(petition_signature_count=0, petition_signature_goal=1000), "1,000"),
    ("petition:222:petition_milestone:50", "petition_milestone",
     dict(petition_signature_count=501, petition_signature_goal=1000), "501"),
    ("closed-loop:" + "a" * 64, "closed_influence_loop",
     dict(influence_record_count=3, accountability_entity_name="Acme"), "does not establish wrongdoing"),
    ("complaint-spike:" + "b" * 64, "consumer_complaint_spike",
     dict(current_count=19, product="Auto loan", spike_ratio=999), "Auto loan"),
    ("bill-action:100", "bill_vetoed", dict(bill_display="H.R. 42"), "Vetoed"),
    ("member-vote:101", "member_vote", dict(vote_position="Yea"), "Yea"),
    ("donation:" + "c" * 64, "political_donation", dict(money_amount=1234.56), "$1,234.56"),
    ("promise-status:" + "e" * 24 + ":" + "f" * 12, "promise_status_changed",
     dict(promise_status="in_progress", promise_previous_status="pending"), "In progress"),
    ("promise-evidence:" + "e" * 24 + ":" + "a" * 24, "promise_evidence_added",
     dict(promise_evidence_title="New legislation"), "New legislation"),
    ("promise-batch:" + "e" * 24 + ":20261210", "promise_created",
     dict(promise_count=2, promise_items=[dict(title="Improve transit")]), "Improve transit"),
    ("roll-call:119:2:house:354", "roll_call_vote",
     dict(vote_chamber="house", vote_roll_number=354, vote_result="Passed",
          vote_yea_count=213, vote_nay_count=208, vote_not_voting_count=11), "imminent attack"),
])
def test_category_preview_matches_artwork(client, db_session, key, kind, fields, expected):
    is_vote = kind == "roll_call_vote"
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type=kind, source_type=kind, source_record_id=key.split(":", 1)[1],
        source_label="Public record", source_url="https://example.org/record",
        bill_id="hconres126-119" if is_vote else None,
        occurred_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        payload=dict(headline="Public record", summary="Source summary", **fields),
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        ElementTree.fromstring(svg)
        assert expected in preview and expected in svg
        assert "999 times" not in preview and "999 times" not in svg
        if is_vote:
            assert "card=39" in preview and "213–208" in preview
            assert svg.count("<circle ") == 432 and svg.count('stroke="#525866"') == 11
            assert "House backs limits on U.S. military action against Iran" in svg
        else:
            assert "card=40" in preview
        if kind.startswith("petition_"):
            assert 'window.location.replace("https://politicsgram.com/act/petitions/222")' in preview
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
