"""Publish Michael Lawler's reviewed official campaign-platform commitments.

The official campaign issues index contains 15 priority sections. This job
replaces the earlier single generic healthcare record with that reviewed
campaign-platform set and attaches only legislation explicitly named by the
campaign. It is idempotent and scoped to Bioguide L000599.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobs.lawler_evidence_review import seed_reviewed_evidence  # noqa: E402
from models.civic_models import Promise  # noqa: E402
from models.database import SessionLocal, TrackedMember  # noqa: E402


BIOGUIDE_ID = "L000599"
PERSON_NAME = "Michael Lawler"
CAMPAIGN_SOURCE = "https://www.lawlerforcongress.com/issues/"
LEGACY_TITLE = "Prioritize affordable, high-quality healthcare access"
LEGACY_SOURCE = "https://lawler.house.gov/Issues/Issue/?IssueID=14901"
PUBLISHER_REVISION = "2026-12-07-lawler-platform-v4"

LAWLER_PLATFORM_COMMITMENTS = [
    {
        "title": "Deliver tax relief so families keep more of what they earn",
        "description": "Pursue the campaign platform's stated tax relief, including a higher SALT cap, an expanded Child Tax Credit, relief from taxes on Social Security income, tips, and overtime, and targeted family tax credits.",
        "category": "economy",
        "linked_bill_ids": ["hr1-119"],
    },
    {
        "title": "Make healthcare more affordable and accessible",
        "description": "Lower healthcare costs and expand access through premium assistance, provider access, fertility-treatment relief, veterans' transportation, workforce expansion, emergency-care capacity, and preventive screening.",
        "category": "healthcare",
        "linked_bill_ids": ["hr5145-119", "hr1509-119", "hr1650-119", "hr1878-119", "hr5277-119", "hr1201-119", "hr3980-119"],
    },
    {
        "title": "Protect Social Security, Medicare, and Medicaid",
        "description": "Protect Social Security and Medicare benefits and preserve Medicaid access for eligible seniors, families, and people with disabilities while supporting stated program-integrity requirements.",
        "category": "social_welfare",
        "linked_bill_ids": ["hr82-118"],
    },
    {
        "title": "Lower energy costs and end New York's energy crisis",
        "description": "Support reopening Indian Point, an all-of-the-above energy strategy, expanded natural-gas infrastructure, permitting reform, grid reliability, and opposition to mandates the campaign says raise household costs.",
        "category": "energy",
        "linked_bill_ids": [],
    },
    {
        "title": "Support law enforcement and crack down on crime",
        "description": "Support police and first responders through funding, tax and housing relief, childcare assistance, school-threat penalties, and public-safety policies.",
        "category": "public_safety",
        "linked_bill_ids": ["hr9750-118", "hr7701-118", "hr5590-119", "hr7503-118", "hr3304-119"],
    },
    {
        "title": "Stop waste, fraud, and abuse in federal spending",
        "description": "Reduce wasteful spending, strengthen anti-fraud protections, investigate financial wrongdoing, and support budget policies the campaign presents as fiscally responsible.",
        "category": "budget",
        "linked_bill_ids": ["hr3117-119", "hr1-119"],
    },
    {
        "title": "Honor and support veterans and their families",
        "description": "Improve veterans' healthcare, transportation, housing, toxic-exposure protection, benefits access, and support for military families.",
        "category": "veterans",
        "linked_bill_ids": ["hr5277-119"],
    },
    {
        "title": "Secure the border and support immigration reform",
        "description": "Strengthen border enforcement and penalties for fentanyl trafficking while modernizing legal immigration, reducing backlogs, and expanding workforce pathways.",
        "category": "immigration",
        "linked_bill_ids": ["hr4393-119", "hr5023-119", "hr1201-119"],
    },
    {
        "title": "Improve housing affordability and home ownership",
        "description": "Expand housing supply and homeownership through construction incentives, reduced regulatory barriers, rental-voucher participation, and assistance for public servants.",
        "category": "housing",
        "linked_bill_ids": ["hr4856-119", "hr10053-118", "hr6644-119", "hr1981-119"],
    },
    {
        "title": "Protect IVF services and find common ground on abortion",
        "description": "Protect access to IVF and contraception, support stated abortion exceptions, oppose a federal abortion ban, and pursue tax relief for fertility treatment.",
        "category": "reproductive_rights",
        "linked_bill_ids": ["hr1878-119"],
    },
    {
        "title": "Improve education and support parental rights",
        "description": "Support education choice, career training, student-loan affordability, professional-degree access, parental involvement, and the campaign's stated curriculum principles.",
        "category": "education",
        "linked_bill_ids": ["hr833-119", "hr2003-119", "hr6718-119"],
    },
    {
        "title": "Promote a balanced, sensible approach on guns",
        "description": "Protect lawful gun ownership while supporting safe storage, due-process red-flag laws, stronger penalties for mass-harm threats, school safety, and expanded background checks.",
        "category": "guns",
        "linked_bill_ids": ["hr169-119", "hr18-119"],
    },
    {
        "title": "Ensure a strong national defense and military preparedness",
        "description": "Support military readiness, alliances, Ukraine's defense, counterterrorism, diplomatic security, and modernisation of the Foreign Service.",
        "category": "defense",
        "linked_bill_ids": ["hr3721-119", "hr9086-118"],
    },
    {
        "title": "Defend and support Israel",
        "description": "Support Israel, regional normalisation, sanctions targeting Iranian financing, stronger responses to antisemitism, and anti-boycott policies.",
        "category": "foreign_policy",
        "linked_bill_ids": ["hr1422-119", "hr1007-119", "hr3016-119"],
    },
    {
        "title": "Preserve the environment and responsible energy policy",
        "description": "Protect air, water, the Hudson River, and natural resources while pursuing climate resilience, responsible energy policy, and voluntary agricultural conservation.",
        "category": "environment",
        "linked_bill_ids": ["hr5762-119", "hr4296-119"],
    },
]


def validate_platform() -> None:
    assert len(LAWLER_PLATFORM_COMMITMENTS) == 15
    titles = [row["title"] for row in LAWLER_PLATFORM_COMMITMENTS]
    assert len(set(titles)) == len(titles)
    assert len({row["category"] for row in LAWLER_PLATFORM_COMMITMENTS}) == 15
    for row in LAWLER_PLATFORM_COMMITMENTS:
        assert row["title"].strip()
        assert row["description"].strip()
        assert isinstance(row["linked_bill_ids"], list)
        assert len(row["linked_bill_ids"]) == len(set(row["linked_bill_ids"]))
        assert all(bill_id == bill_id.lower() for bill_id in row["linked_bill_ids"])


def apply_commitment(promise: Promise, row: dict) -> None:
    promise.person_name = PERSON_NAME
    promise.description = row["description"]
    promise.source_url = CAMPAIGN_SOURCE
    promise.promise_date = None
    promise.category = row["category"]
    promise.status = "pending"
    promise.retire_reason = None
    promise.progress = 0
    promise.linked_bill_ids = json.dumps(row["linked_bill_ids"])
    promise.linked_action_ids = json.dumps([])


def publish() -> dict:
    validate_platform()
    db = SessionLocal()
    try:
        member = (
            db.query(TrackedMember)
            .filter(TrackedMember.bioguide_id == BIOGUIDE_ID)
            .first()
        )
        if not member:
            raise RuntimeError(f"Could not resolve Bioguide {BIOGUIDE_ID}")

        person_id = member.person_id
        healthcare_title = LAWLER_PLATFORM_COMMITMENTS[1]["title"]

        created = 0
        updated = 0
        for row in LAWLER_PLATFORM_COMMITMENTS:
            promise = db.query(Promise).filter(
                Promise.person_id == person_id,
                Promise.title == row["title"],
                Promise.source_url == CAMPAIGN_SOURCE,
                Promise.status != "retired",
            ).first()
            if not promise:
                promise = Promise(person_id=person_id, title=row["title"])
                db.add(promise)
                created += 1
            else:
                updated += 1
            apply_commitment(promise, row)

        db.flush()

        # A previous migration briefly produced two active copies of the same
        # campaign healthcare commitment. Deduplicate only records in this exact
        # candidate/source/title set. Prefer the copy carrying the most public
        # evidence, then the oldest ID, so milestones and citizen votes survive.
        retired_duplicates = 0
        for row in LAWLER_PLATFORM_COMMITMENTS:
            matches = db.query(Promise).filter(
                Promise.person_id == person_id,
                Promise.source_url == CAMPAIGN_SOURCE,
                Promise.title == row["title"],
                Promise.status != "retired",
            ).order_by(Promise.id.asc()).all()
            if not matches:
                raise RuntimeError(f"Missing published commitment: {row['title']}")
            keeper = max(
                matches,
                key=lambda promise: (
                    len(promise.milestones),
                    len(promise.votes),
                    -promise.id,
                ),
            )
            apply_commitment(keeper, row)
            for duplicate in matches:
                if duplicate.id == keeper.id:
                    continue
                if duplicate.created_by is not None:
                    raise RuntimeError(
                        f"Refusing to retire user-created duplicate promise {duplicate.id}"
                    )
                duplicate.status = "retired"
                duplicate.retire_reason = "duplicated"
                retired_duplicates += 1

        db.flush()

        # The first backfill created one generic healthcare record from Lawler's
        # congressional-office page. Keep it for auditability, but retire it once
        # the reviewed campaign-source healthcare commitment exists. This exact
        # source/title guard prevents any community-authored promise from being
        # changed.
        retired_legacy = 0
        legacy_rows = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.source_url == LEGACY_SOURCE,
            Promise.title.in_([LEGACY_TITLE, healthcare_title]),
            Promise.status != "retired",
        ).all()
        for legacy in legacy_rows:
            if legacy.created_by is not None:
                raise RuntimeError(
                    f"Refusing to retire user-created legacy promise {legacy.id}"
                )
            legacy.status = "retired"
            legacy.retire_reason = "duplicated"
            retired_legacy += 1

        db.flush()
        rows = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.source_url == CAMPAIGN_SOURCE,
            Promise.status != "retired",
        ).all()
        published_titles = {row.title for row in rows}
        expected_titles = {row["title"] for row in LAWLER_PLATFORM_COMMITMENTS}
        if len(rows) != len(expected_titles) or published_titles != expected_titles:
            missing = sorted(expected_titles - published_titles)
            unexpected = sorted(published_titles - expected_titles)
            raise RuntimeError(
                f"Lawler platform verification failed; missing={missing}; unexpected={unexpected}"
            )
        for promise in rows:
            linked = json.loads(promise.linked_bill_ids or "[]")
            if not isinstance(linked, list):
                raise RuntimeError(f"Invalid linked bills for {promise.title}")

        promises_by_category = {promise.category: promise for promise in rows}
        evidence_review = seed_reviewed_evidence(db, promises_by_category, person_id)
        if evidence_review["resolved"] < 40:
            raise RuntimeError(f"Too few Lawler evidence decisions resolved: {evidence_review}")

        db.commit()
        result = {
            "person_id": person_id,
            "platform_sections": len(LAWLER_PLATFORM_COMMITMENTS),
            "created": created,
            "updated": updated,
            "retired_legacy": retired_legacy,
            "retired_duplicates": retired_duplicates,
            "source": CAMPAIGN_SOURCE,
            "status": "pending",
            "progress": 0,
            "evidence_review": evidence_review,
        }
        print("LAWLER_PLATFORM_PUBLISH_BEGIN")
        print(json.dumps(result, indent=2))
        print("LAWLER_PLATFORM_PUBLISH_END")
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    publish()
