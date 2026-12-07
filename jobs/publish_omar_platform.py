"""Publish Ilhan Omar's reviewed campaign-platform commitments and evidence.

The official campaign vision contains 15 policy areas. This job expands the
five older congressional-office records into that complete campaign set,
preserves reusable records where possible, retires only exact duplicate legacy
records, and seeds reviewed bill/vote evidence. It is idempotent and scoped to
Bioguide O000173.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobs.omar_evidence_review import seed_reviewed_evidence  # noqa: E402
from models.civic_models import Promise  # noqa: E402
from models.database import SessionLocal, TrackedMember  # noqa: E402


BIOGUIDE_ID = "O000173"
PERSON_NAME = "Ilhan Omar"
VISION_SOURCE = "https://ilhanomar.com/visions/"
PUBLISHER_REVISION = "2026-12-07-omar-platform-v1"

OMAR_PLATFORM_COMMITMENTS = [
    {
        "title": "Fight for LGBTQIA+ rights",
        "description": "Pass national anti-bullying protections, ban conversion therapy, strengthen the Equality Act, protect gender-affirming care, and prevent discrimination in housing, work, healthcare, foster care, and incarceration.",
        "category": "lgbtq_rights",
        "source_url": "https://ilhanomar.com/issue/equality/",
        "linked_bill_ids": ["hr15-119", "hres1058-119", "hr5434-119"],
    },
    {
        "title": "Create a just immigration system",
        "description": "End inhumane detention and deportation practices, protect sanctuary jurisdictions, create a pathway to citizenship, reduce family and employment visa backlogs, and protect refugees and asylum seekers.",
        "category": "immigration",
        "source_url": "https://ilhanomar.com/issue/immigration/",
        "linked_bill_ids": ["hr630-119", "hr11056-119", "hr924-119", "hr944-119"],
    },
    {
        "title": "Invest in arts and humanities",
        "description": "Preserve federal funding for the arts, humanities, museums, and libraries; support arts and music education; and encourage cultural exchange and creative public policy.",
        "category": "arts",
        "source_url": "https://ilhanomar.com/issue/arts/",
        "linked_bill_ids": ["hr1330-119", "hres1368-119", "hres61-119"],
    },
    {
        "title": "Establish economic justice for working families",
        "description": "Raise the minimum wage, establish paid family and sick leave, protect fair scheduling and equal pay, prevent wage theft, strengthen collective bargaining, create a federal jobs guarantee, and make taxation more progressive.",
        "category": "economic_justice",
        "source_url": "https://ilhanomar.com/issue/economicjustice/",
        "linked_bill_ids": ["hr9458-119", "hr5408-119", "hr8868-119", "hr8612-119"],
    },
    {
        "title": "Protect reproductive freedom",
        "description": "Codify Roe v. Wade, repeal the Hyde Amendment, protect access to contraception and IVF, oppose the global gag rule, and expand affordable reproductive healthcare.",
        "category": "reproductive_rights",
        "source_url": "https://ilhanomar.com/issue/reproductive-freedom/",
        "linked_bill_ids": ["hr12-119", "hr999-119", "hr7973-119"],
    },
    {
        "title": "Advance disability rights and accessibility",
        "description": "End subminimum wages, fund accessible housing and IDEA, expand transportation and mobility, support Long COVID research and Medicare for All, protect Social Security, and enforce disability anti-discrimination law.",
        "category": "disability_rights",
        "source_url": "https://ilhanomar.com/issue/disability-accessibility-advocacy/",
        "linked_bill_ids": ["hr2598-119", "hr1175-119", "hr2102-119"],
    },
    {
        "title": "Fight for environmental justice and climate action",
        "description": "Achieve 100 percent renewable energy, end fossil-fuel subsidies and new extraction, invest in a Green New Deal and a just transition, honor the Paris Agreement, advance environmental justice, and build zero-waste communities.",
        "category": "environment",
        "source_url": "https://ilhanomar.com/issue/environment/",
        "linked_bill_ids": ["hr4714-119", "hr1135-119", "hr576-119"],
    },
    {
        "title": "Provide healthcare coverage for all",
        "description": "Create a Medicare for All single-payer system with comprehensive coverage and no out-of-pocket costs, guarantee reproductive care, and lower prescription drug prices through negotiation, transparency, and competition.",
        "category": "healthcare",
        "source_url": "https://ilhanomar.com/issue/healthcare/",
        "linked_bill_ids": ["hr3069-119", "hr9544-119", "hr3514-119"],
    },
    {
        "title": "Guarantee homes for all",
        "description": "Invest in affordable and public housing, fully fund housing vouchers, establish a national renters' bill of rights, prevent discrimination, and support working-class homeownership and resident-owned communities.",
        "category": "housing",
        "source_url": "https://ilhanomar.com/issue/housing/",
        "linked_bill_ids": ["hr8988-119", "hr10063-119", "hr9540-119"],
    },
    {
        "title": "Guarantee access to public education",
        "description": "Guarantee universal pre-K and affordable childcare, provide universal school meals, rebuild public schools and broadband access, make public college tuition-free and debt-free, expand Pell Grants, and cancel student debt.",
        "category": "education",
        "source_url": "https://ilhanomar.com/issue/education/",
        "linked_bill_ids": ["hr8798-119", "hr5655-119", "hr9414-119", "hr9289-119"],
    },
    {
        "title": "Protect democracy",
        "description": "Reduce dark money and increase campaign-finance transparency, strengthen voting rights and access, protect election certification, and establish enforceable ethics, accountability, and term reforms for the Supreme Court.",
        "category": "democracy",
        "source_url": "https://ilhanomar.com/issue/elections/",
        "linked_bill_ids": ["hr9437-119", "hr7802-119", "hjres54-119", "hr1074-119"],
    },
    {
        "title": "Prevent gun violence",
        "description": "Ban assault-weapon sales, strengthen extreme-risk laws, expand mental-health services, address school bullying, require universal background checks, and fully fund firearm recordkeeping systems.",
        "category": "guns",
        "source_url": "https://ilhanomar.com/issue/prevent-gun-violence/",
        "linked_bill_ids": ["hr18-119", "hr3115-119", "hr7599-119", "hr4821-119"],
    },
    {
        "title": "Build resilient infrastructure",
        "description": "Maximize clean-energy and infrastructure investment, expand transit and pedestrian options, improve water systems, guarantee reliable high-speed internet, protect net neutrality, and target jobs and contracts to excluded communities.",
        "category": "infrastructure",
        "source_url": "https://ilhanomar.com/issue/infrastructure/",
        "linked_bill_ids": ["hr9036-119", "hr3376-119", "hr4719-119"],
    },
    {
        "title": "Reimagine the criminal justice system",
        "description": "Ban private prisons and prolonged solitary confinement, restore voting rights, end racial profiling and mandatory minimums, legalize and expunge cannabis offenses, demilitarize police, and emphasize rehabilitation over retribution.",
        "category": "criminal_justice",
        "source_url": "https://ilhanomar.com/issue/criminal-justice/",
        "linked_bill_ids": ["hr3651-119", "hr3652-119", "hr7766-119", "hr5068-119"],
    },
    {
        "title": "Center foreign policy on human rights, justice, and peace",
        "description": "End unauthorized and endless wars, reduce military spending, replace broad sanctions with diplomacy, protect workers in trade policy, care for veterans, support human rights and international law, and pursue peaceful resolutions to conflict.",
        "category": "foreign_policy",
        "source_url": "https://ilhanomar.com/issue/foreign-policy/",
        "linked_bill_ids": ["hres1435-119", "hconres51-119", "hr1111-119", "hr8592-119"],
    },
]

LEGACY_REUSE = {
    "Help undocumented immigrants come out of the shadows": "immigration",
    "Establish tuition-free college and cancel student debt": "education",
    "Move healthcare to a Medicare for All single-payer system": "healthcare",
    "Center foreign policy on human rights, justice, and peace": "foreign_policy",
}
LEGACY_RETIRE = {"Abolish and replace ICE"}
LEGACY_SOURCES = {
    "https://omar.house.gov/issues",
    "https://omar.house.gov/issues/education",
    "https://omar.house.gov/issues/healthcare",
    "https://omar.house.gov/issues/foreign-policy",
    "https://omar.house.gov/issues/immigration",
}


def validate_platform() -> None:
    assert len(OMAR_PLATFORM_COMMITMENTS) == 15
    assert len({row["title"] for row in OMAR_PLATFORM_COMMITMENTS}) == 15
    assert len({row["category"] for row in OMAR_PLATFORM_COMMITMENTS}) == 15
    assert len({row["source_url"] for row in OMAR_PLATFORM_COMMITMENTS}) == 15
    for row in OMAR_PLATFORM_COMMITMENTS:
        assert row["title"].strip() and row["description"].strip()
        assert row["source_url"].startswith("https://ilhanomar.com/issue/")
        assert len(row["linked_bill_ids"]) == len(set(row["linked_bill_ids"]))
        assert all(bill_id == bill_id.lower() for bill_id in row["linked_bill_ids"])


def apply_commitment(promise: Promise, row: dict) -> None:
    promise.person_name = PERSON_NAME
    promise.title = row["title"]
    promise.description = row["description"]
    promise.source_url = row["source_url"]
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
        member = db.query(TrackedMember).filter(TrackedMember.bioguide_id == BIOGUIDE_ID).first()
        if not member:
            raise RuntimeError(f"Could not resolve Bioguide {BIOGUIDE_ID}")
        person_id = member.person_id

        reusable = {}
        for legacy_title, category in LEGACY_REUSE.items():
            legacy = db.query(Promise).filter(
                Promise.person_id == person_id,
                Promise.title == legacy_title,
                Promise.source_url.in_(LEGACY_SOURCES),
                Promise.status != "retired",
            ).first()
            if legacy:
                if legacy.created_by is not None:
                    raise RuntimeError(f"Refusing to repurpose user-created promise {legacy.id}")
                reusable[category] = legacy

        created = 0
        updated = 0
        reused_legacy = 0
        for row in OMAR_PLATFORM_COMMITMENTS:
            promise = db.query(Promise).filter(
                Promise.person_id == person_id,
                Promise.title == row["title"],
                Promise.source_url == row["source_url"],
                Promise.status != "retired",
            ).first()
            if promise:
                updated += 1
            elif row["category"] in reusable:
                promise = reusable[row["category"]]
                reused_legacy += 1
            else:
                promise = Promise(person_id=person_id, title=row["title"])
                db.add(promise)
                created += 1
            apply_commitment(promise, row)

        db.flush()

        retired_duplicates = 0
        for row in OMAR_PLATFORM_COMMITMENTS:
            matches = db.query(Promise).filter(
                Promise.person_id == person_id,
                Promise.title == row["title"],
                Promise.source_url == row["source_url"],
                Promise.status != "retired",
            ).order_by(Promise.id.asc()).all()
            if not matches:
                raise RuntimeError(f"Missing published commitment: {row['title']}")
            keeper = max(matches, key=lambda promise: (len(promise.milestones), len(promise.votes), -promise.id))
            apply_commitment(keeper, row)
            for duplicate in matches:
                if duplicate.id == keeper.id:
                    continue
                if duplicate.created_by is not None:
                    raise RuntimeError(f"Refusing to retire user-created duplicate promise {duplicate.id}")
                duplicate.status = "retired"
                duplicate.retire_reason = "duplicated"
                retired_duplicates += 1

        retired_legacy = 0
        remaining_legacy = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.source_url.in_(LEGACY_SOURCES),
            Promise.status != "retired",
        ).all()
        allowed_titles = set(LEGACY_REUSE) | LEGACY_RETIRE
        for legacy in remaining_legacy:
            if legacy.title not in allowed_titles:
                continue
            if legacy.created_by is not None:
                raise RuntimeError(f"Refusing to retire user-created legacy promise {legacy.id}")
            legacy.status = "retired"
            legacy.retire_reason = "superseded"
            retired_legacy += 1

        db.flush()
        expected = {row["title"]: row for row in OMAR_PLATFORM_COMMITMENTS}
        rows = db.query(Promise).filter(
            Promise.person_id == person_id,
            Promise.status != "retired",
        ).all()
        platform_rows = [row for row in rows if row.title in expected and row.source_url == expected[row.title]["source_url"]]
        if len(platform_rows) != 15 or {row.title for row in platform_rows} != set(expected):
            raise RuntimeError("Omar platform verification failed")

        promises_by_category = {promise.category: promise for promise in platform_rows}
        evidence_review = seed_reviewed_evidence(db, promises_by_category, person_id)
        if evidence_review["resolved"] < 60 or evidence_review["approved"] < 58:
            raise RuntimeError(f"Too few Omar evidence decisions resolved: {evidence_review}")

        db.commit()
        result = {
            "person_id": person_id,
            "platform_sections": len(OMAR_PLATFORM_COMMITMENTS),
            "created": created,
            "updated": updated,
            "reused_legacy": reused_legacy,
            "retired_legacy": retired_legacy,
            "retired_duplicates": retired_duplicates,
            "vision_source": VISION_SOURCE,
            "evidence_review": evidence_review,
        }
        print("OMAR_PLATFORM_PUBLISH_BEGIN")
        print(json.dumps(result, indent=2))
        print("OMAR_PLATFORM_PUBLISH_END")
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    publish()

