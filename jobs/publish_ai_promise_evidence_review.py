"""Publish only the strictly eligible decisions from an AI review artifact."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.civic_models import PromiseEvidenceReview  # noqa: E402
from models.database import SessionLocal  # noqa: E402


PUBLISHER_REVISION = "2026-12-07-ai-two-pass-v2"
EXPECTED_PERSON_ID = "ilhan_omar"
EXPECTED_PENDING_REVIEWED = 124
EXPECTED_AUTOMATION_ELIGIBLE = 54
ALLOWED_AUTOMATIC_CLASSES = {"supports", "contradicts", "irrelevant"}


def _validate_decision(item: dict) -> None:
    ai = item.get("ai") or {}
    analyst = ai.get("analyst") or {}
    verifier = ai.get("verifier") or {}
    classification = ai.get("classification")
    if not ai.get("automation_eligible"):
        raise ValueError(f"Item {item.get('item_id')} is not automation eligible")
    if classification not in ALLOWED_AUTOMATIC_CLASSES:
        raise ValueError(f"Item {item.get('item_id')} has unsafe class {classification}")
    if not ai.get("agreement") or analyst.get("classification") != verifier.get("classification"):
        raise ValueError(f"Item {item.get('item_id')} lacks two-pass agreement")
    if analyst.get("classification") != classification:
        raise ValueError(f"Item {item.get('item_id')} classification mismatch")
    if float(ai.get("confidence_floor") or 0) < 0.90:
        raise ValueError(f"Item {item.get('item_id')} confidence is below threshold")
    if ai.get("deterministic_gate"):
        raise ValueError(f"Item {item.get('item_id')} has a deterministic gate")
    if analyst.get("needs_human_review") or verifier.get("needs_human_review"):
        raise ValueError(f"Item {item.get('item_id')} was flagged for human review")
    if classification in {"supports", "contradicts"} and not (
        analyst.get("substantive_action") and verifier.get("substantive_action")
    ):
        raise ValueError(f"Item {item.get('item_id')} is not substantive")


def publish(input_path: Path, dry_run: bool = False) -> dict:
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    if payload.get("mode") != "dry_run_no_writes":
        raise ValueError("Artifact is not a no-write review")
    if payload.get("person_id") != EXPECTED_PERSON_ID:
        raise ValueError("Artifact person does not match")
    if int(payload.get("pending_reviewed") or 0) != EXPECTED_PENDING_REVIEWED:
        raise ValueError("Artifact does not contain the complete pending queue")
    if int(payload.get("automation_eligible") or 0) != EXPECTED_AUTOMATION_ELIGIBLE:
        raise ValueError("Artifact eligibility count changed")
    results = payload.get("results") or []
    decisions = [item for item in results if (item.get("ai") or {}).get("automation_eligible")]
    if len(decisions) != EXPECTED_AUTOMATION_ELIGIBLE:
        raise ValueError("Artifact decision count does not match")
    if len({str(item.get("item_id")) for item in decisions}) != len(decisions):
        raise ValueError("Artifact contains duplicate decisions")
    for item in decisions:
        _validate_decision(item)

    db = SessionLocal()
    try:
        rows = db.query(PromiseEvidenceReview).filter(
            PromiseEvidenceReview.person_id == EXPECTED_PERSON_ID
        ).all()
        before = Counter(row.review_status for row in rows)
        if before.get("pending", 0) == 70:
            existing = [row for row in rows if row.source_revision == PUBLISHER_REVISION]
            expected_ids = {int(item["item_id"]) for item in decisions}
            if len(existing) != EXPECTED_AUTOMATION_ELIGIBLE or {row.id for row in existing} != expected_ids:
                raise RuntimeError("Existing published revision does not match the approved artifact")
            result = {
                "mode": "already_published",
                "person_id": EXPECTED_PERSON_ID,
                "revision": PUBLISHER_REVISION,
                "decisions": len(existing),
                "classifications": {"supports": 23, "irrelevant": 31},
                "before": dict(sorted(before.items())),
                "after": dict(sorted(before.items())),
            }
            print("AI_PROMISE_EVIDENCE_PUBLISH_BEGIN")
            print(json.dumps(result, indent=2, sort_keys=True))
            print("AI_PROMISE_EVIDENCE_PUBLISH_END")
            return result
        if before.get("pending", 0) != EXPECTED_PENDING_REVIEWED:
            raise RuntimeError(f"Expected 124 pending rows before publish, found {before}")
        changed = Counter()
        now = datetime.now(timezone.utc)
        for item in decisions:
            review_id = int(item["item_id"])
            row = db.query(PromiseEvidenceReview).filter(
                PromiseEvidenceReview.id == review_id,
                PromiseEvidenceReview.person_id == EXPECTED_PERSON_ID,
            ).one()
            if row.review_status != "pending":
                raise RuntimeError(f"Review {review_id} is no longer pending")
            if row.evidence_key != item["evidence"]["evidence_key"]:
                raise RuntimeError(f"Review {review_id} evidence key changed")
            ai = item["ai"]
            classification = ai["classification"]
            if classification == "irrelevant":
                row.review_status = "rejected"
                row.disposition = "related"
            else:
                row.review_status = "approved"
                row.disposition = classification
            row.rationale = (
                f"Two-pass AI review ({PUBLISHER_REVISION}). "
                f"Analyst: {ai['analyst']['rationale']} "
                f"Verifier: {ai['verifier']['rationale']}"
            )[:3000]
            row.confidence = float(ai["confidence_floor"])
            row.reviewer = "ai-two-pass-v2"
            row.source_revision = PUBLISHER_REVISION
            row.reviewed_at = now
            changed[classification] += 1

        if dry_run:
            db.rollback()
            after = before.copy()
        else:
            db.commit()
            after_rows = db.query(PromiseEvidenceReview).filter(
                PromiseEvidenceReview.person_id == EXPECTED_PERSON_ID
            ).all()
            after = Counter(row.review_status for row in after_rows)
            if after.get("pending", 0) != 70:
                raise RuntimeError(f"Post-publish pending count is not 70: {after}")
        result = {
            "mode": "dry_run" if dry_run else "published",
            "person_id": EXPECTED_PERSON_ID,
            "revision": PUBLISHER_REVISION,
            "decisions": len(decisions),
            "classifications": dict(sorted(changed.items())),
            "before": dict(sorted(before.items())),
            "after": dict(sorted(after.items())),
        }
        print("AI_PROMISE_EVIDENCE_PUBLISH_BEGIN")
        print(json.dumps(result, indent=2, sort_keys=True))
        print("AI_PROMISE_EVIDENCE_PUBLISH_END")
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    publish(args.input, args.dry_run)


if __name__ == "__main__":
    main()

