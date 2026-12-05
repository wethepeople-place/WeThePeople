from urllib.parse import urlparse

from jobs.publish_reviewed_promises import (
    REVIEWED_PROMISES,
    validate_reviewed_promises,
)


def test_reviewed_promise_batch_is_complete_unique_and_officially_sourced():
    validate_reviewed_promises()

    assert len(REVIEWED_PROMISES) == 31
    keys = [
        (row["bioguide_id"], row["title"])
        for row in REVIEWED_PROMISES
    ]
    assert len(set(keys)) == 31

    allowed_hosts = ("house.gov", "senate.gov")
    for row in REVIEWED_PROMISES:
        host = (urlparse(row["source_url"]).hostname or "").lower()
        assert host.endswith(allowed_hosts)
        assert row["category"]
        assert len(row["title"]) <= 500
        assert row["description"]


def test_reviewed_batch_excludes_failed_editorial_candidates():
    titles = {row["title"] for row in REVIEWED_PROMISES}

    assert "Protect and expand Social Security and Medicare" not in titles
    assert "Condemn terrorism and violence" not in titles
    assert "Increase transparency in healthcare ownership" not in titles
    assert "Ensure free, fair, and secure elections with voter ID and citizenship verification" not in titles
    assert "Implement Medicare for All Single-Payer Healthcare System" not in titles
