from jobs.publish_research_batch_05 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 634
    assert len(BATCH["milestones"]) == 66
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 700


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    refs = {row["record_ref"] for row in rows}
    assert refs.isdisjoint({'nicole_malliotakis_012', 'pat_harrigan_007', 'riley_m_moore_010', 'pat_harrigan_015', 'nicole_malliotakis_011'})

