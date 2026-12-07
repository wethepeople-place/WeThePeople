import pathlib

from jobs.lawler_evidence_review import (
    EVIDENCE_REVISION,
    LAWLER_EVIDENCE_REVIEWS,
    validate_reviews,
)


def test_lawler_review_manifest_covers_all_promises_and_both_directions():
    validate_reviews()
    categories = {row["category"] for row in LAWLER_EVIDENCE_REVIEWS}
    assert len(categories) == 15
    assert len(LAWLER_EVIDENCE_REVIEWS) >= 50
    assert sum(row["review_status"] == "approved" for row in LAWLER_EVIDENCE_REVIEWS) >= 35
    assert sum(row["review_status"] == "rejected" for row in LAWLER_EVIDENCE_REVIEWS) >= 10
    assert any(row["disposition"] == "contradicts" for row in LAWLER_EVIDENCE_REVIEWS)
    assert EVIDENCE_REVISION == "2026-12-07-lawler-evidence-v1"


def test_discovery_is_pending_only_and_never_auto_publishes():
    source = pathlib.Path("jobs/discover_promise_evidence.py").read_text(encoding="utf-8")
    assert 'review_status="pending"' in source
    assert "disposition=None" in source
    assert "not eligible for scoring until editorial review" in source
    assert 'review_status="approved"' not in source
    assert '(bill.summary_text or "") if bill else ""' in source


def test_frontend_scores_reviewed_evidence_before_keyword_fallback():
    source = pathlib.Path("frontend/src/lib/promiseEvidence.ts").read_text(encoding="utf-8")
    assert "matchReviewedEvidence" in source
    assert "promise.evidence_process?.discovered" in source
    assert "review.rationale" in source
    assert "reviewDisposition(review)" in source


def test_public_page_explains_complete_pipeline():
    source = pathlib.Path("frontend/src/pages/PromisesPage.tsx").read_text(encoding="utf-8")
    assert "Complete evidence pipeline" in source
    assert "Pending and excluded matches never affect the score." in source
