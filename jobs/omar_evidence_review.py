"""Reviewed Ilhan Omar evidence decisions for the promise accountability pipeline.

Discovery is intentionally permissive. These decisions are the editorial gate:
only approved bills and votes may affect the public action assessment. Rejected
records remain visible to the pipeline so procedural or weak matches are not
repeatedly proposed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from models.civic_models import PromiseEvidenceReview
from models.database import Bill, MemberBillGroundTruth, MemberVote, Vote


BIOGUIDE_ID = "O000173"
REVIEWER = "wtp-editorial-review"
EVIDENCE_REVISION = "2026-12-07-omar-evidence-v1"


def bill(category, bill_id, disposition, rationale, status="approved", confidence=0.95):
    return {
        "category": category,
        "evidence_type": "bill",
        "bill_id": bill_id,
        "review_status": status,
        "disposition": disposition,
        "rationale": rationale,
        "confidence": confidence,
    }


def vote(category, vote_id, bill_id, disposition, rationale, status="approved", confidence=0.95):
    return {
        "category": category,
        "evidence_type": "vote",
        "vote_id": vote_id,
        "bill_id": bill_id,
        "review_status": status,
        "disposition": disposition,
        "rationale": rationale,
        "confidence": confidence,
    }


OMAR_EVIDENCE_REVIEWS = [
    bill("lgbtq_rights", "hr15-119", "supports", "Cosponsored the Equality Act, directly advancing federal protections against LGBTQIA+ discrimination."),
    bill("lgbtq_rights", "hres1058-119", "supports", "Cosponsored a Transgender Bill of Rights covering medical care, shelter, safety, and economic security."),
    bill("lgbtq_rights", "hr5434-119", "supports", "Cosponsored legislation protecting specialized 988 crisis support for LGBTQIA+ youth."),

    bill("immigration", "hr630-119", "supports", "Sponsored the Neighbors Not Enemies Act to repeal wartime removal authority."),
    bill("immigration", "hr11056-119", "supports", "Cosponsored protections and work authorization for immigrant workers reporting labor violations."),
    bill("immigration", "hr924-119", "supports", "Cosponsored the NO BAN Act to limit nationality- and religion-based entry restrictions."),
    vote("immigration", 44, "hr1689-119", "supports", "Voted Yea on final passage of legislation granting Haiti temporary protected status."),

    bill("arts", "hr1330-119", "supports", "Cosponsored legislation establishing a Smithsonian National Museum of the American Latino."),
    bill("arts", "hres1368-119", "supports", "Cosponsored a resolution recognizing Black Music Month and cultural contributions."),
    bill("arts", "hres61-119", "supports", "Cosponsored recognition of Muslim-American heritage and culture."),

    bill("economic_justice", "hr9458-119", "supports", "Cosponsored the Wage Theft Prevention and Wage Recovery Act."),
    bill("economic_justice", "hr5408-119", "supports", "Cosponsored the Faster Labor Contracts Act to strengthen first-contract bargaining."),
    bill("economic_justice", "hr8868-119", "supports", "Cosponsored the Restoring Overtime Pay Act."),
    bill("economic_justice", "hr8612-119", "supports", "Cosponsored the Reward Work Act, consistent with worker power and broad-based economic gains."),

    bill("reproductive_rights", "hr12-119", "supports", "Cosponsored the Women's Health Protection Act."),
    bill("reproductive_rights", "hr999-119", "supports", "Cosponsored the Right to Contraception Act."),
    bill("reproductive_rights", "hr7973-119", "supports", "Cosponsored the Momnibus Act addressing maternal health and mortality."),
    vote("reproductive_rights", 103, "hr6359-119", "related", "The Pregnant Students' Rights Act concerns pregnancy resources but does not directly test abortion, contraception, or IVF access.", "rejected", 0.90),

    bill("disability_rights", "hr2598-119", "supports", "Cosponsored the IDEA Full Funding Act to support students with disabilities."),
    bill("disability_rights", "hr1175-119", "supports", "Cosponsored legislation improving work incentives for blind Social Security beneficiaries."),
    bill("disability_rights", "hr2102-119", "supports", "Cosponsored disability-retirement legislation for combat-injured veterans."),

    bill("environment", "hr4714-119", "supports", "Sponsored the End Polluter Welfare Act to end fossil-fuel subsidies and increase polluter accountability."),
    bill("environment", "hr1135-119", "supports", "Cosponsored the Polluters Pay Climate Fund Act."),
    bill("environment", "hr576-119", "supports", "Cosponsored legislation codifying a government-wide environmental-justice program."),
    vote("environment", 313, "hjres213-119", "supports", "Voted Nay on final passage of a resolution overturning California harbor-craft pollution standards."),
    vote("environment", 170, "hr6422-119", "supports", "Voted Yea on final passage of clean-water protection and restoration legislation."),

    bill("healthcare", "hr3069-119", "supports", "Cosponsored the Medicare for All Act."),
    bill("healthcare", "hr9544-119", "supports", "Cosponsored the Save MEDICARE Act."),
    bill("healthcare", "hr3514-119", "supports", "Cosponsored legislation improving timely access to care under Medicare Advantage."),
    vote("healthcare", 329, "hr4464-119", "supports", "Voted Yea on final passage of the Preventive Health Savings Act."),

    bill("housing", "hr8988-119", "supports", "Sponsored tax incentives for preserving resident-controlled manufactured-housing communities."),
    bill("housing", "hr10063-119", "supports", "Cosponsored the Green New Deal for Public Housing Act."),
    bill("housing", "hr9540-119", "supports", "Cosponsored the Community Housing Act to expand affordable housing."),
    vote("housing", 245, "hr6644-119", "supports", "Voted Yea on final passage of the 21st Century ROAD to Housing Act."),

    bill("education", "hr8798-119", "supports", "Sponsored the Universal School Meals Program Act."),
    bill("education", "hr5655-119", "supports", "Sponsored the No Shame at School Act to protect students from meal-debt stigma."),
    bill("education", "hr9414-119", "supports", "Cosponsored Pell Grant preservation and expansion legislation."),
    bill("education", "hr9289-119", "supports", "Cosponsored the Keep Public Funds in Public Schools Act."),
    vote("education", 237, "hr7892-119", "related", "The FAFSA identity-fraud bill is education-adjacent but does not test the promise of universal public education access.", "rejected", 0.92),

    bill("democracy", "hr9437-119", "supports", "Cosponsored the Right to Vote Act."),
    bill("democracy", "hr7802-119", "supports", "Cosponsored the DISCLOSE Act to increase campaign-finance transparency."),
    bill("democracy", "hjres54-119", "supports", "Cosponsored a constitutional amendment limiting corporate political rights and requiring campaign-spending disclosure."),
    bill("democracy", "hr1074-119", "supports", "Cosponsored Supreme Court term-limit and regular-appointment legislation."),

    bill("guns", "hr18-119", "supports", "Cosponsored universal background-check legislation."),
    bill("guns", "hr3115-119", "supports", "Cosponsored the Assault Weapons Ban of 2025."),
    bill("guns", "hr7599-119", "supports", "Cosponsored federal extreme-risk protection order legislation."),
    bill("guns", "hr4821-119", "supports", "Cosponsored federal research on gun-violence prevention."),

    bill("infrastructure", "hr9036-119", "supports", "Cosponsored the American High-Speed Rail Act."),
    bill("infrastructure", "hr3376-119", "supports", "Cosponsored water-affordability and infrastructure legislation."),
    bill("infrastructure", "hr4719-119", "supports", "Cosponsored the Freedom to Move Act to expand public transportation."),
    vote("infrastructure", 316, "hr9497-119", "supports", "Voted Yea on final passage of the Water Resources Development Act of 2026."),

    bill("criminal_justice", "hr3651-119", "supports", "Sponsored the Protecting Our Protesters Act to strengthen civil-rights accountability for use of force."),
    bill("criminal_justice", "hr3652-119", "supports", "Sponsored a national board to investigate police misuse of force."),
    bill("criminal_justice", "hr7766-119", "supports", "Cosponsored the Stop Militarizing Law Enforcement Act."),
    bill("criminal_justice", "hr5068-119", "supports", "Cosponsored the MORE Act to reform federal marijuana law and expunge covered convictions."),

    bill("foreign_policy", "hres1435-119", "supports", "Sponsored a resolution urging U.S. ratification of the Rome Statute and participation in the International Criminal Court."),
    bill("foreign_policy", "hconres51-119", "supports", "Sponsored a War Powers resolution to end unauthorized hostilities."),
    bill("foreign_policy", "hr1111-119", "supports", "Sponsored the Department of Peacebuilding Act."),
    bill("foreign_policy", "hr8592-119", "supports", "Cosponsored the No WAR Act limiting reconciliation funding for unauthorized war with Iran."),
    vote("foreign_policy", 315, "hconres93-119", "supports", "Voted Yea on a War Powers resolution directing removal of U.S. forces from unauthorized hostilities with Iran."),
    vote("foreign_policy", 266, "hconres108-119", "supports", "Voted Yea on a War Powers resolution directing removal of U.S. forces from hostilities in Lebanon."),
]


def validate_reviews() -> None:
    seen = set()
    assert len({row["category"] for row in OMAR_EVIDENCE_REVIEWS}) == 15
    for row in OMAR_EVIDENCE_REVIEWS:
        assert row["review_status"] in {"approved", "rejected"}
        assert row["disposition"] in {"supports", "contradicts", "related"}
        key = (row["category"], row["evidence_type"], row.get("vote_id") or row["bill_id"])
        assert key not in seen
        seen.add(key)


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

    for decision in OMAR_EVIDENCE_REVIEWS:
        promise = promises_by_category[decision["category"]]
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

