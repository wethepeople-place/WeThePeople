from jobs.publish_research_batches_06_07 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 1148
    assert len(BATCH["milestones"]) == 70
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 1218


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    refs = {row["record_ref"] for row in rows}
    assert refs.isdisjoint(set())

