"""Dry-run evaluation of AI-assisted promise evidence review.

This job never writes review decisions. It compares AI classifications with a
stratified sample of existing editorial decisions, then classifies a separate
sample of pending evidence for inspection.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.civic_models import Promise, PromiseEvidenceReview  # noqa: E402
from models.database import (  # noqa: E402
    Bill, MemberBillGroundTruth, MemberVote, SessionLocal, TrackedMember, Vote,
)


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1-mini"
VALID_CLASSES = {"supports", "contradicts", "related", "irrelevant"}

SYSTEM_PROMPT = """You are a nonpartisan evidence editor checking whether a legislator's
bill sponsorship or recorded vote is evidence about a specific campaign promise.

Classify each item independently:
- supports: the member took a substantive action advancing the stated promise.
- contradicts: the member took a substantive action opposing the stated promise.
- related: genuinely relevant context, but too procedural, ambiguous, incomplete,
  or indirect to prove support or contradiction.
- irrelevant: keyword overlap or subject similarity does not actually address the promise.

Rules:
- Sponsorship/cosponsorship is evidence of legislative action, not proof of policy outcome.
- Interpret a Yea/Nay vote relative to what the measure would do; do not assume Yea=support.
- Rules, previous-question motions, recommittal motions, and amendments without enough text
  are normally related or irrelevant, not supports/contradicts.
- A bill or vote can be on the same broad topic and still be irrelevant to the exact promise.
- Prefer needs_human_review=true for ambiguity, missing measure text, or confidence below .80.
- Base the answer only on the supplied record. Keep rationales short and factual.
"""

VERIFIER_PROMPT = """You are the independent second-pass auditor for a nonpartisan civic
evidence system. Classify every record from scratch; you are not shown another review.

Use exactly these classes:
- supports: a substantive member action clearly advances the exact promise.
- contradicts: a substantive member action clearly works against the exact promise.
- related: relevant, but procedural, ambiguous, indirect, or missing enough measure text.
- irrelevant: only broad-topic or keyword overlap; it does not address the exact promise.

