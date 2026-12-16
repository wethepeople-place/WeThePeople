from jobs.backfill_next_promise_verdict_batch import (
    MIN_CONFIDENCE,
    _canonical_digest,
    _decision_from_result,
)


def item(classification="supports", confidence=0.96, *, substantive=True, gate=None):
    review = {
        "classification": classification,
        "confidence": confidence,
        "substantive_action": substantive,
        "needs_human_review": False,
        "rationale": f"{classification} rationale",
    }
    return {
        "item_id": "17",
        "person_id": "example_member",
        "promise_id": 42,
        "evidence": {"evidence_key": "bill:hr1-119"},
        "ai": {
            "classification": classification,
            "automation_eligible": True,
            "agreement": True,
            "confidence_floor": confidence,
            "deterministic_gate": gate,
            "analyst": dict(review),
            "verifier": dict(review),
        },
    }


def test_high_confidence_support_is_eligible():
    decision = _decision_from_result(item())
    assert decision["classification"] == "supports"
    assert decision["review_id"] == 17


def test_high_confidence_irrelevant_is_eligible_for_rejection():
    decision = _decision_from_result(item("irrelevant", substantive=False))
    assert decision["classification"] == "irrelevant"


def test_contradiction_is_always_held_for_human_review():
    assert _decision_from_result(item("contradicts")) is None


def test_low_confidence_or_gate_is_held():
    assert _decision_from_result(item(confidence=MIN_CONFIDENCE - 0.01)) is None
    assert _decision_from_result(item(gate="procedural_vote")) is None


def test_non_substantive_support_is_held():
    assert _decision_from_result(item(substantive=False)) is None


def test_digest_is_deterministic_and_order_sensitive():
    one = {"review_id": 1, "classification": "supports"}
    two = {"review_id": 2, "classification": "irrelevant"}
    assert _canonical_digest([one, two]) == _canonical_digest([dict(one), dict(two)])
    assert _canonical_digest([one, two]) != _canonical_digest([two, one])

