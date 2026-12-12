from models.database import Vote
from jobs.sync_votes import _existing_vote_source_facts, _refresh_existing_vote_from_summary


def test_refresh_existing_vote_recovers_missing_legislation_reference():
    vote = Vote(
        congress=119,
        chamber="house",
        vote_session=2,
        roll_number=355,
        result="Passed",
        metadata_json={"rollCallNumber": 355},
    )

    changed = _refresh_existing_vote_from_summary(vote, {
        "rollCallNumber": 355,
        "startDate": "2026-12-11T10:53:00Z",
        "result": "Passed",
        "legislationType": "HR",
        "legislationNumber": "11270",
    }, 119)

    assert changed is True
    assert vote.related_bill_congress == 119
    assert vote.related_bill_type == "HR"
    assert vote.related_bill_number == 11270
    assert vote.vote_date.isoformat() == "2026-12-11"
    assert vote.source_url == "https://clerk.house.gov/Votes/2026355"
    assert vote.metadata_json["legislationNumber"] == "11270"


def test_existing_vote_fetches_item_detail_when_list_omits_bill(monkeypatch):
    monkeypatch.setattr("jobs.sync_votes.fetch_vote_detail", lambda congress, session, roll_number: {
        "rollCallNumber": roll_number,
        "voteQuestion": "On Passage",
        "result": "Passed",
        "legislationType": "HR",
        "legislationNumber": 11270,
    })

    facts, fetched_detail = _existing_vote_source_facts(
        119,
        2,
        355,
        {"rollCallNumber": 355, "result": "Passed"},
    )

    assert fetched_detail is True
    assert facts["legislationType"] == "HR"
    assert facts["legislationNumber"] == 11270
    assert facts["voteQuestion"] == "On Passage"
