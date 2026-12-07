import json

from jobs.publish_lawler_platform import (
    CAMPAIGN_SOURCE,
    LAWLER_PLATFORM_COMMITMENTS,
    validate_platform,
)


def test_lawler_platform_covers_every_official_priority_section():
    validate_platform()
    assert len(LAWLER_PLATFORM_COMMITMENTS) == 15
    assert CAMPAIGN_SOURCE == "https://www.lawlerforcongress.com/issues/"
    assert len({row["title"] for row in LAWLER_PLATFORM_COMMITMENTS}) == 15
    assert len({row["category"] for row in LAWLER_PLATFORM_COMMITMENTS}) == 15


def test_lawler_platform_uses_explicit_reviewed_bill_links():
    linked = {
        bill_id
        for row in LAWLER_PLATFORM_COMMITMENTS
        for bill_id in row["linked_bill_ids"]
    }
    assert len(linked) >= 20
    assert {
        "hr1-119",
        "hr82-118",
        "hr1878-119",
        "hr4393-119",
        "hr18-119",
        "hr1007-119",
    }.issubset(linked)
    for row in LAWLER_PLATFORM_COMMITMENTS:
        encoded = json.dumps(row["linked_bill_ids"])
        assert json.loads(encoded) == row["linked_bill_ids"]


def test_lawler_platform_separates_the_old_generic_record():
    titles = {row["title"] for row in LAWLER_PLATFORM_COMMITMENTS}
    assert "Prioritize affordable, high-quality healthcare access" not in titles
    assert "Make healthcare more affordable and accessible" in titles
