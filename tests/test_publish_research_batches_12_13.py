from jobs.publish_research_batches_12_13 import BATCH, validate_batch


def test_clean_batches_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 698
    assert len(BATCH["milestones"]) == 93
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 791
    assert BATCH["meta"]["candidate_count"] == 62


def test_batches_are_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    assert all(row["evidence_url"].startswith("https://") for row in rows)
    assert all(row["research_person_id"] != "jon_husted" for row in rows)
    assert BATCH["meta"]["active_office_exclusions"]["jon_husted"] == {
        "bioguide_id": "H001104",
        "records_excluded": 11,
        "reason": (
            "appointed Senate service ends 2026-12-15 after the 2026 special election"
        ),
    }
