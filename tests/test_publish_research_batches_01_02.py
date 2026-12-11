from jobs.publish_research_batches_01_02 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 171
    assert len(BATCH["milestones"]) == 30
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 201


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    assert all(row["research_person_id"] != "alan_armstrong" for row in rows)
    assert all(row["record_ref"] != "kevin_kiley_007" for row in rows)

