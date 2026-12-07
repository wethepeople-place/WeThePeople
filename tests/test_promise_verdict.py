from types import SimpleNamespace

from services.promise_verdict import assess_promise_actions, summarize_promise_action_verdicts


def review(disposition, *, status="approved", evidence_type="vote", role=None):
    metadata = None if role is None else f'{{"role":"{role}"}}'
    return SimpleNamespace(review_status=status, disposition=disposition, evidence_type=evidence_type, metadata_json=metadata)


def test_supportive_reviewed_actions_are_kept_by_actions():
    verdict = assess_promise_actions([
        review("supports", evidence_type="bill", role="sponsor"),
        review("supports"),
        review("contradicts", status="pending"),
    ])
    assert verdict["verdict"] == "kept"
    assert verdict["supporting_actions"] == 2
    assert verdict["contradicting_actions"] == 0
    assert verdict["alignment_percent"] == 100


def test_contradictory_actions_are_broken_and_mixed_is_not_hidden():
    assert assess_promise_actions([review("contradicts")])["verdict"] == "broken"
    mixed = assess_promise_actions([review("supports"), review("contradicts")])
    assert mixed["verdict"] == "mixed"
    assert mixed["alignment_percent"] == 50


def test_related_or_unreviewed_evidence_remains_pending():
    verdict = assess_promise_actions([review("related"), review("supports", status="rejected")])
    assert verdict["verdict"] == "pending"
    assert verdict["related_actions"] == 1


def test_candidate_summary_counts_each_active_promise_once():
    promises = [
        SimpleNamespace(status="pending", evidence_reviews=[review("supports")]),
        SimpleNamespace(status="pending", evidence_reviews=[review("contradicts")]),
        SimpleNamespace(status="pending", evidence_reviews=[review("supports"), review("contradicts")]),
        SimpleNamespace(status="pending", evidence_reviews=[]),
        SimpleNamespace(status="retired", evidence_reviews=[review("supports")]),
    ]
    assert summarize_promise_action_verdicts(promises) == {"total": 4, "kept": 1, "broken": 1, "mixed": 1, "pending": 1}

