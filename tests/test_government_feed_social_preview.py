from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import quote
import pytest

from models.database import Bill
from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event
from routers.government_feed import _system_event_share_svg


@pytest.mark.parametrize(("name", "mark", "host", "version"), [
    ("WeThePeople", "WTP", "wethepeople.place", 3),
    ("PoliticsGram", "PG", "politicsgram.com", 9),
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
        for label in (name, mark, f"Visit {host} →" if name == "PoliticsGram" else host):
            assert f">{label}</text>" in artwork
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_id).delete()
        db_session.commit()


def test_system_update_permalink_rejects_unpublished_or_invalid_events(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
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
        assert client.get(f"/feed/government/{encoded_id}/instagram.jpg").status_code == 404
        assert client.get("/feed/government/not-a-valid-event/instagram.jpg").status_code == 404
        assert client.get("/feed/government/not-a-valid-event/preview").status_code == 404
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_id).delete()
        db_session.commit()


def test_default_social_image_uses_current_generated_branding(client):
    image = client.get("/og/default.png")
    assert image.status_code == 200
    assert image.headers["content-type"] in {"image/png", "image/svg+xml"}
    assert len(image.content) > 1_000


def test_instagram_preserves_published_senate_317_artwork(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    key = "roll-call:119:2:senate:317"
    path = "/feed/government/" + quote(key, safe="") + "/instagram.jpg"
    assert client.get(path).status_code == 404
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="roll_call_vote", source_type="roll_call_vote",
        source_record_id="119:2:senate:317", source_label="Official roll call",
        source_url="https://www.senate.gov/", occurred_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        payload=dict(vote_chamber="senate", vote_roll_number=317, bill_display="H.R. 11270"),
    ))
    db_session.commit()
    try:
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        assert sha256(response.content).hexdigest() == "70fb0720fe7e08cab48a29970edb26b28e0f030a78dcb195ae8245a842338381"
        tiktok = path.replace("instagram.jpg", "tiktok.jpg")
        assert sha256(client.get(tiktok).content).hexdigest() == "152038188d24db69f0fd60d0b1708cc1687e5561a8b5723e99a4785d6bd7886c"
        assert client.get(tiktok.replace("317", "316")).status_code == 404
        x_path = path.replace("instagram.jpg", "x.png")
        assert sha256(client.get(x_path).content).hexdigest() == "7e8d6366454ad426b93e862ff845d09abc99a9e7bde881770c9c0915d79d58e1"
        assert client.get(x_path.replace("317", "316")).status_code == 404
        assert client.get(path.replace("317", "316")).status_code == 404
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert client.get(tiktok).status_code == 404
        assert client.get(x_path).status_code == 404
        assert client.get(path).status_code == 404
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_roll_call_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    vote = dict(vote_chamber="senate", vote_roll_number=317, vote_question="On Passage of the Bill",
                vote_result="Bill Passed", vote_yea_count=88, vote_nay_count=9, vote_not_voting_count=3,
                vote_present_count=0, bill_display="H.R. 11270", issue={"title": "Food Costs & Food Security"})
    key = "roll-call:119:2:senate:317"
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="roll_call_vote", source_type="roll_call_vote",
        source_record_id="119:2:senate:317", source_label="Official roll call",
        source_url="https://www.senate.gov/", occurred_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        payload=vote,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        assert "&amp;card=6" in client.get(path + "/preview").text
        image = client.get(path + "/image.png").text
        assert image.count("<circle ") == 100
        assert "Senate passes H.R. 11270, 88–9" in image
        assert "Food Costs &amp; Food Security" in image
        assert "Roll call 317 · December 18, 2026" in image
        assert "See how your senators voted" in image
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    vote.update(event_type="roll_call_vote", bill_id="hr11270-119", bill_summary="Programs through FY2031 and SNAP")
    assert "Senate passes the farm bill, 88–9" in _system_event_share_svg(vote)
    vote.update(vote_question="On a motion", vote_result="Failed", vote_chamber="house",
                vote_present_count=1, vote_yea_count=120, vote_nay_count=311)
    svg = _system_event_share_svg(vote)
    assert svg.count("<circle ") == 435
    assert "Present" in svg and "On a motion" in svg and "farm bill" not in svg
    assert "See how your representative voted" in svg
    vote["vote_nay_count"] = None
    assert "120–" not in _system_event_share_svg(vote)


def test_house_override_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    vote = dict(vote_chamber="house", vote_roll_number=379, vote_result="Passed",
                vote_yea_count=415, vote_nay_count=5, vote_not_voting_count=12,
                bill_display="H.R. 185", vote_question="Passage, Objections of the President To The Contrary Notwithstanding")
    key = "roll-call:119:2:house:379"
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="roll_call_vote", source_type="roll_call_vote",
        source_record_id="119:2:house:379", source_label="Official roll call",
        source_url="https://clerk.house.gov/Votes/2026379", bill_id="hr185-119",
        occurred_at=datetime(2026, 12, 17, tzinfo=timezone.utc), payload=vote,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=37" in preview and "415–5 · 12 not voting" in preview
        for content in (preview, svg):
            assert "House votes to override veto of Epstein files bill" in content
            assert "98–1" in content and "became law that day." in content
        assert "Veto override" in svg and "Roll call 379 · December 17, 2026" in svg
        assert svg.count("<circle ") == 432 and svg.count('stroke="#525866"') == 12
        vote.update(id=key, event_type="roll_call_vote", bill_id="hr185-119")
        for change in (dict(id="roll-call:119:2:house:378"), dict(vote_result="Failed"),
                       dict(bill_id="hr186-119"), dict(vote_yea_count=414)):
            assert "became law" not in _system_event_share_svg({**vote, **change})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=37" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_college_sports_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "roll-call:119:2:house:364"
    vote = dict(vote_chamber="house", vote_roll_number=364, vote_question="On Passage",
                vote_result="Passed", vote_yea_count=218, vote_nay_count=205,
                vote_not_voting_count=9, bill_display="S. 4668")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="roll_call_vote", source_type="roll_call_vote",
        source_record_id="119:2:house:364", source_label="Official roll call",
        source_url="https://clerk.house.gov/Votes/2026364", bill_id="s4668-119",
        occurred_at=datetime(2026, 12, 15, tzinfo=timezone.utc), payload=vote,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=38" in preview and "218–205 · 9 not voting" in preview
        for content in (preview, svg):
            assert "House passes Protect College Sports Act" in content
            assert "contract buyout" in content and "average annual base salary." in content
        assert "Roll call 364 · December 15, 2026" in svg and "What would change for coaches?" in svg
        assert svg.count("<circle ") == 432 and svg.count('stroke="#525866"') == 9
        vote.update(id=key, event_type="roll_call_vote", bill_id="s4668-119")
        for change in (dict(id="roll-call:119:2:house:365"), dict(vote_present_count=1),
                       dict(bill_id="s4669-119"), dict(vote_nay_count=204)):
            assert "contract buyout" not in _system_event_share_svg({**vote, **change})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=38" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_legislation_share_poster_uses_approved_explainer_layout(monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_MARK", "PG")
    monkeypatch.setattr("routers.government_feed.PUBLIC_WEB_ORIGIN", "https://politicsgram.com")
    svg = _system_event_share_svg({
        "event_type": "bill_committee",
        "label": "Committee action",
        "headline": "S. 5814: Housing for Homeless Students Act of 2026",
        "summary": "Read twice and referred to the Committee on Finance.",
        "bill_display": "S. 5814",
        "bill_title": "Housing for Homeless Students Act of 2026",
        "bill_summary": (
            "Expand eligibility for low-income tax-credit housing.\n"
            "Include certain full-time students experiencing homelessness.\n"
            "Include certain full-time students who are veterans.\n"
            "Apply the changes to earlier eligibility determinations."
        ),
        "bill_current_status": "In committee",
        "bill_latest_action": "Read twice and referred to the Committee on Finance.",
        "source_label": "Congress.gov",
        "issue": {"title": "Poverty, Hunger & Homelessness"},
    })

    assert "S. 5814" in svg
    assert "Housing for Homeless Students Act of 2026" in svg
    assert "Poverty, Hunger &amp; Homelessness" in svg
    assert "What happened" in svg
    assert "The Senate sent the bill to its Finance Committee." in svg
    assert "In committee" in svg
    assert "What this bill would do" in svg
    assert "Expand eligibility for low-income tax-credit housing." in svg
    assert "Include certain full-time students experiencing homelessness." in svg
    assert "Include certain full-time students who are veterans." in svg
    assert "Apply the changes to earlier eligibility determinations." not in svg
    assert "Source: Congress.gov" in svg
    assert "ACT and make a difference" in svg
    assert "Visit politicsgram.com" in svg


