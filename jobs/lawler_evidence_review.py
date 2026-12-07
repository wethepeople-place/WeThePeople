"""Reviewed Lawler evidence decisions used by the accountability pipeline.

Discovery is intentionally permissive. These decisions are the editorial gate:
approved records may affect the public action assessment; rejected records are
retained so the same false positive is not repeatedly proposed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from models.civic_models import PromiseEvidenceReview
from models.database import Bill, MemberBillGroundTruth, MemberVote, Vote


BIOGUIDE_ID = "L000599"
REVIEWER = "wtp-editorial-review"
EVIDENCE_REVISION = "2026-12-07-lawler-evidence-v1"


def bill(category, bill_id, disposition, rationale, status="approved", confidence=0.95):
    return {
        "category": category, "evidence_type": "bill", "bill_id": bill_id,
        "review_status": status, "disposition": disposition, "rationale": rationale,
        "confidence": confidence,
    }


def vote(category, vote_id, bill_id, disposition, rationale, status="approved", confidence=0.95):
    return {
        "category": category, "evidence_type": "vote", "vote_id": vote_id,
        "bill_id": bill_id, "review_status": status, "disposition": disposition,
        "rationale": rationale, "confidence": confidence,
    }


LAWLER_EVIDENCE_REVIEWS = [
    bill("economy", "hr232-119", "supports", "Sponsored legislation to raise the SALT deduction cap and remove the marriage penalty."),
    bill("economy", "hr430-119", "supports", "Cosponsored legislation to repeal the SALT deduction cap."),
    bill("economy", "hr9750-119", "supports", "Sponsored tax relief for public-service retirement income."),
    vote("economy", 30, "hr9500-119", "supports", "Voted Yea on final passage of tax relief for fraud victims."),
    vote("economy", 117, "hjres142-119", "related", "The D.C. tax-conformity vote concerns tax policy but is not direct evidence of the family tax-relief promise.", "rejected", 0.80),

    bill("social_welfare", "hr842-119", "supports", "Cosponsored Medicare coverage for multi-cancer early-detection screening."),
    bill("social_welfare", "hr879-119", "supports", "Cosponsored a Medicare physician-payment stabilization bill."),
    bill("social_welfare", "hr500-119", "supports", "Cosponsored Medicare hearing-aid coverage."),
    vote("social_welfare", 261, "hres1438-119", "related", "A multi-bill rules vote is procedural and does not establish a clear position on Social Security protection.", "rejected", 0.99),
    vote("social_welfare", 265, "hres1438-119", "related", "Ordering the previous question is procedural, not a final Social Security policy decision.", "rejected", 0.99),

    bill("energy", "hr3668-119", "supports", "Cosponsored faster interagency review for natural-gas pipelines, matching the stated infrastructure policy."),
    bill("energy", "hr1047-119", "supports", "Cosponsored grid-reliability legislation."),
    bill("energy", "hr3978-119", "supports", "Cosponsored nuclear-fuel licensing legislation consistent with an all-of-the-above energy policy."),
    vote("energy", 327, "hr3978-119", "supports", "Voted Yea on final passage of the reviewed nuclear-energy bill."),

    bill("public_safety", "hr2853-119", "supports", "Cosponsored legislation expanding federal enforcement against organized retail crime."),
    bill("public_safety", "hr8564-119", "supports", "Cosponsored grants for recruiting, training, retaining, and equipping local law-enforcement officers."),
    bill("public_safety", "hr309-119", "supports", "Cosponsored law-enforcement remembrance and community-outreach legislation."),
    vote("public_safety", 158, "hr2853-119", "supports", "Voted Yea on final passage of the reviewed organized-retail-crime bill."),
    vote("public_safety", 185, "hconres96-119", "supports", "Voted Yea on a resolution expressing support for law-enforcement officers."),

    bill("budget", "hr3117-119", "supports", "Campaign-cited anti-fraud legislation was reviewed as advancing the spending-integrity promise."),
    bill("budget", "hr1-119", "supports", "Campaign-cited budget legislation was reviewed as advancing the stated fiscal policy."),
    bill("budget", "hr5552-119", "related", "Preventing shutdowns affects appropriations continuity but is not direct waste-and-fraud evidence.", "rejected", 0.90),
    vote("budget", 94, "hr7147-119", "related", "A general appropriations vote does not by itself prove reduced waste, fraud, or abuse.", "rejected", 0.95),
    vote("budget", 17, "hr6500-119", "related", "A continuing-appropriations vote is too broad to score the anti-waste promise.", "rejected", 0.95),

    bill("veterans", "hr224-119", "supports", "Cosponsored enacted housing-support legislation for disabled veterans."),
    bill("veterans", "hr210-119", "supports", "Cosponsored expanded Department of Veterans Affairs dental care."),
    bill("veterans", "hr740-119", "supports", "Cosponsored legislation expanding veterans' access to community care."),
    vote("veterans", 194, "hr8469-119", "supports", "Voted Yea on final passage of Veterans Affairs and military-construction appropriations."),

    bill("immigration", "hr1337-119", "supports", "Cosponsored expansion of a lawful specialty-worker visa pathway."),
    bill("immigration", "hr4070-119", "supports", "Cosponsored a border-security threat assessment and strategy."),
    bill("immigration", "hr5260-119", "supports", "Cosponsored pay protection for Border Patrol and customs agents during funding lapses."),
    vote("immigration", 244, "s2-119", "supports", "Voted Aye on final passage of border-security funding legislation."),
    vote("immigration", 243, "s2-119", "related", "The motion-to-commit vote is procedural and is excluded from the directional score.", "rejected", 0.99),

    bill("housing", "hr10096-119", "supports", "Sponsored a bipartisan task force to quantify the effects of the affordable-housing crisis."),
    bill("housing", "hr10053-119", "supports", "Sponsored down-payment assistance for qualifying public employees."),
    bill("housing", "hr7402-119", "supports", "Cosponsored homeownership legislation."),
    vote("housing", 15, "s723-119", "supports", "Voted Yea on final passage of legislation facilitating homeownership on tribal trust land."),

    bill("reproductive_rights", "hr6797-119", "supports", "Cosponsored IVF access legislation for military families."),
    vote("reproductive_rights", 102, "hr6359-119", "related", "A motion to recommit on pregnant-student information is not direct IVF or abortion-common-ground evidence.", "rejected", 0.95),
    vote("reproductive_rights", 103, "hr6359-119", "related", "The pregnant-student information bill is related to pregnancy policy but does not directly test the IVF promise.", "rejected", 0.90),

    bill("education", "hr4588-119", "supports", "Cosponsored grants for construction and manufacturing apprenticeship colleges."),
    bill("education", "hr768-119", "supports", "Cosponsored Holocaust-education legislation."),
    bill("education", "hres1023-119", "supports", "Cosponsored a resolution supporting National School Choice Week."),
    vote("education", 133, "hres1224-119", "related", "A multi-bill rules vote is procedural and excluded from the education assessment.", "rejected", 0.99),

    bill("guns", "hr2577-119", "supports", "Cosponsored school-safety planning legislation consistent with the promise's safety component."),
    vote("guns", 134, "hr2189-119", "related", "The less-than-lethal-device bill is relevant to firearms law but does not directly test the stated balance of safeguards and ownership rights.", "rejected", 0.85),
    vote("guns", 236, "hres1423-119", "related", "A multi-bill rules vote is procedural and excluded from the gun-policy score.", "rejected", 0.99),

    bill("defense", "hr9086-119", "supports", "Sponsored Foreign Service modernization legislation tied to diplomatic readiness."),
    bill("defense", "hr5148-119", "supports", "Sponsored legislation improving counterterrorism coordination."),
    vote("defense", 269, "hr8800-119", "supports", "Voted Yea on final passage of the FY2027 National Defense Authorization Act."),
    vote("defense", 224, "hr2913-119", "supports", "Voted Yea on final passage of the Ukraine Support Act."),
    vote("defense", 300, "hr8800-119", "related", "A motion to recommit is procedural and excluded from the final-passage assessment.", "rejected", 0.99),

    bill("foreign_policy", "hr4335-119", "supports", "Sponsored the Abraham Accords Defense Against Terror Act."),
    bill("foreign_policy", "hr2012-119", "supports", "Cosponsored congressional oversight of Iran sanctions relief."),
    bill("foreign_policy", "hres413-119", "supports", "Cosponsored a resolution condemning Hamas and demanding hostage release."),
    vote("foreign_policy", 180, "hres1251-119", "supports", "Voted Yea on a resolution calling on leaders to counter antisemitism."),

    bill("environment", "hr3862-119", "supports", "Cosponsored clean-water infrastructure financing legislation."),
    bill("environment", "hr3962-119", "supports", "Cosponsored reauthorization of National Estuary Program grants."),
    bill("environment", "hjres75-119", "contradicts", "Cosponsored a resolution eliminating more stringent commercial-refrigeration energy-conservation standards."),
    vote("environment", 313, "hjres213-119", "contradicts", "Voted Yea on final passage disapproving California harbor-craft pollution standards."),
    vote("environment", 98, "hres1189-119", "related", "A multi-bill rules vote is procedural and excluded from the environmental score.", "rejected", 0.99),

    bill("healthcare", "hr6178-119", "supports", "Cosponsored coverage without prior authorization for annual lung-cancer screening."),
    bill("healthcare", "hr935-119", "supports", "Cosponsored grants to expand and innovate the healthcare workforce."),
    bill("healthcare", "hr5347-119", "supports", "Cosponsored Medicare Shared Savings Program flexibility legislation."),
    vote("healthcare", 251, "hr4541-119", "supports", "Voted Yea on final passage reauthorizing breast- and cervical-cancer education programs."),
]


def validate_reviews() -> None:
    seen = set()
    valid_categories = {row["category"] for row in LAWLER_EVIDENCE_REVIEWS}
    assert len(valid_categories) == 15
    for row in LAWLER_EVIDENCE_REVIEWS:
        assert row["review_status"] in {"approved", "rejected"}
        assert row["disposition"] in {"supports", "contradicts", "related"}
        key = (row["category"], row["evidence_type"], row.get("vote_id") or row["bill_id"])
        assert key not in seen
        seen.add(key)
        if row["review_status"] == "approved":
            assert row["disposition"] in {"supports", "contradicts", "related"}


def _bill_id_for_vote(vote_row: Vote) -> str | None:
    if not vote_row.related_bill_congress or not vote_row.related_bill_type or not vote_row.related_bill_number:
        return None
    return f"{vote_row.related_bill_type.lower()}{vote_row.related_bill_number}-{vote_row.related_bill_congress}"


def seed_reviewed_evidence(db, promises_by_category: dict, person_id: str) -> dict:
    validate_reviews()
    now = datetime.now(timezone.utc)
    resolved = 0
    unresolved = []
    approved = 0
    rejected = 0

    for decision in LAWLER_EVIDENCE_REVIEWS:
        promise = promises_by_category[decision["category"]]
        metadata = {}
        vote_id = decision.get("vote_id")
        bill_id = decision["bill_id"].lower()

        if decision["evidence_type"] == "bill":
            relation = db.query(MemberBillGroundTruth).filter(
                MemberBillGroundTruth.bioguide_id == BIOGUIDE_ID,
                MemberBillGroundTruth.bill_id == bill_id,
            ).first()
            bill_row = db.query(Bill).filter(Bill.bill_id == bill_id).first()
            if not relation or not bill_row:
                unresolved.append(f"bill:{bill_id}")
                continue
            evidence_key = f"bill:{bill_id}"
            metadata = {"role": relation.role, "title": bill_row.title}
        else:
            member_vote = db.query(MemberVote).filter(
                MemberVote.bioguide_id == BIOGUIDE_ID,
                MemberVote.vote_id == vote_id,
            ).first()
            vote_row = db.query(Vote).filter(Vote.id == vote_id).first()
            if not member_vote or not vote_row or _bill_id_for_vote(vote_row) != bill_id:
                unresolved.append(f"vote:{vote_id}:{bill_id}")
                continue
            evidence_key = f"vote:{vote_id}"
            metadata = {
                "position": member_vote.position,
                "question": vote_row.question,
                "result": vote_row.result,
            }

        review = db.query(PromiseEvidenceReview).filter(
            PromiseEvidenceReview.promise_id == promise.id,
            PromiseEvidenceReview.evidence_key == evidence_key,
        ).first()
        if not review:
            review = PromiseEvidenceReview(
                promise_id=promise.id,
                person_id=person_id,
                evidence_type=decision["evidence_type"],
                evidence_key=evidence_key,
            )
            db.add(review)

        review.bill_id = bill_id
        review.vote_id = vote_id
        review.review_status = decision["review_status"]
        review.disposition = decision["disposition"]
        review.rationale = decision["rationale"]
        review.discovery_score = 100.0
        review.confidence = decision["confidence"]
        review.reviewer = REVIEWER
        review.source_revision = EVIDENCE_REVISION
        review.metadata_json = json.dumps(metadata, sort_keys=True)
        review.reviewed_at = now
        resolved += 1
        if review.review_status == "approved":
            approved += 1
        else:
            rejected += 1

    return {
        "resolved": resolved,
        "approved": approved,
        "rejected": rejected,
        "unresolved": unresolved,
        "revision": EVIDENCE_REVISION,
    }
