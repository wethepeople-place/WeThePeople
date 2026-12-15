"""Backfill conservative promise statuses from approved legislative evidence.

This job intentionally separates a politician taking an aligned action from a
real-world policy outcome. Broad promises with approved supporting evidence can
move to ``in_progress``. A terminal ``fulfilled`` or ``broken`` verdict is only
eligible for a narrow, one-time promise (currently a specific vote or bill
introduction/sponsorship) whose approved evidence directly completes or
contradicts that action.

The default mode is review-only and writes a deterministic JSON plan. Applying
that plan requires its SHA-256 digest so database drift cannot silently change
the set of public verdicts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.civic_models import Promise, PromiseEvidenceReview  # noqa: E402
from models.database import SessionLocal  # noqa: E402
from services.forecast_promise_system_events import publish_promise_status_changed  # noqa: E402


BACKFILL_REVISION = "2026-12-15-conservative-verdict-v1"
MIN_CONFIDENCE = 0.90
ALLOWED_AI_REVIEWERS = {"ai-two-pass-v2"}
TERMINAL_STATUSES = {"fulfilled", "broken"}


@dataclass(frozen=True)
class VerdictProposal:
    promise_id: int
    person_id: str
    title: str
    previous_status: str
    proposed_status: str
    proposed_progress: int
    basis: str
    evidence_review_ids: tuple[int, ...]
    rationale: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "promise_id": self.promise_id,
            "person_id": self.person_id,
            "title": self.title,
            "previous_status": self.previous_status,
            "proposed_status": self.proposed_status,
            "proposed_progress": self.proposed_progress,
            "basis": self.basis,
            "evidence_review_ids": list(self.evidence_review_ids),
            "rationale": self.rationale,
        }


def _metadata(review: Any) -> dict[str, Any]:
    raw = getattr(review, "metadata_json", None)
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _trusted(review: Any) -> bool:
    if getattr(review, "review_status", None) != "approved":
        return False
    if getattr(review, "disposition", None) not in {"supports", "contradicts"}:
        return False
    if float(getattr(review, "confidence", 0) or 0) < MIN_CONFIDENCE:
        return False
    reviewer = str(getattr(review, "reviewer", "") or "").strip().lower()
    return (
        reviewer in ALLOWED_AI_REVIEWERS
        or reviewer.startswith("human:")
        or reviewer.startswith("editorial:")
    )


def _action_kind(title: str, reviews: Iterable[Any]) -> str | None:
    normalized = re.sub(r"\s+", " ", (title or "").strip().lower())
    evidence_types = {str(getattr(row, "evidence_type", "") or "").lower() for row in reviews}
    if re.match(r"^(vote|voted)\b", normalized) and "vote" in evidence_types:
        return "specific_vote"
    if re.match(r"^(introduce|reintroduce|sponsor|cosponsor|co-sponsor)\b", normalized) and "bill" in evidence_types:
        supporting_roles = {
            str(_metadata(row).get("role") or "").strip().lower()
            for row in reviews
            if getattr(row, "disposition", None) == "supports"
        }
        if supporting_roles & {"sponsor", "sponsored", "cosponsor", "co-sponsor", "cosponsored"}:
            return "specific_bill_action"
    return None


def propose_verdict(promise: Any, reviews: Iterable[Any]) -> VerdictProposal | None:
    """Return one conservative proposal, or ``None`` when evidence is insufficient."""
    if getattr(promise, "status", None) != "pending":
        return None
    trusted = [row for row in reviews if _trusted(row)]
    if not trusted:
        return None
    supporting = [row for row in trusted if row.disposition == "supports"]
    contradicting = [row for row in trusted if row.disposition == "contradicts"]
    if supporting and contradicting:
        return None

    action_kind = _action_kind(getattr(promise, "title", ""), trusted)
    if supporting:
        if action_kind:
            status = "fulfilled"
            progress = 100
            rationale = (
                "Approved official legislative evidence directly completes the narrow "
                f"{action_kind.replace('_', ' ')} promised."
            )
            basis = f"approved_{action_kind}_completion"
        else:
            status = "in_progress"
            progress = int(getattr(promise, "progress", 0) or 0)
            rationale = (
                "Approved official legislative action supports this broad promise, but "
                "does not by itself prove the promised real-world outcome was completed."
            )
            basis = "approved_supporting_legislative_action"
    elif contradicting and action_kind == "specific_vote":
        status = "broken"
        progress = 0
        rationale = "Approved official vote evidence directly contradicts the narrow vote promised."
        basis = "approved_specific_vote_contradiction"
    else:
        return None

    return VerdictProposal(
        promise_id=int(promise.id),
        person_id=str(promise.person_id),
        title=str(promise.title),
        previous_status=str(promise.status),
        proposed_status=status,
        proposed_progress=progress,
        basis=basis,
        evidence_review_ids=tuple(sorted(int(row.id) for row in supporting + contradicting)),
        rationale=rationale,
    )


def _digest(proposals: list[dict[str, Any]]) -> str:
    canonical = json.dumps(proposals, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_plan(db, *, limit: int, person_id: str | None = None) -> dict[str, Any]:
    query = db.query(Promise).filter(Promise.status == "pending")
    if person_id:
        query = query.filter(Promise.person_id == person_id)
    promises = query.order_by(Promise.id.asc()).all()
    proposals: list[VerdictProposal] = []
    for promise in promises:
        proposal = propose_verdict(promise, promise.evidence_reviews or [])
        if proposal:
            proposals.append(proposal)
        if len(proposals) >= limit:
            break
    rows = [proposal.as_dict() for proposal in proposals]
    return {
        "schema_version": 1,
        "revision": BACKFILL_REVISION,
        "mode": "review_only",
        "person_id": person_id,
        "proposal_count": len(rows),
        "status_counts": {
            status: sum(row["proposed_status"] == status for row in rows)
            for status in ("in_progress", "partially_fulfilled", "fulfilled", "broken")
        },
        "proposals": rows,
        "digest": _digest(rows),
    }


def apply_plan(db, plan: dict[str, Any], *, expected_digest: str) -> dict[str, Any]:
    proposals = plan.get("proposals") or []
    if plan.get("revision") != BACKFILL_REVISION or plan.get("mode") != "review_only":
        raise ValueError("Unsupported verdict plan")
    actual_digest = _digest(proposals)
    if actual_digest != plan.get("digest") or actual_digest != expected_digest:
        raise ValueError("Verdict plan digest mismatch")

    changed: list[dict[str, Any]] = []
    try:
        for row in proposals:
            promise = db.query(Promise).filter(Promise.id == int(row["promise_id"])).one()
            if promise.person_id != row["person_id"] or promise.title != row["title"]:
                raise RuntimeError(f"Promise identity changed for {promise.id}")
            if promise.status != row["previous_status"]:
                raise RuntimeError(f"Promise status changed for {promise.id}: {promise.status}")
            fresh = propose_verdict(promise, promise.evidence_reviews or [])
            if fresh is None or fresh.as_dict() != row:
                raise RuntimeError(f"Evidence changed for promise {promise.id}")

            previous_status = promise.status
            promise.status = row["proposed_status"]
            promise.progress = int(row["proposed_progress"])
            publish_promise_status_changed(db, promise, previous_status)
            changed.append({
                "promise_id": promise.id,
                "person_id": promise.person_id,
                "status": promise.status,
                "progress": promise.progress,
            })
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {
        "mode": "applied",
        "revision": BACKFILL_REVISION,
        "digest": actual_digest,
        "changed_count": len(changed),
        "changed": changed,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--person-id")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--apply", type=Path, help="Apply a previously generated JSON plan")
    parser.add_argument("--expected-digest")
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 500:
        raise SystemExit("--limit must be between 1 and 500")

    db = SessionLocal()
    try:
        if args.apply:
            if not args.expected_digest:
                raise SystemExit("--expected-digest is required with --apply")
            plan = json.loads(args.apply.read_text(encoding="utf-8"))
            result = apply_plan(db, plan, expected_digest=args.expected_digest)
        else:
            result = build_plan(db, limit=args.limit, person_id=args.person_id)
            if args.output:
                args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("PROMISE_VERDICT_BACKFILL_BEGIN")
        print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
        print("PROMISE_VERDICT_BACKFILL_END")
    finally:
        db.close()


if __name__ == "__main__":
    main()

