from types import SimpleNamespace

from jobs.backfill_promise_verdicts import propose_verdict


def review(
    row_id: int,
    disposition: str,
    *,
    evidence_type: str = "bill",
    confidence: float = 0.95,
    role: str = "cosponsor",
    reviewer: str = "ai-two-pass-v2",
):
    return SimpleNamespace(
        id=row_id,
        review_status="approved",
        disposition=disposition,
        evidence_type=evidence_type,
        confidence=confidence,
        reviewer=reviewer,
        metadata_json=f'{{"role":"{role}"}}',
    )


def promise(title: str, *, progress: int = 0):
    return SimpleNamespace(
        id=42,
        person_id="example_member",
        title=title,
        status="pending",
        progress=progress,
    )


def test_broad_supporting_action_becomes_in_progress_not_kept():
    result = propose_verdict(promise("Provide healthcare coverage for all"), [review(7, "supports")])
    assert result is not None
    assert result.proposed_status == "in_progress"
    assert result.proposed_progress == 0


def test_specific_supported_vote_is_fulfilled():
    result = propose_verdict(
        promise("Vote against the final omnibus package"),
        [review(8, "supports", evidence_type="vote")],
    )
    assert result is not None
    assert result.proposed_status == "fulfilled"
    assert result.proposed_progress == 100


def test_specific_contradicting_vote_is_broken():
    result = propose_verdict(
        promise("Vote for the ethics reform bill"),
        [review(9, "contradicts", evidence_type="vote")],
    )
    assert result is not None
    assert result.proposed_status == "broken"


def test_specific_bill_sponsorship_is_fulfilled():
    result = propose_verdict(
        promise("Reintroduce the Green New Deal resolution"),
        [review(10, "supports", evidence_type="bill", role="sponsor")],
    )
    assert result is not None
    assert result.proposed_status == "fulfilled"


def test_mixed_or_low_confidence_evidence_is_held():
    assert propose_verdict(
        promise("Protect democracy"),
        [review(11, "supports"), review(12, "contradicts")],
    ) is None
    assert propose_verdict(
        promise("Protect democracy"),
        [review(13, "supports", confidence=0.89)],
    ) is None


def test_unreviewed_or_untrusted_rows_are_held():
    row = review(14, "supports", reviewer="unknown-model")
    assert propose_verdict(promise("Protect democracy"), [row]) is None

