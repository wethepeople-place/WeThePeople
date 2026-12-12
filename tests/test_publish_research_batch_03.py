from jobs.publish_research_batch_03 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 57
    assert len(BATCH["milestones"]) == 13
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 70


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    refs = {row["record_ref"] for row in rows}
    assert "maria_cantwell_009" not in refs
    assert "lori_trahan_001" not in refs
    assert "madeleine_dean_007" not in refs

