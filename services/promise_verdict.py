"""Deterministic authenticity verdicts from reviewed legislative evidence."""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any


VERDICT_KEYS = ("kept", "broken", "mixed", "pending")


def _value(review: Any, name: str, default: Any = None) -> Any:
    return review.get(name, default) if isinstance(review, dict) else getattr(review, name, default)


def _metadata(review: Any) -> dict[str, Any]:
    raw = _value(review, "metadata_json")
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _weight(review: Any) -> int:
    if _value(review, "evidence_type") == "bill":
        role = str(_metadata(review).get("role") or "").lower()
        return 3 if role in {"sponsor", "sponsored"} else 2
    return 2


def assess_promise_actions(reviews: Iterable[Any]) -> dict[str, Any]:
    """Classify one promise using only approved, directional evidence."""
    approved = [row for row in reviews if _value(row, "review_status") == "approved"]
    supporting = [row for row in approved if _value(row, "disposition") == "supports"]
    contradicting = [row for row in approved if _value(row, "disposition") == "contradicts"]
    related = [row for row in approved if _value(row, "disposition") == "related"]
    support_weight = sum(_weight(row) for row in supporting)
    contradict_weight = sum(_weight(row) for row in contradicting)
    directional_weight = support_weight + contradict_weight

    if supporting and contradicting:
        verdict = "mixed"
        explanation = f"{len(supporting)} approved action(s) support the promise and {len(contradicting)} contradict it."
    elif supporting:
        verdict = "kept"
        explanation = f"{len(supporting)} approved vote or bill action(s) align with the promise, with no approved contradictory action."
    elif contradicting:
        verdict = "broken"
        explanation = f"{len(contradicting)} approved vote or bill action(s) contradict the promise, with no approved supportive action."
    else:
        verdict = "pending"
        explanation = "No approved directional vote or bill action is available yet."

    return {
        "verdict": verdict,
        "label": {"kept": "Kept by actions", "broken": "Broken by actions", "mixed": "Mixed record", "pending": "Pending"}[verdict],
        "supporting_actions": len(supporting),
        "contradicting_actions": len(contradicting),
        "related_actions": len(related),
        "support_weight": support_weight,
        "contradict_weight": contradict_weight,
        "alignment_percent": round((support_weight / directional_weight) * 100) if directional_weight else None,
        "explanation": f"{explanation} This authenticity verdict measures legislative conduct, not whether the real-world policy outcome occurred.",
        "basis": "approved_votes_and_bill_sponsorship",
    }


def summarize_promise_action_verdicts(promises: Iterable[Any]) -> dict[str, int]:
    counts = {"total": 0, **{key: 0 for key in VERDICT_KEYS}}
    for promise in promises:
        if _value(promise, "status") == "retired":
            continue
        counts["total"] += 1
        verdict = assess_promise_actions(_value(promise, "evidence_reviews", []) or [])["verdict"]
        counts[verdict] += 1
    return counts

