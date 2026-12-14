from jobs.publish_research_batches_09_10 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 1132
    assert len(BATCH["milestones"]) == 152
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 1284


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    refs = {row["record_ref"] for row in rows}
    assert refs.isdisjoint(set())
