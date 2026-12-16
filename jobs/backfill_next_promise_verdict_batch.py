"""Discover and review the next conservative batch of promise evidence.

This job extends the validated two-pass evidence reviewer beyond its original
single-candidate pilot.  Discovery may create private ``pending`` review rows,
but public evidence decisions are never written while a plan is being built.
Applying decisions requires the SHA-256 digest of that exact plan.

Only high-confidence, two-pass ``supports`` and ``irrelevant`` decisions are
eligible for automatic publication in this stage.  Possible contradictions
remain pending for human review so this batch cannot create a false broken
promise verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobs.discover_promise_evidence import discover  # noqa: E402
from jobs.test_ai_promise_evidence_reviewer import (  # noqa: E402
    DEFAULT_MODEL,
    SYSTEM_PROMPT,
    VERIFIER_PROMPT,
    _record,
    _reconcile,
    _review_batch,
    _stratified,
)
from models.civic_models import Promise, PromiseEvidenceReview  # noqa: E402
from models.database import (  # noqa: E402
    MemberBillGroundTruth,
    MemberVote,
    SessionLocal,
    TrackedMember,
)


REVISION = "2026-12-16-next-verdict-evidence-v1"
REVIEWER = "ai-two-pass-v2"
MIN_CONFIDENCE = 0.92
AUTO_CLASSES = {"supports", "irrelevant"}
EXCLUDED_PERSON_IDS = {"ilhan_omar"}


def _canonical_digest(decisions: list[dict[str, Any]]) -> str:
    encoded = json.dumps(decisions, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _candidate_pool(db, scan_limit: int) -> list[dict[str, Any]]:
    person_ids = {
        str(row[0])
        for row in db.query(Promise.person_id)
        .filter(Promise.status == "pending")
        .distinct()
        .all()
        if row[0] and str(row[0]) not in EXCLUDED_PERSON_IDS
    }
    candidates = []
    for person_id in sorted(person_ids):
        member = db.query(TrackedMember).filter(TrackedMember.person_id == person_id).first()
        if not member or not member.bioguide_id:
            continue
        bill_count = db.query(MemberBillGroundTruth).filter(
            MemberBillGroundTruth.bioguide_id == member.bioguide_id
        ).count()
        vote_count = db.query(MemberVote).filter(
            MemberVote.bioguide_id == member.bioguide_id
        ).count()
        if not bill_count and not vote_count:
            continue
        pending_promises = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.status == "pending",
        ).count()
        existing_queue = db.query(PromiseEvidenceReview).filter(
            PromiseEvidenceReview.person_id == person_id,
            PromiseEvidenceReview.review_status == "pending",
        ).count()
        candidates.append({
            "person_id": person_id,
            "bioguide_id": member.bioguide_id,
            "pending_promises": pending_promises,
            "bill_actions": bill_count,
            "recorded_votes": vote_count,
            "existing_pending_evidence": existing_queue,
        })
    candidates.sort(key=lambda row: (
        -int(row["existing_pending_evidence"] > 0),
        -(row["bill_actions"] + row["recorded_votes"]),
        -row["pending_promises"],
        row["person_id"],
    ))
    return candidates[:scan_limit]


def _decision_from_result(item: dict[str, Any]) -> dict[str, Any] | None:
    ai = item.get("ai") or {}
    classification = ai.get("classification")
    analyst = ai.get("analyst") or {}
    verifier = ai.get("verifier") or {}
    if classification not in AUTO_CLASSES:
        return None
    if not ai.get("automation_eligible") or not ai.get("agreement"):
        return None
    if ai.get("deterministic_gate"):
        return None
    confidence = float(ai.get("confidence_floor") or 0)
    if confidence < MIN_CONFIDENCE:
        return None
    if analyst.get("classification") != classification or verifier.get("classification") != classification:
        return None
    if analyst.get("needs_human_review") or verifier.get("needs_human_review"):
        return None
    if classification == "supports" and not (
        analyst.get("substantive_action") and verifier.get("substantive_action")
    ):
        return None
    return {
        "review_id": int(item["item_id"]),
        "person_id": str(item["person_id"]),
        "promise_id": int(item["promise_id"]),
        "evidence_key": str(item["evidence"]["evidence_key"]),
        "classification": classification,
        "confidence": confidence,
        "analyst_classification": analyst.get("classification"),
        "verifier_classification": verifier.get("classification"),
        "analyst_substantive": bool(analyst.get("substantive_action")),
        "verifier_substantive": bool(verifier.get("substantive_action")),
        "analyst_needs_human_review": bool(analyst.get("needs_human_review")),
        "verifier_needs_human_review": bool(verifier.get("needs_human_review")),
        "deterministic_gate": ai.get("deterministic_gate"),
        "analyst_rationale": str(analyst.get("rationale") or "")[:1200],
        "verifier_rationale": str(verifier.get("rationale") or "")[:1200],
    }


def _review_candidate(
    person_id: str,
    *,
    pending_limit: int,
    batch_size: int,
    model: str,
    api_key: str,
) -> dict[str, Any]:
    db = SessionLocal()
    try:
        member = db.query(TrackedMember).filter(TrackedMember.person_id == person_id).one()
        pending = db.query(PromiseEvidenceReview).join(Promise).filter(
            PromiseEvidenceReview.person_id == person_id,
            PromiseEvidenceReview.review_status == "pending",
            Promise.status == "pending",
        ).all()
        rows = _stratified(pending, len(pending))[:pending_limit]
        items = []
        for row in rows:
            item = _record(db, member, row, "pending")
            item["person_id"] = person_id
            item["promise_id"] = row.promise_id
            items.append(item)
        analyst_predictions = []
        verifier_predictions = []
        for start in range(0, len(items), batch_size):
            batch = items[start:start + batch_size]
            analyst_predictions.extend(_review_batch(batch, api_key, model, SYSTEM_PROMPT))
            verifier_predictions.extend(_review_batch(batch, api_key, model, VERIFIER_PROMPT))
        analyst_by_id = {str(row["item_id"]): row for row in analyst_predictions}
        verifier_by_id = {str(row["item_id"]): row for row in verifier_predictions}
        results = []
        for item in items:
            item_id = item["item_id"]
            results.append({
                **item,
                "ai": _reconcile(item, analyst_by_id[item_id], verifier_by_id[item_id]),
            })
        decisions = [decision for item in results if (decision := _decision_from_result(item))]
        return {
            "person_id": person_id,
            "reviewed": len(results),
            "eligible": len(decisions),
            "classifications": dict(sorted(Counter(
                item["ai"]["classification"] for item in results
            ).items())),
            "held_for_human": len(results) - len(decisions),
            "decisions": decisions,
        }
    finally:
        db.rollback()
        db.close()


def build_plan(
    *,
    candidate_limit: int,
    scan_limit: int,
    max_per_promise: int,
    pending_limit: int,
    batch_size: int,
    model: str,
) -> dict[str, Any]:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required")
    db = SessionLocal()
    try:
        pool = _candidate_pool(db, scan_limit)
    finally:
        db.close()

    selected = []
    discovery_results = []
    for candidate in pool:
        result = discover(candidate["person_id"], max_per_promise=max_per_promise, dry_run=False)
        discovery_results.append(result)
        check_db = SessionLocal()
        try:
            pending_count = check_db.query(PromiseEvidenceReview).filter(
                PromiseEvidenceReview.person_id == candidate["person_id"],
                PromiseEvidenceReview.review_status == "pending",
            ).count()
        finally:
            check_db.close()
        if pending_count:
            selected.append(candidate["person_id"])
        if len(selected) >= candidate_limit:
            break

    candidate_results = [
        _review_candidate(
            person_id,
            pending_limit=pending_limit,
            batch_size=batch_size,
            model=model,
            api_key=api_key,
        )
        for person_id in selected
    ]
    decisions = sorted(
        [decision for result in candidate_results for decision in result["decisions"]],
        key=lambda row: row["review_id"],
    )
    return {
        "schema_version": 1,
        "revision": REVISION,
        "mode": "review_only",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "candidate_limit": candidate_limit,
        "selected_person_ids": selected,
        "discovery_results": discovery_results,
        "candidate_results": [
            {key: value for key, value in result.items() if key != "decisions"}
            for result in candidate_results
        ],
        "decision_count": len(decisions),
        "classification_counts": dict(sorted(Counter(
            row["classification"] for row in decisions
        ).items())),
        "decisions": decisions,
        "digest": _canonical_digest(decisions),
    }


def apply_plan(plan: dict[str, Any], *, expected_digest: str) -> dict[str, Any]:
    if plan.get("revision") != REVISION or plan.get("mode") != "review_only":
        raise ValueError("Unsupported evidence review plan")
    decisions = plan.get("decisions") or []
    digest = _canonical_digest(decisions)
    if digest != plan.get("digest") or digest != expected_digest:
        raise ValueError("Evidence review plan digest mismatch")
    if len(decisions) != int(plan.get("decision_count") or 0):
        raise ValueError("Evidence review plan count mismatch")
    if len({int(row["review_id"]) for row in decisions}) != len(decisions):
        raise ValueError("Evidence review plan contains duplicate rows")

    db = SessionLocal()
    changed = []
    try:
        now = datetime.now(timezone.utc)
        for decision in decisions:
            if decision.get("classification") not in AUTO_CLASSES:
                raise ValueError("Unsafe automatic classification")
            if float(decision.get("confidence") or 0) < MIN_CONFIDENCE:
                raise ValueError("Decision confidence fell below threshold")
            classification = decision["classification"]
            if (
                decision.get("analyst_classification") != classification
                or decision.get("verifier_classification") != classification
                or decision.get("analyst_needs_human_review")
                or decision.get("verifier_needs_human_review")
                or decision.get("deterministic_gate")
            ):
                raise ValueError("Decision lost its two-pass safety proof")
            if classification == "supports" and not (
                decision.get("analyst_substantive")
                and decision.get("verifier_substantive")
            ):
                raise ValueError("Supporting decision is not substantive")
            row = db.query(PromiseEvidenceReview).filter(
                PromiseEvidenceReview.id == int(decision["review_id"])
            ).one()
            if (
                row.person_id != decision["person_id"]
                or row.promise_id != int(decision["promise_id"])
                or row.evidence_key != decision["evidence_key"]
            ):
                raise RuntimeError(f"Evidence identity changed for review {row.id}")
            if row.review_status != "pending":
                raise RuntimeError(f"Evidence review {row.id} is no longer pending")
            row.review_status = "approved" if classification == "supports" else "rejected"
            row.disposition = "supports" if classification == "supports" else "related"
            row.rationale = (
                f"Two-pass AI review ({REVISION}). "
                f"Analyst: {decision['analyst_rationale']} "
                f"Verifier: {decision['verifier_rationale']}"
            )[:3000]
            row.confidence = float(decision["confidence"])
            row.reviewer = REVIEWER
            row.source_revision = REVISION
            row.reviewed_at = now
            changed.append({
                "review_id": row.id,
                "person_id": row.person_id,
                "promise_id": row.promise_id,
                "classification": classification,
            })
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return {
        "mode": "applied",
        "revision": REVISION,
        "digest": digest,
        "changed_count": len(changed),
        "changed": changed,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-limit", type=int, default=3)
    parser.add_argument("--scan-limit", type=int, default=25)
    parser.add_argument("--max-per-promise", type=int, default=4)
    parser.add_argument("--pending-limit", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--model", default=os.environ.get("PROMISE_EVIDENCE_REVIEW_MODEL", DEFAULT_MODEL))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--apply", type=Path)
    parser.add_argument("--expected-digest")
    args = parser.parse_args()
    if not 1 <= args.candidate_limit <= 10:
        raise SystemExit("--candidate-limit must be between 1 and 10")
    if args.scan_limit < args.candidate_limit or args.scan_limit > 100:
        raise SystemExit("--scan-limit must be between candidate-limit and 100")
    if not 1 <= args.max_per_promise <= 12:
        raise SystemExit("--max-per-promise must be between 1 and 12")
    if not 1 <= args.pending_limit <= 50 or not 1 <= args.batch_size <= 10:
        raise SystemExit("pending-limit and batch-size are outside safe bounds")

    if args.apply:
        if not args.expected_digest:
            raise SystemExit("--expected-digest is required with --apply")
        payload = apply_plan(
            json.loads(args.apply.read_text(encoding="utf-8")),
            expected_digest=args.expected_digest,
        )
    else:
        payload = build_plan(
            candidate_limit=args.candidate_limit,
            scan_limit=args.scan_limit,
            max_per_promise=args.max_per_promise,
            pending_limit=args.pending_limit,
            batch_size=args.batch_size,
            model=args.model,
        )
        if args.output:
            args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("NEXT_PROMISE_VERDICT_BATCH_BEGIN")
    print(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True))
    print("NEXT_PROMISE_VERDICT_BATCH_END")


if __name__ == "__main__":
    main()