Be especially alert to false positives. Sponsorship is an action but not an enacted outcome.
For votes, interpret Yea/Nay against the measure's policy direction. A rule, previous-question
motion, recommittal motion, or poorly described amendment is not directional evidence.
Set needs_human_review=true whenever the direction or underlying policy cannot be established
from the supplied record. Keep the rationale short and factual.
"""

PROCEDURAL_PATTERNS = (
    "previous question",
    "motion to recommit",
    "motion to adjourn",
    "on ordering",
    "providing for consideration",
    "on agreeing to the resolution",
    "on the rule",
)


def _snapshot(db, person_id: str) -> dict:
    reviews = db.query(PromiseEvidenceReview).filter(
        PromiseEvidenceReview.person_id == person_id
    ).all()
    promises = db.query(Promise).filter(
        Promise.person_id == person_id, Promise.status != "retired"
    ).all()
    return {
        "review_statuses": dict(sorted(Counter(row.review_status for row in reviews).items())),
        "dispositions": dict(sorted(Counter(row.disposition or "null" for row in reviews).items())),
        "promise_statuses": dict(sorted(Counter(row.status for row in promises).items())),
        "review_count": len(reviews),
        "promise_count": len(promises),
    }


def _stratified(rows: list[PromiseEvidenceReview], limit: int) -> list[PromiseEvidenceReview]:
    buckets: dict[tuple[str, str], deque] = defaultdict(deque)
    for row in sorted(rows, key=lambda r: (r.promise.category or "", r.evidence_type, r.id)):
        buckets[(row.promise.category or "other", row.evidence_type)].append(row)
    selected = []
    keys = sorted(buckets)
    while keys and len(selected) < limit:
        remaining = []
        for key in keys:
            if len(selected) >= limit:
                break
            if buckets[key]:
                selected.append(buckets[key].popleft())
            if buckets[key]:
                remaining.append(key)
        keys = remaining
    return selected


def _gold_sample(rows: list[PromiseEvidenceReview], limit: int) -> list[PromiseEvidenceReview]:
    rejected = [row for row in rows if row.review_status == "rejected"]
    approved = [row for row in rows if row.review_status == "approved"]
    selected = _stratified(rejected, min(len(rejected), limit))
    selected_ids = {row.id for row in selected}
    for row in _stratified(approved, max(0, limit - len(selected))):
        if row.id not in selected_ids:
            selected.append(row)
    return selected[:limit]


def _related_bill_id(vote: Vote) -> str | None:
    if not vote.related_bill_congress or not vote.related_bill_type or not vote.related_bill_number:
        return None
    return f"{vote.related_bill_type.lower()}{vote.related_bill_number}-{vote.related_bill_congress}"


def _clip(value, limit=1600) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _deterministic_gate(item: dict) -> str | None:
    """Return why an item cannot be auto-decided, without assigning direction."""
    evidence = item["evidence"]
    if evidence["type"] == "bill":
        if not evidence.get("title"):
            return "missing_bill_title"
        if not evidence.get("summary") and not evidence.get("latest_action"):
            return "insufficient_bill_text"
        return None
    question = str(evidence.get("question") or "").lower()
    if any(pattern in question for pattern in PROCEDURAL_PATTERNS):
        return "procedural_vote"
    if not evidence.get("bill_title") and not evidence.get("bill_summary") and not evidence.get("vote_summary"):
        return "insufficient_vote_context"
    if not evidence.get("member_position"):
        return "missing_member_position"
    return None


def _record(db, member: TrackedMember, row: PromiseEvidenceReview, set_name: str) -> dict:
    evidence = {"type": row.evidence_type, "evidence_key": row.evidence_key}
    if row.evidence_type == "bill":
        bill = db.query(Bill).filter(Bill.bill_id == row.bill_id).first()
        relation = db.query(MemberBillGroundTruth).filter(
            MemberBillGroundTruth.bioguide_id == member.bioguide_id,
            MemberBillGroundTruth.bill_id == row.bill_id,
        ).first()
        evidence.update({
            "member_action": relation.role if relation else None,
            "bill_id": row.bill_id,
            "title": _clip(bill.title if bill else None, 700),
            "summary": _clip(bill.summary_text if bill else None),
            "policy_area": bill.policy_area if bill else None,
            "status": bill.status_bucket if bill else None,
            "latest_action": _clip(bill.latest_action_text if bill else None, 500),
        })
    else:
        vote = db.query(Vote).filter(Vote.id == row.vote_id).first()
        member_vote = db.query(MemberVote).filter(
            MemberVote.vote_id == row.vote_id,
            MemberVote.bioguide_id == member.bioguide_id,
        ).first()
        bill_id = _related_bill_id(vote) if vote else row.bill_id
        bill = db.query(Bill).filter(Bill.bill_id == bill_id).first() if bill_id else None
        evidence.update({
            "member_position": member_vote.position if member_vote else None,
            "vote_id": row.vote_id,
            "question": _clip(vote.question if vote else None, 700),
            "result": vote.result if vote else None,
            "vote_date": str(vote.vote_date) if vote and vote.vote_date else None,
            "related_bill_id": bill_id,
            "bill_title": _clip(bill.title if bill else None, 700),
            "bill_summary": _clip(bill.summary_text if bill else None),
            "vote_summary": _clip(vote.ai_summary if vote else None),
        })
    return {
        "item_id": str(row.id),
        "set": set_name,
        "promise": {
            "title": row.promise.title,
            "description": _clip(row.promise.description, 1400),
            "category": row.promise.category,
        },
        "evidence": evidence,
        "discovery_score": row.discovery_score,
    }


def _review_batch(items: list[dict], api_key: str, model: str, system_prompt: str) -> list[dict]:
    schema = {
        "name": "promise_evidence_reviews",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "reviews": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "item_id": {"type": "string"},
                            "classification": {"type": "string", "enum": sorted(VALID_CLASSES)},
                            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                            "substantive_action": {"type": "boolean"},
                            "needs_human_review": {"type": "boolean"},
                            "rationale": {"type": "string"},
                        },
                        "required": ["item_id", "classification", "confidence", "substantive_action", "needs_human_review", "rationale"],
                    },
                }
            },
            "required": ["reviews"],
        },
    }
    response = requests.post(
        OPENROUTER_URL,
        timeout=120,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://wethepeople.place",
            "X-Title": "WeThePeople Promise Evidence Dry Run",
        },
        json={
            "model": model,
            "temperature": 0,
            "max_completion_tokens": 5000,
            "response_format": {"type": "json_schema", "json_schema": schema},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps({"items": items}, ensure_ascii=False)},
            ],
        },
    )
    response.raise_for_status()
    raw = response.json()["choices"][0]["message"]["content"]
    if isinstance(raw, list):
        raw = "".join(part.get("text", "") for part in raw if isinstance(part, dict))
    raw = str(raw).strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I)
    result = json.loads(raw).get("reviews") or []
    expected = {item["item_id"] for item in items}
    returned = {str(item.get("item_id")) for item in result}
    if returned != expected:
        raise RuntimeError(f"AI returned wrong item ids: missing={expected-returned}, extra={returned-expected}")
    return result


def _reconcile(item: dict, analyst: dict, verifier: dict) -> dict:
    gate = _deterministic_gate(item)
    agreement = analyst["classification"] == verifier["classification"]
    classification = analyst["classification"] if agreement else "needs_human_review"
    confidence_floor = min(float(analyst["confidence"]), float(verifier["confidence"]))
    directional = classification in {"supports", "contradicts"}
    substantive = bool(analyst["substantive_action"] and verifier["substantive_action"])
    automation_eligible = bool(
        not gate
        and agreement
        and classification in {"supports", "contradicts", "irrelevant"}
        and confidence_floor >= 0.90
        and not analyst["needs_human_review"]
        and not verifier["needs_human_review"]
        and (not directional or substantive)
    )
    return {
        "classification": classification,
        "agreement": agreement,
        "confidence_floor": confidence_floor,
        "deterministic_gate": gate,
        "automation_eligible": automation_eligible,
        "needs_human_review": not automation_eligible,
        "analyst": analyst,
        "verifier": verifier,
    }


def run(person_id: str, gold_limit: int, pending_limit: int, pending_offset: int, batch_size: int, output: Path, model: str) -> dict:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is required")
    db = SessionLocal()
    try:
        member = db.query(TrackedMember).filter(TrackedMember.person_id == person_id).one()
        before = _snapshot(db, person_id)
        reviewed = db.query(PromiseEvidenceReview).join(Promise).filter(
            PromiseEvidenceReview.person_id == person_id,
            PromiseEvidenceReview.review_status.in_(["approved", "rejected"]),
        ).all()
        pending = db.query(PromiseEvidenceReview).join(Promise).filter(
            PromiseEvidenceReview.person_id == person_id,
            PromiseEvidenceReview.review_status == "pending",
        ).all()
        gold_rows = _gold_sample(reviewed, gold_limit)
        pending_order = _stratified(pending, len(pending))
        pending_rows = pending_order[pending_offset:pending_offset + pending_limit]
        gold_items = [_record(db, member, row, "gold") for row in gold_rows]
        pending_items = [_record(db, member, row, "pending") for row in pending_rows]
        all_items = gold_items + pending_items
        analyst_predictions = []
        verifier_predictions = []
        for start in range(0, len(all_items), batch_size):
            batch = all_items[start:start + batch_size]
            analyst_predictions.extend(_review_batch(batch, api_key, model, SYSTEM_PROMPT))
            verifier_predictions.extend(_review_batch(batch, api_key, model, VERIFIER_PROMPT))
        analyst_by_id = {str(item["item_id"]): item for item in analyst_predictions}
        verifier_by_id = {str(item["item_id"]): item for item in verifier_predictions}

        gold_results = []
        for row, item in zip(gold_rows, gold_items):
            decision = _reconcile(item, analyst_by_id[str(row.id)], verifier_by_id[str(row.id)])
            truth = row.disposition if row.review_status == "approved" else "irrelevant"
            gold_results.append({
                **item,
                "human_review_status": row.review_status,
                "human_classification": truth,
                "human_rationale": row.rationale,
                "ai": decision,
                "exact_agreement": decision["classification"] == truth,
            })
        pending_results = [
            {**item, "ai": _reconcile(item, analyst_by_id[item["item_id"]], verifier_by_id[item["item_id"]])}
            for item in pending_items
        ]
        exact = sum(item["exact_agreement"] for item in gold_results)
        automated_gold = [item for item in gold_results if item["ai"]["automation_eligible"]]
        automated_exact = sum(item["exact_agreement"] for item in automated_gold)
        automated_pending = [item for item in pending_results if item["ai"]["automation_eligible"]]
        gold_disagreements = [
            {
                "item_id": item["item_id"],
                "promise": item["promise"]["title"],
                "evidence_key": item["evidence"]["evidence_key"],
                "human": item["human_classification"],
                "analyst": item["ai"]["analyst"]["classification"],
                "verifier": item["ai"]["verifier"]["classification"],
                "final": item["ai"]["classification"],
                "gate": item["ai"]["deterministic_gate"],
                "automation_eligible": item["ai"]["automation_eligible"],
            }
            for item in gold_results if not item["exact_agreement"]
        ]
        pending_auto_candidates = [
            {
                "item_id": item["item_id"],
                "promise": item["promise"]["title"],
                "evidence_key": item["evidence"]["evidence_key"],
                "classification": item["ai"]["classification"],
                "confidence_floor": item["ai"]["confidence_floor"],
            }
            for item in automated_pending
        ]
        after = _snapshot(db, person_id)
        if after != before:
            raise RuntimeError(f"Dry run changed database snapshot: before={before}, after={after}")
        payload = {
            "schema_version": 2,
            "mode": "dry_run_no_writes",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "person_id": person_id,
            "model": model,
            "pending_offset": pending_offset,
            "database_writes": 0,
            "database_snapshot_before": before,
            "database_snapshot_after": after,
            "gold_metrics": {
                "sample_size": len(gold_results),
                "exact_agreement_count": exact,
                "exact_agreement_rate": round(exact / len(gold_results), 4) if gold_results else None,
                "automation_eligible_count": len(automated_gold),
                "automation_coverage": round(len(automated_gold) / len(gold_results), 4) if gold_results else None,
                "automation_exact_count": automated_exact,
                "automation_precision": round(automated_exact / len(automated_gold), 4) if automated_gold else None,
                "automated_false_contradictions": sum(
                    item["ai"]["classification"] == "contradicts" and item["human_classification"] != "contradicts"
                    for item in automated_gold
                ),
                "ai_classifications": dict(sorted(Counter(item["ai"]["classification"] for item in gold_results).items())),
                "human_classifications": dict(sorted(Counter(item["human_classification"] for item in gold_results).items())),
                "human_review_required": sum(item["ai"]["needs_human_review"] for item in gold_results),
                "deterministic_gates": dict(sorted(Counter(item["ai"]["deterministic_gate"] for item in gold_results if item["ai"]["deterministic_gate"]).items())),
            },
            "pending_metrics": {
                "sample_size": len(pending_results),
                "ai_classifications": dict(sorted(Counter(item["ai"]["classification"] for item in pending_results).items())),
                "automation_eligible_count": len(automated_pending),
                "estimated_queue_reduction": round(len(automated_pending) / len(pending_results), 4) if pending_results else None,
                "human_review_required": sum(item["ai"]["needs_human_review"] for item in pending_results),
                "deterministic_gates": dict(sorted(Counter(item["ai"]["deterministic_gate"] for item in pending_results if item["ai"]["deterministic_gate"]).items())),
            },
            "gold_disagreements": gold_disagreements,
            "pending_auto_candidates": pending_auto_candidates,
            "gold_results": gold_results,
            "pending_results": pending_results,
        }
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("AI_PROMISE_REVIEW_TEST_BEGIN")
        print(json.dumps({
            "mode": payload["mode"],
            "database_writes": 0,
            "gold_metrics": payload["gold_metrics"],
            "pending_metrics": payload["pending_metrics"],
            "gold_disagreements": payload["gold_disagreements"],
            "pending_auto_candidates": payload["pending_auto_candidates"],
        }, indent=2))
        print("AI_PROMISE_REVIEW_TEST_END")
        return payload
    finally:
        db.rollback()
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--person-id", default="ilhan_omar")
    parser.add_argument("--gold-limit", type=int, default=20)
    parser.add_argument("--pending-limit", type=int, default=20)
    parser.add_argument("--pending-offset", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--model", default=os.environ.get("PROMISE_EVIDENCE_REVIEW_MODEL", DEFAULT_MODEL))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.gold_limit < 0 or args.pending_offset < 0:
        raise SystemExit("gold limit and pending offset cannot be negative")
    if args.pending_limit < 1 or args.batch_size < 1:
        raise SystemExit("pending limit and batch size must be positive")
    run(args.person_id, args.gold_limit, args.pending_limit, args.pending_offset, args.batch_size, args.output, args.model)


if __name__ == "__main__":
    main()

