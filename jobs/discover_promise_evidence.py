"""Discover possible promise evidence without publishing it.

The scanner searches every sponsored/cosponsored bill and recorded vote for a
candidate. It creates pending review rows only. Keyword discovery never changes
a public score; an editor must approve a direction first.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.civic_models import Promise, PromiseEvidenceReview  # noqa: E402
from models.database import (  # noqa: E402
    Bill, MemberBillGroundTruth, MemberVote, SessionLocal, TrackedMember, Vote,
)


CATEGORY_TERMS = {
    "economy": ["tax relief", "salt", "state and local tax", "child tax credit", "social security tax", "tax on tips", "overtime tax", "income tax"],
    "social_welfare": ["social security", "medicare", "medicaid", "retirement benefits", "senior benefits"],
    "energy": ["energy cost", "energy prices", "indian point", "nuclear", "natural gas", "pipeline", "electric grid", "grid reliability", "electricity"],
    "public_safety": ["law enforcement", "police officer", "first responder", "public safety", "violent crime", "school threat", "crime"],
    "budget": ["waste", "fraud", "federal spending", "deficit", "budget reconciliation", "appropriation", "rescission", "government efficiency"],
    "veterans": ["veteran", "department of veterans", "military family", "toxic exposure", "va health", "veterans housing"],
    "immigration": ["border security", "immigration", "immigrant", "fentanyl trafficking", "legal immigration", "visa", "asylum", "border patrol"],
    "housing": ["housing affordability", "affordable housing", "homeownership", "home ownership", "housing supply", "rental voucher", "section 8", "mortgage"],
    "reproductive_rights": ["ivf", "in vitro fertilization", "contraception", "abortion", "fertility treatment", "reproductive"],
    "education": ["education", "school choice", "student loan", "parental rights", "career training", "college", "curriculum"],
    "guns": ["firearm", "gun", "background check", "safe storage", "red flag", "second amendment", "school safety"],
    "defense": ["national defense", "military readiness", "ukraine", "nato", "foreign service", "counterterrorism", "defense authorization"],
    "foreign_policy": ["israel", "antisemitism", "iran sanction", "abraham accords", "boycott israel", "hamas"],
    "environment": ["environment", "clean water", "clean air", "hudson river", "watershed", "climate resilience", "conservation", "pollution"],
    "healthcare": ["healthcare", "health care", "health insurance", "premium tax credit", "medical care", "hospital", "doctor", "cancer screening", "fertility treatment"],
    "lgbtq_rights": ["lgbtq", "transgender", "gender identity", "sexual orientation", "equality act", "conversion therapy", "gender affirming", "anti bullying"],
    "arts": ["national endowment for the arts", "national endowment for the humanities", "museum", "library services", "arts education", "music education", "cultural exchange"],
    "economic_justice": ["minimum wage", "paid family leave", "paid sick", "fair scheduling", "equal pay", "wage theft", "collective bargaining", "labor union", "overtime pay", "jobs guarantee"],
    "disability_rights": ["disability", "disabled", "idea full funding", "accessible housing", "subminimum wage", "air carrier access", "long covid", "social security disability", "blind"],
    "democracy": ["voting rights", "right to vote", "campaign finance", "dark money", "disclose act", "citizens united", "election day", "voter registration", "supreme court", "judicial ethics"],
    "infrastructure": ["infrastructure", "high speed rail", "public transit", "broadband", "clean water", "drinking water", "electric grid", "pedestrian", "net neutrality"],
    "criminal_justice": ["criminal justice", "private prison", "solitary confinement", "racial profiling", "mandatory minimum", "cannabis", "marijuana", "police misuse of force", "police brutality", "militarizing law enforcement"],
}


def normalize(value) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def matched_terms(text: str, terms: list[str]) -> list[str]:
    value = normalize(text)
    return [term for term in terms if normalize(term) in value]


def bill_text(bill: Bill) -> str:
    subjects = bill.subjects_json
    if isinstance(subjects, list):
        subjects = " ".join(str(item) for item in subjects)
    return " ".join([
        bill.title or "", bill.summary_text or "", bill.policy_area or "",
        subjects or "", bill.latest_action_text or "",
    ])


def bill_id_for_vote(vote: Vote) -> str | None:
    if not vote.related_bill_congress or not vote.related_bill_type or not vote.related_bill_number:
        return None
    return f"{vote.related_bill_type.lower()}{vote.related_bill_number}-{vote.related_bill_congress}"


def discover(person_id: str, max_per_promise: int = 12, dry_run: bool = False) -> dict:
    db = SessionLocal()
    try:
        member = db.query(TrackedMember).filter(TrackedMember.person_id == person_id).first()
        if not member:
            raise RuntimeError(f"Unknown tracked member: {person_id}")

        promises = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.status != "retired",
        ).all()
        relations = db.query(MemberBillGroundTruth, Bill).join(
            Bill, Bill.bill_id == MemberBillGroundTruth.bill_id,
        ).filter(MemberBillGroundTruth.bioguide_id == member.bioguide_id).all()
        member_votes = db.query(MemberVote, Vote).join(
            Vote, Vote.id == MemberVote.vote_id,
        ).filter(MemberVote.bioguide_id == member.bioguide_id).all()
        bills = {bill.bill_id: bill for _, bill in relations}

        created = 0
        existing = 0
        proposed_by_promise = defaultdict(int)

        for promise in promises:
            terms = CATEGORY_TERMS.get(promise.category or "", [])
            if not terms:
                continue

            candidates = []
            for relation, bill in relations:
                hits = matched_terms(bill_text(bill), terms)
                if not hits:
                    continue
                score = len(hits) * 4 + (4 if any(normalize(hit) in normalize(bill.title) for hit in hits) else 0)
                candidates.append((score, "bill", relation, bill, hits))

            for member_vote, vote in member_votes:
                related_bill_id = bill_id_for_vote(vote)
                bill = bills.get(related_bill_id) if related_bill_id else None
                text = " ".join([
                    vote.question or "", vote.ai_summary or "",
                    (bill.title or "") if bill else "", (bill.summary_text or "") if bill else "",
                ])
                hits = matched_terms(text, terms)
                if not hits:
                    continue
                score = len(hits) * 4 + (4 if bill and any(normalize(hit) in normalize(bill.title) for hit in hits) else 0)
                candidates.append((score, "vote", member_vote, vote, hits))

            candidates.sort(key=lambda row: (-row[0], row[1], getattr(row[3], "bill_id", getattr(row[3], "id", 0))))
            for score, evidence_type, relation, record, hits in candidates[:max_per_promise]:
                if evidence_type == "bill":
                    evidence_key = f"bill:{record.bill_id}"
                    bill_id = record.bill_id
                    vote_id = None
                    metadata = {"role": relation.role, "title": record.title, "matched_terms": hits}
                else:
                    evidence_key = f"vote:{record.id}"
                    bill_id = bill_id_for_vote(record)
                    vote_id = record.id
                    metadata = {
                        "position": relation.position,
                        "question": record.question,
                        "result": record.result,
                        "matched_terms": hits,
                    }

                review = db.query(PromiseEvidenceReview).filter(
                    PromiseEvidenceReview.promise_id == promise.id,
                    PromiseEvidenceReview.evidence_key == evidence_key,
                ).first()
                if review:
                    existing += 1
                    continue
                review = PromiseEvidenceReview(
                    promise_id=promise.id,
                    person_id=person_id,
                    evidence_type=evidence_type,
                    evidence_key=evidence_key,
                    bill_id=bill_id,
                    vote_id=vote_id,
                    review_status="pending",
                    disposition=None,
                    rationale="Discovered by topic matching; not eligible for scoring until editorial review.",
                    discovery_score=float(score),
                    confidence=None,
                    reviewer=None,
                    source_revision="promise-discovery-v1",
                    metadata_json=json.dumps(metadata, sort_keys=True),
                )
                db.add(review)
                created += 1
                proposed_by_promise[promise.category] += 1

        result = {
            "person_id": person_id,
            "promises_scanned": len(promises),
            "bill_relationships_scanned": len(relations),
            "votes_scanned": len(member_votes),
            "pending_created": created,
            "already_reviewed_or_pending": existing,
            "pending_by_category": dict(sorted(proposed_by_promise.items())),
            "dry_run": dry_run,
        }
        if dry_run:
            db.rollback()
        else:
            db.commit()
        print("PROMISE_EVIDENCE_DISCOVERY_BEGIN")
        print(json.dumps(result, indent=2, sort_keys=True))
        print("PROMISE_EVIDENCE_DISCOVERY_END")
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--person-id", required=True)
    parser.add_argument("--max-per-promise", type=int, default=12)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.max_per_promise < 1 or args.max_per_promise > 50:
        raise SystemExit("--max-per-promise must be between 1 and 50")
    discover(args.person_id, args.max_per_promise, args.dry_run)


if __name__ == "__main__":
    main()