def test_legislation_share_poster_wraps_a_long_real_title_without_losing_sections(monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    svg = _system_event_share_svg({
        "event_type": "bill_introduced",
        "bill_display": "H.R. 9999",
        "bill_title": "Weather Research and Forecasting Innovation Reauthorization Act of 2026",
        "bill_summary": "Reauthorizes federal weather forecasting programs through FY2031.",
        "bill_current_status": "Introduced",
        "summary": "Introduced in the House and referred for committee review.",
        "source_label": "Congress.gov",
        "issue": {"title": "Environment & Climate"},
    })

    assert "Weather Research and Forecasting" in svg
    assert "Innovation" in svg
    assert "Reauthorization Act of 2026" in svg
    assert "What happened" in svg
    assert "What this bill would do" in svg
    assert "Source: Congress.gov" in svg


def test_legislation_image_hydrates_verified_bill_summary_and_status(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    bill = Bill(
        bill_id="s5814-119",
        congress=119,
        bill_type="s",
        bill_number=5814,
        title="Housing for Homeless Students Act of 2026",
        status_bucket="in_committee",
        latest_action_text="Read twice and referred to the Committee on Finance.",
        summary_text=(
            "Expand eligibility for low-income tax-credit housing.\n"
            "Include certain full-time students experiencing homelessness.\n"
            "Include certain full-time students who are veterans."
        ),
    )
    db_session.add(bill)
    event_id = f"bill-action:{'c' * 64}"
    publish_system_event(db_session, SystemEventDraft(
        event_key=event_id,
        event_type="bill_committee",
        source_type="bill_action",
        source_record_id=event_id.partition(":")[2],
        source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/senate-bill/5814",
        occurred_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
        bill_id=bill.bill_id,
        payload={
            "label": "Committee action",
            "headline": "S. 5814: Housing for Homeless Students Act of 2026",
            "summary": "Read twice and referred to the Committee on Finance.",
            "bill_display": "S. 5814",
            "bill_title": bill.title,
            "issue": {"slug": "poverty-hunger-homelessness", "title": "Poverty, Hunger & Homelessness"},
        },
    ))
    db_session.commit()
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))

    try:
        image = client.get(f"/feed/government/{quote(event_id, safe='')}/image.png")
        artwork = image.text
        assert image.status_code == 200
        assert "The Senate sent the bill to its Finance Committee." in artwork
        assert "In committee" in artwork
        assert "Include certain full-time students experiencing homelessness." in artwork
    finally:
        db_session.query(SystemEvent).filter_by(event_key=event_id).delete()
        db_session.query(Bill).filter_by(bill_id=bill.bill_id).delete()
        db_session.commit()


