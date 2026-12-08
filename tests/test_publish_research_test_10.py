import json
from pathlib import Path

from jobs.publish_research_test_10 import (
    ALLOWED_CATEGORIES,
    BATCH,
    _verified_promise_date,
    validate_batch,
)


def test_normalized_research_batch_is_complete_and_safe():
    validate_batch()
    assert len(BATCH["parents"]) == 90
    assert len(BATCH["milestones"]) == 38
    assert len(BATCH["excluded_retrospective"]) == 11
    assert len(BATCH["held_source_upgrades"]) == 2

    assert {row["commitment_type"] for row in BATCH["parents"]} == {
        "campaign_promise",
        "office_commitment",
        "policy_position",
    }
    assert all(row["category"] in ALLOWED_CATEGORIES for row in BATCH["parents"])
    assert all(row["commitment_type"] != "retrospective_record" for row in BATCH["parents"])


def test_only_verified_source_dates_become_promise_dates():
    for row in BATCH["parents"]:
        value = _verified_promise_date(row)
        if row["date_status"] == "verified" and row["source_published_at"]:
            assert value is not None
        else:
            # A verified quote/source does not imply that its publication date
            # was exposed. Never substitute the archive retrieval date.
            assert value is None


def test_every_milestone_has_one_parent():
    parents = {(row["person_id"], row["title"]) for row in BATCH["parents"]}
    assert all(
        (row["person_id"], row["parent_title"]) in parents
        for row in BATCH["milestones"]
    )


def test_backfill_queue_accounts_for_the_full_roster():
    path = Path(__file__).parents[1] / "data" / "promise_backfill_queue_2026-12-08.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    meta = payload["meta"]
    candidates = payload["candidates"]

    assert meta["roster_count"] == len(candidates) == 539
    assert meta["published_candidate_count"] == 25
    assert meta["reviewed_pending_publish_count"] == 8
    assert meta["unresearched_count"] == 506
    assert meta["production_batch_size"] == 20
    assert meta["production_batch_count"] == 26
    assert len({row["person_id"] for row in candidates}) == 539
