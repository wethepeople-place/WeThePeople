from jobs.publish_research_batch_04 import BATCH, validate_batch


def test_clean_batch_contract():
    validate_batch()
    assert len(BATCH["parents"]) == 490
    assert len(BATCH["milestones"]) == 99
    assert len(BATCH["parents"]) + len(BATCH["milestones"]) == 589


def test_batch_is_fail_closed():
    rows = BATCH["parents"] + BATCH["milestones"]
    assert all(row["verification_status"].startswith("verified") for row in rows)
    assert all(row["confidence"] >= 0.82 for row in rows)
    refs = {row["record_ref"] for row in rows}
    assert refs.isdisjoint({'mike_collins_003_child_01', 'michael_f_bennet_004', 'marsha_blackburn_008', 'michael_f_bennet_006', 'marsha_blackburn_006', 'marsha_blackburn_004', 'marsha_blackburn_005', 'marsha_blackburn_010', 'mike_collins_005_child_01', 'mike_collins_003', 'marsha_blackburn_013', 'michael_f_bennet_005_child_01', 'mike_collins_002', 'marsha_blackburn_012', 'marsha_blackburn_009', 'michael_f_bennet_001', 'michael_f_bennet_005', 'mike_collins_005_child_03', 'mike_collins_006', 'mike_collins_005', 'michael_f_bennet_003', 'mike_collins_001', 'marsha_blackburn_011', 'marsha_blackburn_001', 'marsha_blackburn_007', 'michael_f_bennet_001_child_01', 'michael_f_bennet_006_child_01', 'michael_f_bennet_002', 'michael_f_bennet_007', 'mike_collins_004', 'mike_collins_005_child_02', 'marsha_blackburn_002', 'marsha_blackburn_001_child_01', 'marsha_blackburn_003'})