def test_politicsgram_lobbying_card_uses_filing_client(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "lobbying:" + "c" * 64
    record = {"client": "A & B", "amount": 1320000, "issues": "Trade & tariffs"}
    payload = {"headline": "Wrong company", "influence_entity_name": "Wrong company",
               "influence_records": [record], "influence_period": "1st Quarter (Jan 1 - Mar 31) 2026"}
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="lobbying_filing", source_type="lda_filing",
        source_record_id="lobbying-preview", source_label="LDA filing", source_url="https://lda.gov/",
        occurred_at=datetime(2026, 4, 1, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=7" in preview
        svg = client.get(path + "/image.png").text
        for content in (preview, svg):
            assert "A &amp; B" in content and "Wrong company" not in content
            assert "$1,320,000" in content and "Trade &amp; tariffs" in content
        assert "January 1 – March 31, 2026" in svg
        assert "Reported lobbying amount" in svg
        assert "Explore the full disclosure" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    record["client"] = "CARDINAL HEALTH INC"
    payload.update(event_type="lobbying_filing", influence_entity_name="Cardinal Health Inc.",
                   source_url="https://lda.gov/api/v1/filings/fcd997b2-493a-4b22-9807-e550ba7f743a/")
    svg = _system_event_share_svg(payload)
    assert "Cardinal Health reports federal lobbying" in svg
    assert "Reported lobbying expenses" in svg and "cancer treatments" in svg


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


def test_contract_award_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "contract:" + "d" * 64
    record = dict(award_id="N5523626F8064", agency="Department of Defense",
                  description="460C AWARD URGENT DRY DOCK REPAIRS FOR USS OAKLAND",
                  start_date="2026-07-21", end_date="2026-11-27")
    payload = dict(influence_records=[record], influence_amount=10815844.47, influence_entity_name="Austal USA LLC")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="government_contract_award", source_type="usaspending_award",
        source_record_id="N5523626F8064", source_label="USAspending.gov", source_url="https://www.usaspending.gov/",
        occurred_at=datetime(2026, 7, 21, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=8" in preview
        svg = client.get(path + "/image.png").text
        for content in (preview, svg):
            assert "Austal USA to repair USS Oakland" in content
            assert "$10,815,844" in content and "Urgent dry dock repairs" in content
            assert "July 21 – November 27, 2026" in content
        assert "N5523626F8064" in svg and "Explore the contract details" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="government_contract_award", influence_entity_name="A & B")
    record.update(award_id="ABC", description="Tools & equipment", start_date=None, end_date=None)
    svg = _system_event_share_svg(payload)
    assert "Tools &amp; equipment" in svg and "See award record" in svg and "A &amp; B" in svg
    payload["influence_records"].append({"amount": 123})
    svg = _system_event_share_svg(payload)
    assert "2 records / modifications" in svg and "$10,815,844" in svg


def test_create_ai_referral_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:309c32e64b0608bca7f222998573c3b3a0fd1ae13389fb9adfcb873f0d15a063"
    payload = dict(bill_id="hr2385-119", bill_display="H.R. 2385", headline="H.R. 2385: CREATE AI Act of 2026",
                   bill_title="CREATE AI Act of 2026", summary="Referred to the Committee on Commerce, Science, and Transportation.")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_committee", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/2385",
        occurred_at=datetime(2026, 12, 15, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=36" in preview and "GovInfo · Senate referral" in svg and "NSF review" in svg
        for content in (preview, svg):
            assert "CREATE AI Act goes to Senate Commerce Committee" in content
            assert "H.R. 2385" in content and "Dec 15, 2026" in content and "Passed the House" in content
            assert "Pilot must first be judged successful" in content and "software and learning materials." in content
        sample = dict(payload, id=key, event_type="bill_committee")
        for change in (dict(bill_id="hr2385-118"), dict(event_type="bill_introduced"), dict(id="bill-action:1")):
            assert "NSF review" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=36" not in client.get(path + "/preview").text
        assert "NSF review" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_ground_stop_introduction_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:da2bcb625e2611a3dd7d429971e39777759d5ac6825fb52eba347e49322b1a48"
    payload = dict(bill_id="hr11617-119", bill_display="H.R. 11617", headline="H.R. 11617 introduced",
                   bill_title="Mandatory Groundstop Transparency Act", summary="Introduced in House",
                   bill_latest_action="Referred to the House Committee on Transportation and Infrastructure.")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_introduced", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/11617",
        occurred_at=datetime(2026, 12, 24, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=35" in preview and "within 7 days after a nationwide ground stop lasting at least 2 hours" in preview
        assert "Minimum nationwide ground stop" in svg and "Briefing deadline after the stop ends" in svg
        for content in (preview, svg):
            assert "House bill would require FAA ground stop briefings" in content
            assert "H.R. 11617" in content and "Dec 24, 2026" in content
            assert "2 hours" in content and "7 days" in content and "Weather-related stops would be excluded." in content
        sample = dict(payload, id=key, event_type="bill_introduced")
        for change in (dict(bill_id="hr11617-118"), dict(event_type="bill_committee"), dict(id="bill-action:1")):
            assert "Minimum nationwide ground stop" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=35" not in client.get(path + "/preview").text
        assert "Minimum nationwide ground stop" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_senate_rx_passage_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:e2aff9e7a1b74985ad1f983f444841ef443fcad09f21293dde18b4a212ac3fe0"
    payload = dict(bill_id="s527-119", bill_display="S. 527", headline="S. 527 passed the Senate",
                   bill_title="Prescription Pricing for the People Act of 2025",
                   summary="Passed Senate without amendment by Unanimous Consent.",
                   bill_latest_action="Held at the desk.", bill_latest_action_date="2026-12-21")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_passed_senate", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/senate-bill/527",
        occurred_at=datetime(2026, 12, 18, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=34" in preview and "Unanimous consent · 119th Congress" in svg
        assert "Interim report after enactment" in svg and "Full report after enactment" in svg
        for content in (preview, svg):
            assert "Senate passes bill to study prescription drug prices" in content
            assert "S. 527" in content and "Dec 18, 2026" in content and "Held at the desk" not in content
            assert "180 days" in content and "1 year" in content and "higher-priced drugs in coverage plans." in content
        sample = dict(payload, id=key, event_type="bill_passed_senate")
        for change in (dict(bill_id="s527-118"), dict(event_type="bill_passed_house"), dict(id="bill-action:1")):
            assert "180 days" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=34" not in client.get(path + "/preview").text
        assert "180 days" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_house_farm_bill_preview_keeps_house_tally(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:fcede5593c66aadeb4cfddbd74f55b96d34ac0f9432d880d8403afe5df583011"
    payload = dict(bill_id="hr11270-119", bill_display="H.R. 11270", headline="House passes farm bill",
                   bill_title="Farm, Food, and National Security Act of 2026",
                   summary="Passed by the Yeas and Nays: 376 - 43 (Roll no. 355).",
                   bill_latest_action="Presented to President.", bill_latest_action_date="2026-12-18")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_passed_house", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/11270",
        occurred_at=datetime(2026, 12, 11, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=33" in preview and "Sources: House Clerk and GovInfo" in svg
        assert "Roll call 355 · 119th Congress" in svg and "Passed the House" in svg
        for content in (preview, svg):
            assert "House passes farm bill with conservation grants" in content
            assert "H.R. 11270" in content and "Dec 11, 2026" in content and "Presented to President" not in content
            assert "376–43" in content and "12 did not vote" in content
            assert "2027 through 2031" in content and "wildlife habitat on farmland." in content
        sample = dict(payload, id=key, event_type="bill_passed_house")
        for change in (dict(bill_id="hr11270-118"), dict(event_type="bill_passed_senate"), dict(id="bill-action:1")):
            assert "376–43" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=33" not in client.get(path + "/preview").text
        assert "376–43" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_railcar_passage_preview_preserves_vote(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:fe416f5625da7f467436f15ebd71c383fad3de68a25ecf37aaeb5d6e81f0c676"
    payload = dict(bill_id="s71-119", bill_display="S. 71", headline="S. 71 passed Congress",
                   bill_title="Baby Changing on Board Act", summary="Passed House by voice vote.",
                   bill_latest_action="Presented to President.", bill_latest_action_date="2026-12-22")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_passed_congress", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/senate-bill/71",
        occurred_at=datetime(2026, 12, 21, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=32" in preview and "Congressional Record · H8117" in svg
        assert "House voice vote · 119th Congress" in svg and "Baby Changing on Board Act" in svg
        for content in (preview, svg):
            assert "Congress passes bill for baby changing tables on trains" in content
            assert "S. 71" in content and "Dec 21, 2026" in content and "Presented to President" not in content
            assert "At least one" in content and "restroom with a table per covered car" in content.lower()
            assert "Accessible public restrooms would need a table, too." in content
        sample = dict(payload, id=key, event_type="bill_passed_congress")
        for change in (dict(bill_id="s71-118"), dict(event_type="bill_sent_to_president"), dict(id="bill-action:1")):
            assert "per covered car" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=32" not in client.get(path + "/preview").text
        assert "per covered car" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_dental_bill_presentation_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:f445c2c987450e394c15a12697f70c4807dc7d97680b037b3bbb1d59e903a86c"
    payload = dict(bill_id="hr2001-119", bill_display="H.R. 2001", headline="H.R. 2001 sent to the President",
                   bill_title="Action for Dental Health Act", summary="Presented to President.")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_sent_to_president", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/2001",
        occurred_at=datetime(2026, 12, 23, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=31" in preview and "GovInfo · Enrolled bill" in svg
        assert "Action for Dental Health Act" in svg and "Sent to the president" in svg
        for content in (preview, svg):
            assert "Congress sends dental workforce bill to the president" in content
            assert "H.R. 2001" in content and "Dec 23, 2026" in content
            assert "$15 million" in content and "per year for fiscal years 2027–2031" in content.lower()
            assert "Congress approves funding separately." in content
        sample = dict(payload, id=key, event_type="bill_sent_to_president")
        for change in (dict(bill_id="hr2001-118"), dict(event_type="bill_enacted"), dict(id="bill-action:1")):
            assert "$15 million" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=31" not in client.get(path + "/preview").text
        assert "$15 million" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_battery_law_enactment_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "bill-action:1349183a9053ccc333d35752c6fa24dca021dd482bd8a481fbfd57136d16b7ac"
    payload = dict(bill_id="hr973-119", bill_display="H.R. 973", headline="H.R. 973 signed into law",
                   bill_title="Setting Consumer Standards for Lithium-Ion Batteries Act",
                   summary="Became Public Law No: 119-156.")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="bill_enacted", source_type="bill_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/973",
        occurred_at=datetime(2026, 12, 9, tzinfo=timezone.utc), payload=payload, bill_id=payload["bill_id"],
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=30" in preview and "Section 2 · 119th Congress" in svg
        for content in (preview, svg):
            assert "New law requires e-bike battery safety standards" in content
            assert "H.R. 973" in content and "Public Law 119-156" in content and "Dec 9, 2026" in content
            assert "180 days" in content and "Agency deadline after enactment" in content
            assert "three safety standards" in content and "e-bikes and e-scooters." in content
        sample = dict(payload, id=key, event_type="bill_enacted")
        for change in (dict(bill_id="hr973-118"), dict(event_type="bill_introduced"), dict(id="bill-action:1")):
            assert "180 days" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=30" not in client.get(path + "/preview").text
        assert "180 days" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_steil_sponsorship_share_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "member-action:7755e026461b2d89b31fbc5309cfcb10d5b321d26c18b77bf789fe8f77a5f3ac"
    payload = dict(bill_id="hr11142-119", bill_display="H.R. 11142", bill_title="Stop Insider Trading Act",
                   headline="Bryan Steil sponsored H.R. 11142",
                   person=dict(person_id="bryan_steil", display_name="Bryan Steil"))
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="member_sponsored", source_type="sponsorship_action",
        source_record_id=key.split(":")[1], source_label="Congress.gov",
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/11142",
        occurred_at=datetime(2026, 11, 24, tzinfo=timezone.utc), payload=payload,
        bill_id=payload["bill_id"], person_id="bryan_steil",
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=29" in preview and "Proposed notice before a covered sale" in svg
        assert "Nov 24, 2026" in svg and "GovInfo · Bill as introduced" in svg
        for content in (preview, svg):
            assert "Rep. Bryan Steil introduces stock trading bill" in content
            assert "H.R. 11142" in content and "7–14 days" in content
            assert "require public notice before sales." in content
        sample = dict(payload, id=key, event_type="member_sponsored")
        for change in (dict(bill_id="hr11143-119"), dict(person=None), dict(id="member-action:2")):
            assert "7–14 days" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=29" not in client.get(path + "/preview").text
        assert "7–14 days" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_murphy_pledge_evidence_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "promise-evidence:79234cf4cd2e77d5c6b5307c:5ae278cfec0bd64e982d75ab"
    source = ("https://murphy.house.gov/media/press-releases/"
              "murphy-legislation-improve-medicare-reimbursement-stability-passes-ways-and")
    payload = dict(promise_id=4281, promise_status="pending", headline="New evidence",
                   person=dict(person_id="gregory_f_murphy", display_name="Gregory F. Murphy"))
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="promise_evidence_added", source_type="promise_milestone",
        source_record_id=key.split(":", 1)[1], source_label="murphy.house.gov", source_url=source,
        occurred_at=datetime(2026, 12, 14, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=28" in preview and "Pledge rating at entry: Pending" in preview
        assert "Pledge rating when evidence was added" in svg and "May 21, 2026" in svg
        for content in (preview, svg):
            assert "Rep. Murphy pledges to push for Medicare pay reform" in content
            assert "H.R. 8163" in content and "Dec 14, 2026" in content
            assert "urge the full House to pass it." in content
        sample = dict(payload, id=key, event_type="promise_evidence_added", source_url=source)
        for change in (dict(promise_status="fulfilled"), dict(source_url=""), dict(person=None), dict(promise_id=1)):
            assert "Review the evidence" not in _system_event_share_svg(dict(sample, **change))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=28" not in client.get(path + "/preview").text
        assert "Review the evidence" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_nunn_pledge_batch_preview(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "promise-batch:c528f3bf89754c9224b87ceb:20261215"
    items = [dict(id=i, status="pending", source_url=f"https://nunn.house.gov/{i % 8}/")
             for i in range(5561, 5573)]
    payload = dict(promise_person_id="zachary_nunn", promise_count=12, promise_items=items, headline="New pledges")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="promise_created", source_type="representative_promise_batch",
        source_record_id=key, source_label="House", source_url=items[0]["source_url"],
        occurred_at=datetime(2026, 12, 15, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=27" in preview and "Explore the pledges" in svg
        for content in (preview, svg):
            assert "PoliticsGram adds 12 pledges by Rep. Zach Nunn" in content
            assert "8 sources" in content and "All marked pending at entry" in content
            assert "Medicare benefits." in content
        sample = dict(payload, id=key, event_type="promise_created")
        for change in (dict(status="fulfilled"), dict(id=5562), dict(source_url="https://nunn.house.gov/extra/")):
            altered = [dict(items[0], **change), *items[1:]]
            assert "Explore the pledges" not in _system_event_share_svg(dict(sample, promise_items=altered))
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=27" not in client.get(path + "/preview").text
        assert "Explore the pledges" not in _system_event_share_svg(sample)
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_forecast_movement_uses_yes_prices(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "forecast-move:f1e0919e064e22fb1f018ef3:99e941a2eca8aaf1"
    options = [dict(label="No", probability_before=.725, probability_after=.585),
               dict(label="Yes", probability_before=.275, probability_after=.415)]
    payload = dict(forecast_options=options, forecast_provider="polymarket", headline="No fell 14 percentage points",
                   forecast_question="Will Michael Flynn announce a presidential run before 2028?")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="forecast_movement", source_type="external_forecast_movement",
        source_record_id=key.split(":", 1)[1], source_label="Polymarket", source_url="https://polymarket.com/",
        occurred_at=datetime(2026, 12, 28, 0, 43, 40, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=26" in preview and "Announcement deadline · Dec 31, 2027 at 11:59 p.m. ET" in svg
        for content in (preview, svg):
            assert "Will Michael Flynn announce a 2028 run?" in content
            assert "27.5% → 41.5%" in content and "+14 percentage points" in content
            assert "Dec 28, 2026 · 00:43 UTC" in content and "brief dip." in content
        sample = dict(payload, id=key, event_type="forecast_movement", occurred_at="2026-12-28T01:43:40+01:00")
        for change in (dict(forecast_options=options[:1]), dict(forecast_options=options[:1] * 2),
                       dict(forecast_question="Other"), dict(occurred_at="bad"), dict(forecast_provider="other"),
                       dict(forecast_options=[options[0], dict(options[1], probability_before=.5)])):
            assert "brief dip" not in _system_event_share_svg({**sample, **change})
        for row in options:
            row["probability_before"], row["probability_after"] = row["probability_after"], row["probability_before"]
        decline = _system_event_share_svg(sample)
        assert "-14 percentage points" in decline and "brief dip" not in decline and "00:43 UTC" in decline
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=26" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_petition_launch_goal_and_destination(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed.PUBLIC_WEB_ORIGIN", "https://politicsgram.com")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "petition:1:petition_launched"
    payload = dict(headline="Immediately reverse the hemp ban", petition_id=1, petition_signature_count=1,
                   petition_signature_goal=5_000_000, petition_target_name="United States Congress",
                   petition_scope="federal", petition_status="open", petition_path="//example.com")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="petition_launched", source_type="community_petition",
        source_record_id="1", source_label="WeThePeople community petition",
        source_url="https://wethepeople.place/act/petitions/1",
        occurred_at=datetime(2026, 12, 17, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["petition_path"] == "/act/petitions/1"
        assert item["petition_signature_count"] == 1 and item["petition_signature_goal"] == 5_000_000
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert 'window.location.replace("https://politicsgram.com/act/petitions/1")' in preview
        assert "card=25" in preview and "Federal · Hemp &amp; Cannabis" in svg
        for content in (preview, svg):
            assert "Petition asks Congress to reverse hemp restrictions" in content
            assert "Signature goal" in content and "5 million" in content and "community support." in content
        assert "U.S. Congress" in svg and "Petition recipient" in svg
        for change in (dict(id="petition:2:petition_launched"), dict(petition_signature_goal=500),
                       dict(event_type="petition_milestone"), dict(petition_target_name="Governor")):
            assert "5 million" not in _system_event_share_svg({**item, **change})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=25" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_lawler_promise_status_share(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "promise-status:a87a8ccaf487281de23c95e1:2c754eaabf46"
    payload = dict(promise_id=58, promise_previous_status="pending", promise_status="in_progress",
                   person=dict(person_id="michael_lawler", display_name="Michael Lawler"),
                   promise_action_record=dict(supporting_actions=2, contradicting_actions=0, verdict="kept"))
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="promise_status_changed", source_type="representative_promise_status",
        source_record_id=key.split(":", 1)[1], source_label="Campaign",
        source_url="https://www.lawlerforcongress.com/issues/",
        occurred_at=datetime(2026, 12, 16, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=24" in preview and "2 bills" in svg and "119th Congress · NY-17" in svg
        for content in (svg, preview):
            assert "Mike Lawler’s gun policy pledge moves forward" in content
            assert "Previously rated pending" in content and "In progress" in content
            assert "H.R. 2577" in content and "H.R. 18" in content and "these bills." in content
            assert "Kept by actions" not in content
        sample = dict(payload, id=key, event_type="promise_status_changed")
        for change in (dict(id=key + "x"), dict(promise_status="fulfilled"), dict(promise_id=59),
                       dict(person=None), dict(promise_action_record=dict(supporting_actions=1))):
            assert "H.R. 2577" not in _system_event_share_svg({**sample, **change})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=24" not in client.get(path + "/preview").text
        assert "H.R. 2577" not in client.get(path + "/image.png").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_forecast_card_uses_saved_prices_and_market_rules(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "external-forecast:9cb7b758c68544bee1528ca6"
    options = [dict(key="no", label="No", probability=.75), dict(key="yes", label="Yes", probability=.25)]
    question = "Miguel Díaz-Canel out as leader of Cuba by January 31, 2027?"
    payload = dict(forecast_options=options, forecast_question=question, headline=question,
                   forecast_provider="polymarket", forecast_closes_at="2027-02-01T04:59:00+00:00")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="forecast_opened", source_type="external_forecast_market",
        source_record_id="polymarket:10015", source_label="Polymarket", source_url="https://polymarket.com/",
        occurred_at=datetime(2026, 12, 28, 9, 18, 5, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=23" in preview and "Jan 31, 2027 at 11:59 p.m. ET" in svg
        for content in (svg, preview):
            assert "25% Yes" in content and "75% No" in content
            assert "Dec 28, 2026 · 09:18 UTC" in content
            assert "Díaz-Canel out as Cuba’s president by Jan 31, 2027?" in content
            assert "announced resignation" in content and "time shown." in content
        sample = dict(payload, id=key, event_type="forecast_opened", occurred_at="2026-12-28T10:18:05+01:00")
        assert "09:18 UTC" in _system_event_share_svg(sample)
        for change in (dict(id="external-forecast:" + "a" * 24), dict(forecast_options=options[:1]),
                       dict(forecast_options=[options[0], options[0]]), dict(forecast_closes_at="2027-03-01"),
                       dict(forecast_question="Another question?"), dict(occurred_at="bad")):
            assert "announced resignation" not in _system_event_share_svg({**sample, **change})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert "card=23" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_complaint_snapshot_feed_and_share(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "complaint-spike:9b6a845024226edb5e69cba0e75f39a7851fc58439d569201b4f0354deb29f62"
    payload = dict(headline="Complaint spike", summary="18.3 times the weekly baseline", current_count=45,
                   entity_id="bank-of-america", spike_ratio=18.3, accountability_path="/finance/bank-of-america")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="consumer_complaint_spike", source_type="cfpb_complaint_database",
        source_record_id=key.split(":")[1], source_label="CFPB Consumer Complaint Database",
        source_url="https://www.consumerfinance.gov/data-research/consumer-complaints/",
        occurred_at=datetime(2026, 12, 24, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["label"] == "Consumer complaints" and item["accountability_path"] == "/finance/bank-of-america"
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=22" in preview and "29 of 45" in svg
        for content in (svg, preview, str(item)):
            assert "Bank of America credit reporting complaints" in content
            assert "Dec 21–24, 2026" in content and "45 complaints" in content
            assert "PoliticsGram snapshot" in content and "18.3 times" not in content
            assert "nine complaints" in content and "do not establish fault." in content
        other = dict(payload, id="complaint-spike:" + "a" * 64, event_type="consumer_complaint_spike")
        assert "29 of 45" not in _system_event_share_svg(other)
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert client.get(path).json()["headline"] == "Complaint spike"
        assert "card=22" not in client.get(path + "/preview").text
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_fda_product_scope_feed_and_share(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "health-alert:15125e18608be3cf9211973455c07e31112e4780638ed47113fd5f8c505bb05b"
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="health_safety_alert", source_type="openfda_adverse_event",
        source_record_id=key.split(":")[1], source_label="FDA records", source_url="https://open.fda.gov/",
        occurred_at=datetime(2026, 9, 16, tzinfo=timezone.utc),
        payload=dict(headline="3 reports", summary="GE HealthCare", report_count=3, drug_name="OMNIPAQUE",
                     entity_id="ge-healthcare", entity_type="health", accountability_path="/health/ge-healthcare"),
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["entity_id"] is None and item["accountability_path"] is None
        assert "receivedate:20260916" in item["source_url"] and "OMNIPAQUE" in item["source_url"]
        preview = client.get(path + "/preview").text
        svg = client.get(path + "/image.png").text
        assert "card=21" in preview and "Classified as serious" in svg
        for content in (svg, preview, str(item)):
            assert "Omnipaque appears in FDA safety reports" in content
            assert "Sep 16, 2026" in content and "4 reports" in content and "GE HealthCare" not in content
            assert "cannot establish" in content and "events occur." in content
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert client.get(path).json()["headline"] == "3 reports"
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_other_fda_cards_use_their_own_records(monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    data = dict(event_type="health_safety_alert", drug_name="A & B", report_count=6, occurred_at="2026-05-07")
    svg = _system_event_share_svg(data)
    assert "A &amp; B" in svg and "6 reports" in svg and "May 7, 2026" in svg and "Omnipaque" not in svg
    for invalid in (dict(report_count=0), dict(occurred_at=None), dict(drug_name="")):
        assert "Classified as serious" not in _system_event_share_svg({**data, **invalid})


def test_committee_timeline_corrects_feed_and_share(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "closed-loop:32e1299afcee4ad6ca25070c26b937e02a75ff0ee17e07edf2b469d8a08c8e6f"
    payload = dict(headline="Influence chain", summary="Reported donations", influence_amount=359200.85,
                   accountability_entity_name="Hartford", accountability_path="/finance/hartford",
                   influence_records=[dict(title="Reported donations")])
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="closed_influence_loop", source_type="closed_loop_analysis",
        source_record_id=key.split(":")[1], source_label="Analysis", source_url="https://wethepeople.place/",
        occurred_at=datetime(2026, 12, 28, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["id"] == key and item["influence_amount"] is None
        assert item["accountability_path"] is None and "Hartford" not in str(item)
        assert len(item["influence_records"]) == item["influence_record_count"] == 3
        assert "118hrpt969" in item["influence_records"][2]["source_url"]
        preview = client.get(path + "/preview").text
        assert "card=20" in preview and "incorrectly linked" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "H.R. 2040 predates Young Kim’s committee seat" in content
            assert "March 2021" in content and "January 2023" in content
            assert "Reported donations" not in content
        assert "Bill referred to Financial Services" in svg and "next one." in svg
        assert "Young Kim" not in _system_event_share_svg({**item, "id": "closed-loop:" + "b" * 64,
                                                          "headline": "Other", "summary": "Other"})
        monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "WeThePeople")
        assert client.get(path).json()["headline"] == "Influence chain"
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()


def test_trade_timing_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "anomaly:" + "b" * 64
    url = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20030977.pdf"
    record = dict(transaction_date="2025-01-17", disclosure_date="2026-01-13", asset="MMM",
                  days_between_reported_dates=361, transaction_type="purchase", amount_range="$1,001 - $15,000")
    payload = dict(accountability_entity_name="Julia Letlow", influence_type="late_trade_disclosure",
                   influence_records=[record], influence_amount=10)
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="anomaly_detected", source_type="internal_anomaly_detector",
        source_record_id="timing-test", source_label="Source-backed timing review", source_url=url,
        occurred_at=datetime(2026, 12, 16, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=19" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "Julia Letlow’s report lists a 3M stock purchase" in content
            assert "361 days" in content and "$1,001 – $15,000" in content
            assert "Aug 11, 2025 notification." in content and "doesn’t establish a violation." in content
        assert "From purchase to signature" in svg and "#20030977" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="anomaly_detected", source_url=url + "x")
    generic = _system_event_share_svg(payload)
    assert "From trade to disclosure" in generic and "notification" not in generic
    payload.update(source_url=url)
    for changes in (dict(days_between_reported_dates=12), dict(transaction_date="bad"), dict(asset="ABC")):
        svg = _system_event_share_svg({**payload, "influence_records": [{**record, **changes}]})
        assert "From purchase to signature" not in svg
    assert "From purchase to signature" not in _system_event_share_svg({**payload, "influence_type": "other"})


def test_emissions_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "emissions:" + "a" * 64
    rows = [dict(facility_id=i + 1, state=state, total_co2e=600000) for i, state in enumerate(["TX", "TX", "OK"])]
    payload = dict(accountability_entity_name="ExxonMobil Corporation", emission_reporting_year=2023,
                   emission_previous_year=2022, emission_total_co2e=1800000, emission_previous_total_co2e=2000000,
                   emission_facility_count=3, emission_facilities=rows)
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="emissions_report", source_type="epa_ghgrp",
        source_record_id="exxonmobil:2023", source_label="EPA GHGRP record",
        source_url="https://ghgdata.epa.gov/", occurred_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=18" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "Emissions at 3 sites linked to ExxonMobil" in content
            assert "Down 10.0%" in content and "1.80 million" in content
            assert "2 sites in Texas" in content and "ownership share." in content
        assert "2023 reporting year" in svg and "Greenhouse Gas Reporting Program" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="emissions_report", accountability_entity_name="A & B", emission_previous_total_co2e=1000000)
    svg = _system_event_share_svg(payload)
    assert "Up 80.0%" in svg and "A &amp; B" in svg and "ExxonMobil" not in svg
    for invalid in (dict(emission_previous_total_co2e=0), dict(emission_facilities=rows[:2]),
                    dict(emission_facilities=rows[:2] + rows[:1]), dict(emission_total_co2e=5)):
        assert "Explore the facilities" not in _system_event_share_svg({**payload, **invalid})


def test_fara_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "fara:" + "d" * 64
    rows = [dict(name="Enterprise Singapore"), dict(name="Belize Tourism Board")]
    payload = dict(fara_registration_number="6212", fara_registration_date="2026-09-30",
                   fara_registrant_name="Finn Partners, Inc.", fara_foreign_principal_count=2,
                   fara_foreign_principals=rows)
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="fara_registration_batch", source_type="doj_fara",
        source_record_id="6212:2026-09-30", source_label="DOJ FARA records",
        source_url="https://efile.fara.gov/", occurred_at=datetime(2026, 9, 30, tzinfo=timezone.utc),
        payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=17" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "Finn Partners discloses two foreign clients" in content
            assert "Belize Tourism Board" in content and "Enterprise Singapore" in content
            assert "Tourism marketing" in content and "U.S. communications" in content
        assert "Filed Sep 30, 2026" in svg and "Registration #6212" in svg and "United States." in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="fara_registration_batch", fara_registration_date="2025-09-30")
    assert "Tourism marketing" not in _system_event_share_svg(payload)
    payload.update(fara_registration_date="2026-09-30")
    rows[0]["name"] = "A & B"
    generic = _system_event_share_svg(payload)
    assert "A &amp; B" in generic and "U.S. communications" not in generic


def test_recall_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "recall:fda:" + "a" * 32
    payload = dict(recall_agency="FDA", recall_number="Z-0284-2027", recall_classification="Class II",
                   recall_product="ETHILON Nylon Suture, Product Code 697G")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="product_recall", source_type="fda_recall", source_record_id="Z-0284-2027",
        source_label="FDA", source_url="https://www.accessdata.fda.gov/scripts/ires/index.cfm",
        occurred_at=datetime(2026, 9, 23, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        assert client.get(path).json()["source_url"].endswith("res.cfm?id=222959")
        preview = client.get(path + "/preview").text
        assert "card=16" in preview
        for content in (preview, client.get(path + "/image.png").text):
            assert "Ethicon recalls one lot" in content and "697G" in content
            assert "10B3QS" in content and "Z-0284-2027" in content and "return the affected sutures." in content
        assert client.get(path + "b/preview").status_code == 404
        db_session.query(SystemEvent).filter_by(event_key=key).one().publish_state = "suppressed"
        db_session.commit()
        for suffix in ("", "/preview", "/image.png"):
            assert client.get(path + suffix).status_code == 404
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="product_recall", recall_number="OTHER", occurred_at="2026-09-23",
                   recall_reason="A & B")
    generic = _system_event_share_svg(payload)
    assert "OTHER" in generic and "A &amp; B" in generic and "10B3QS" not in generic


def test_donation_share_card(client, db_session, monkeypatch):
    from routers.government_feed import _donation_share_copy

    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "donation-batch:" + "a" * 64
    rows = [dict(display_name="Kevin Cramer", party="R", amount=10000),
            dict(display_name="Example", party="D", amount=7500),
            dict(display_name="Another", party="R", amount=2500)]
    payload = dict(money_recipients=rows, money_amount=20000, money_recipient_count=3,
                   money_cycle="2024", money_committee_name="BANK OF AMERICA CORPORATION FEDERAL PAC")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="donation_batch", source_type="fec", source_record_id="test-pac",
        source_label="FEC", source_url="https://www.fec.gov/data/disbursements/?committee_id=C00364778",
        occurred_at=datetime(2024, 10, 1, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=15" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "Bank of America PAC backed 3 campaigns" in content
            assert "$20,000 in tracked contributions" in content and "Kevin Cramer" in content
        assert "$12,500" in svg and "2 Republican candidates" in svg
        assert "$7,500" in svg and "1 Democratic candidate" in svg
        assert "2024 election cycle" in svg and "Committee ID C00364778" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    rows[0].update(party="I", amount=7500)
    assert _donation_share_copy(payload) is None
    payload.update(money_amount=17500, money_committee_name="A & B PAC", event_type="donation_batch")
    svg = _system_event_share_svg(payload)
    assert "A &amp; B PAC" in svg and "$17,500" in svg and "Republican" not in svg
    assert "received the most" not in svg
    rows.pop()
    assert _donation_share_copy(payload) is None


def test_state_bill_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "state-bill:" + "a" * 64
    record = dict(bill_id="al--SB326", identifier="SB 326", title="Vessels; anchoring and rafting",
                  description="Carried Over to the Call of the Chair")
    payload = dict(influence_period="2026-04-07", influence_records=[record])
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="state_bill_update", source_type="openstates_bill_action",
        source_record_id="al--SB326:2026-04-07", source_label="OpenStates bill record",
        source_url="https://alison.legislature.state.al.us/bill-search",
        occurred_at=datetime(2026, 4, 7, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=14" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "Alabama boating bill" in content and "35–0" in content
            assert "did not become law" in content.lower() and "SB 326" in content
        assert "Sponsor: Sen. Chris Elliott" in svg and "drawn fines." in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="state_bill_update", influence_period="2025-04-07")
    record.update(sponsor="Smith & Jones")
    generic = _system_event_share_svg(payload)
    assert "Smith &amp; Jones" in generic and "35–0" not in generic and "Apr 7, 2025" in generic
    payload["influence_period"] = "2026-04-07"
    record.update(bill_id="other--SB326")
    assert "Chris Elliott" not in _system_event_share_svg(payload)


def test_insider_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "insider-trade:" + "f" * 64
    url = "https://www.sec.gov/Archives/edgar/data/40729/000173825526000006/"
    payload = dict(transaction_date="2026-10-20", record_count=1, total_value=3733552.13)
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="major_insider_trade", source_type="sec_form_4",
        source_record_id="000173825526000006", source_label="SEC Form 4", source_url=url,
        occurred_at=datetime(2026, 10, 20, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=13" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "98,329 shares" in content and "$3.73 million" in content
            assert "taxes" in content and "379,830 Ally shares directly." in content
        assert "$37.97" in svg and "Filed Oct 22, 2026" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="major_insider_trade", source_url=url, record_count=2,
                   headline="R & S reported $3,733,552 in A & B transactions")
    generic = _system_event_share_svg(payload)
    assert "R &amp; S" in generic and "A &amp; B" in generic and "taxes" not in generic
    payload.update(record_count=1, source_url="https://www.sec.gov/other")
    assert "Timmerman" not in _system_event_share_svg(payload)


def test_court_order_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "court-event:" + "c" * 64
    payload = dict(case_name="26A476", court_name="Supreme Court of the United States",
                   docket_number="26A476", label="Court decision", headline="Decision in 26A476")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="major_court_event", source_type="official_court_record",
        source_record_id="26A476", source_label="Supreme Court",
        source_url="https://www.supremecourt.gov/opinions/26pdf/26a476_k537.pdf",
        occurred_at=datetime(2026, 10, 14, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=12" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "48-hour deadline" in content and "FCC v. Brown" in content
            assert "Stay granted" in content and "same low rates as candidates." in content
        assert "Case No. 26A476" in svg and "Filed Oct" not in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    other = _system_event_share_svg(dict(payload, event_type="major_court_event",
        occurred_at="2026-10-20", source_url="https://www.supremecourt.gov/other.pdf",
        case_name="A & B", docket_number="26A476"))
    assert "A &amp; B" in other and "26A476" in other
    assert "Stay granted" not in other and "48-hour" not in other


def test_sec_share_card(client, db_session, monkeypatch):
    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "sec-filings:" + "a" * 64
    record = dict(form_type="8-K", accession_number="0000885725-26-000076")
    payload = dict(sec_filings=[record], sec_filing_date="2026-11-20",
                   accountability_entity_name="Boston Scientific Corporation")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="sec_filing_batch", source_type="sec_filing",
        source_record_id=record["accession_number"], source_label="SEC EDGAR",
        source_url="https://www.sec.gov/Archives/edgar/data/885725/000088572526000076/bsx-20261119.htm",
        occurred_at=datetime(2026, 11, 20, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        preview = client.get(path + "/preview").text
        assert "card=11" in preview
        svg = client.get(path + "/image.png").text
        for content in (svg, preview):
            assert "$3 billion" in content and "€4.25 billion" in content
            assert "Penumbra" in content and "guarantee the euro bonds." in content
        assert "AMS Europe" in svg and "Filed Nov 20, 2026" in svg and "NYSE · BSX" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    payload.update(event_type="sec_filing_batch", accountability_entity_name="A & B")
    payload["sec_filings"].append(dict(form_type="4"))
    mixed = _system_event_share_svg(payload)
    assert "A &amp; B" in mixed and "8-K, 4" in mixed and "billion" not in mixed
    payload["sec_filings"] = [dict(form_type="8-K", accession_number="other")]
    assert "Penumbra" not in _system_event_share_svg(payload)


def test_trade_disclosure_share(client, db_session, monkeypatch):
    from routers.government_feed import _NEWHOUSE_REPORT

    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "trade-batch:" + "b" * 64
    payload = dict(influence_record_count=10, influence_records=[dict(source_url=_NEWHOUSE_REPORT)] * 10)
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="congressional_trade_batch", source_type="congressional_trade",
        source_record_id="20034998", source_label="House", source_url=_NEWHOUSE_REPORT,
        occurred_at=datetime(2026, 7, 17, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["influence_record_count"] == len({r["ticker"] for r in item["influence_records"]}) == 31
        assert all(r["owner"] == "Spouse" for r in item["influence_records"])
        preview = client.get(path + "/preview").text
        assert "card=10" in preview
        svg = client.get(path + "/image.png").text
        for content in (preview, svg):
            assert "Newhouse reports spouse" in content and "31 trades" in content
            assert "12 purchases · 19 sales" in content
        assert "$1,001 – $15,000" in svg and "Filing #20034998" in svg
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    generic = _system_event_share_svg(dict(event_type="congressional_trade_batch",
        influence_entity_name="A & B", influence_records=[dict(transaction_type="sale_partial"),
                                                        dict(transaction_type="exchange")]))
    assert "A &amp; B" in generic and "1 sale · 1 other" in generic and "Newhouse" not in generic


def test_enforcement_order_and_proposal(client, db_session, monkeypatch):
    from routers.government_feed import _FLEETCOR_NOTICE, _FLEETCOR_ORDER

    monkeypatch.setattr("routers.government_feed.PUBLIC_APP_NAME", "PoliticsGram")
    monkeypatch.setattr("routers.government_feed._svg_to_png", lambda svg: (svg.encode(), "image/svg+xml"))
    key = "enforcement:" + "e" * 64
    record = dict(title="FleetCor Technologies; Analysis of Proposed Consent Order", agency="FTC",
                  case_date="2026-09-22", source_url=_FLEETCOR_NOTICE)
    payload = dict(influence_records=[record], influence_entity_name="ACT Inc.", influence_path="/wrong")
    publish_system_event(db_session, SystemEventDraft(
        event_key=key, event_type="enforcement_action", source_type="official_enforcement_action",
        source_record_id="2026-19289", source_label="FTC", source_url=_FLEETCOR_NOTICE,
        occurred_at=datetime(2026, 9, 22, tzinfo=timezone.utc), payload=payload,
    ))
    db_session.commit()
    try:
        path = "/feed/government/" + quote(key, safe="")
        item = client.get(path).json()
        assert item["source_url"] == _FLEETCOR_ORDER and item["influence_path"] is None
        assert item["influence_entity_name"] == "FleetCor"
        assert item["influence_records"][0]["source_url"] == _FLEETCOR_NOTICE
        preview = client.get(path + "/preview").text
        assert "card=9" in preview
        for content in (preview, client.get(path + "/image.png").text):
            assert "FTC settles FleetCor" in content and "$100 million" in content
            assert "Final order" in content and "ACT Inc." not in content
    finally:
        db_session.query(SystemEvent).filter_by(event_key=key).delete()
        db_session.commit()
    record.update(title="A & B Proposed Consent Order", source_url="https://example.org/notice")
    svg = _system_event_share_svg(dict(payload, event_type="enforcement_action"))
    assert "Proposed order" in svg and "A &amp; B" in svg and "Final order" not in svg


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
