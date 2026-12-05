"""Publish the 2026-12-05 source-reviewed promise backfill.

This job is deliberately separate from extraction. Every row below passed a
human editorial review of its official-source quote. The job is idempotent,
requires all Bioguide IDs to resolve, and verifies every row before commit.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.civic_models import Promise  # noqa: E402
from models.database import SessionLocal, TrackedMember  # noqa: E402


REVIEWED_PROMISES = [
    {"bioguide_id": "C001035", "person_name": "Susan M. Collins", "title": "Expand access to workforce training", "description": "Expand robust workforce training so people can gain skills for good-paying jobs and new career paths.", "source_url": "https://www.collins.senate.gov/issues/economy", "category": "labor"},
    {"bioguide_id": "C001035", "person_name": "Susan M. Collins", "title": "Support education at all levels", "description": "Promote early-childhood education, improve K-12 public schools, and increase college affordability.", "source_url": "https://www.collins.senate.gov/issues/education", "category": "education"},
    {"bioguide_id": "C001035", "person_name": "Susan M. Collins", "title": "Protect the environment and promote clean-energy jobs", "description": "Advance policies that protect the environment, reduce greenhouse-gas emissions, and support clean-energy jobs.", "source_url": "https://www.collins.senate.gov/issues/energy-and-environment", "category": "environment"},
    {"bioguide_id": "L000599", "person_name": "Michael Lawler", "title": "Prioritize affordable, high-quality healthcare access", "description": "Keep access to affordable, high-quality healthcare among the office's top congressional priorities.", "source_url": "https://lawler.house.gov/Issues/Issue/?IssueID=14901", "category": "healthcare"},
    {"bioguide_id": "S000033", "person_name": "Bernard Sanders", "title": "Fully fund and expand Head Start", "description": "Work to fully fund and expand Head Start so more families can access early-childhood support.", "source_url": "https://www.sanders.senate.gov/issues", "category": "education"},
    {"bioguide_id": "M001153", "person_name": "Lisa Murkowski", "title": "Invest in and modernize Alaska infrastructure", "description": "Build and modernize Alaska's roads, bridges, marine highway, ports, and airports.", "source_url": "https://www.murkowski.senate.gov/issues/issues-and-priorities/infrastructure", "category": "infrastructure"},
    {"bioguide_id": "M001153", "person_name": "Lisa Murkowski", "title": "Keep education a national priority", "description": "Prioritize education that gives younger generations the skills needed to succeed.", "source_url": "https://www.murkowski.senate.gov/issues/issues-and-priorities", "category": "education"},
    {"bioguide_id": "O000173", "person_name": "Ilhan Omar", "title": "Help undocumented immigrants come out of the shadows", "description": "Help undocumented immigrants gain access to the rights and protections they deserve.", "source_url": "https://omar.house.gov/issues", "category": "immigration"},
    {"bioguide_id": "O000173", "person_name": "Ilhan Omar", "title": "Establish tuition-free college and cancel student debt", "description": "Push policies establishing tuition-free college and eliminating existing student-loan debt.", "source_url": "https://omar.house.gov/issues/education", "category": "education"},
    {"bioguide_id": "O000173", "person_name": "Ilhan Omar", "title": "Move healthcare to a Medicare for All single-payer system", "description": "Support Medicare for All and policies moving the country to a single-payer healthcare system.", "source_url": "https://omar.house.gov/issues/healthcare", "category": "healthcare"},
    {"bioguide_id": "O000173", "person_name": "Ilhan Omar", "title": "Center foreign policy on human rights, justice, and peace", "description": "Advance a foreign policy that centers human rights, brings troops home, and treats military action as a last resort.", "source_url": "https://omar.house.gov/issues/foreign-policy", "category": "foreign_policy"},
    {"bioguide_id": "O000173", "person_name": "Ilhan Omar", "title": "Abolish and replace ICE", "description": "Replace ICE with an agency that protects national security without criminalizing vulnerable immigrant communities.", "source_url": "https://omar.house.gov/issues/immigration", "category": "immigration"},
    {"bioguide_id": "M000194", "person_name": "Nancy Mace", "title": "Advance reforms to reduce government waste and abuse", "description": "Advance a balanced-budget amendment, congressional term limits, single-issue bills, and bans on proxy voting and earmarks.", "source_url": "https://mace.house.gov/issues/better-government", "category": "government_reform"},
    {"bioguide_id": "D000032", "person_name": "Byron Donalds", "title": "Sponsor and pass a Balanced Budget Amendment", "description": "Work to sponsor and pass an amendment requiring Congress to adopt a balanced budget annually.", "source_url": "https://donalds.house.gov/Issues/Issue/?IssueID=10177", "category": "budget"},
    {"bioguide_id": "D000032", "person_name": "Byron Donalds", "title": "Preserve and protect Southwest Florida waterways", "description": "Preserve and protect Southwest Florida's waterways for future generations.", "source_url": "https://donalds.house.gov/Issues/Issue/?IssueID=15102", "category": "environment"},
    {"bioguide_id": "D000032", "person_name": "Byron Donalds", "title": "Simplify the federal tax code", "description": "Support a simpler tax code intended to promote investment, wealth creation, and jobs.", "source_url": "https://donalds.house.gov/Issues/Issue/?IssueID=15118", "category": "economy"},
    {"bioguide_id": "D000032", "person_name": "Byron Donalds", "title": "Promote American-produced oil and gas", "description": "Promote legislation supporting domestic oil and gas production and faster energy-project approvals.", "source_url": "https://donalds.house.gov/Issues/Issue/?IssueID=15421", "category": "energy"},
    {"bioguide_id": "K000394", "person_name": "Andy Kim", "title": "Make government work for everyone", "description": "Fight for government that serves everyone, not only people with money and political connections.", "source_url": "https://www.kim.senate.gov/about", "category": "government_reform"},
    {"bioguide_id": "K000394", "person_name": "Andy Kim", "title": "Create more affordable housing and paths to homeownership", "description": "Focus on expanding affordable housing and pathways to homeownership.", "source_url": "https://www.kim.senate.gov/about", "category": "housing"},
    {"bioguide_id": "K000394", "person_name": "Andy Kim", "title": "Make regional transportation more affordable and reliable", "description": "Improve regional transportation affordability and reliability while supporting critical infrastructure investments.", "source_url": "https://www.kim.senate.gov/about", "category": "transportation"},
    {"bioguide_id": "K000394", "person_name": "Andy Kim", "title": "Improve FEMA and national disaster response", "description": "Improve FEMA and the national response to natural disasters, cyberattacks, and other catastrophic events.", "source_url": "https://www.kim.senate.gov/about", "category": "public_safety"},
    {"bioguide_id": "L000577", "person_name": "Mike Lee", "title": "Restore a constitutionally limited federal government", "description": "Support a balanced-budget amendment, term limits, earmark and entitlement reform, and energy independence.", "source_url": "https://www.lee.senate.gov/priorities/", "category": "government_reform"},
    {"bioguide_id": "L000577", "person_name": "Mike Lee", "title": "Protect Americans from warrantless government surveillance", "description": "Require the federal government to follow Fourth Amendment warrant requirements.", "source_url": "https://www.lee.senate.gov/priorities/national-security/", "category": "civil_rights"},
    {"bioguide_id": "K000377", "person_name": "Mark Kelly", "title": "Prioritize fixing supply-chain bottlenecks", "description": "Make supply-chain repairs a top priority to lower costs, create jobs, and strengthen the economy.", "source_url": "https://www.kelly.senate.gov/priorities/", "category": "economy"},
    {"bioguide_id": "K000377", "person_name": "Mark Kelly", "title": "Upgrade Arizona infrastructure and expand job training", "description": "Modernize Arizona infrastructure and expand training, including programs that do not require four-year degrees.", "source_url": "https://www.kelly.senate.gov/priorities/", "category": "infrastructure"},
    {"bioguide_id": "K000377", "person_name": "Mark Kelly", "title": "Strengthen Arizona's drought resilience", "description": "Keep working to ensure the federal government helps strengthen Arizona's drought resilience.", "source_url": "https://www.kelly.senate.gov/priorities/", "category": "environment"},
    {"bioguide_id": "K000377", "person_name": "Mark Kelly", "title": "Improve border security and fix the immigration system", "description": "Work across parties to improve border security and reform immigration in a way that supports Arizona communities.", "source_url": "https://www.kelly.senate.gov/priorities/", "category": "immigration"},
    {"bioguide_id": "P000145", "person_name": "Alex Padilla", "title": "Raise the federal minimum wage to $15 an hour", "description": "Support raising the federal minimum wage to $15 an hour for working families.", "source_url": "https://www.padilla.senate.gov/about/issues/economic-opportunity/", "category": "labor"},
    {"bioguide_id": "P000145", "person_name": "Alex Padilla", "title": "Support climate, democracy, and human-rights programs abroad", "description": "Support programs fighting climate change, promoting democracy and human rights, and restoring U.S. moral leadership.", "source_url": "https://www.padilla.senate.gov/about/issues/foreign-policy/", "category": "foreign_policy"},
    {"bioguide_id": "R000614", "person_name": "Chip Roy", "title": "Secure the border and strengthen immigration enforcement", "description": "Support finishing the border wall, targeting cartels, and strengthening interior enforcement.", "source_url": "https://roy.house.gov/issues/border-security", "category": "immigration"},
    {"bioguide_id": "R000614", "person_name": "Chip Roy", "title": "Ensure veterans receive earned healthcare and benefits", "description": "Ensure active-duty service members and veterans receive the healthcare and benefits they earned.", "source_url": "https://roy.house.gov/issues/veterans", "category": "veterans"},
]


def validate_reviewed_promises() -> None:
    assert len(REVIEWED_PROMISES) == 31
    keys = [(row["bioguide_id"], row["title"]) for row in REVIEWED_PROMISES]
    assert len(set(keys)) == len(keys)
    for row in REVIEWED_PROMISES:
        assert row["source_url"].startswith("https://")
        assert row["title"].strip()
        assert row["description"].strip()
        assert row["category"].strip()


def publish() -> dict:
    validate_reviewed_promises()
    db = SessionLocal()
    try:
        members = db.query(TrackedMember.person_id, TrackedMember.bioguide_id).all()
        person_id_by_bioguide = {
            row.bioguide_id.upper(): row.person_id
            for row in members
            if row.bioguide_id
        }
        unresolved = sorted({
            row["bioguide_id"]
            for row in REVIEWED_PROMISES
            if row["bioguide_id"] not in person_id_by_bioguide
        })
        if unresolved:
            raise RuntimeError("Unresolved reviewed Bioguide IDs: " + ", ".join(unresolved))

        created = 0
        skipped_existing = 0
        for row in REVIEWED_PROMISES:
            person_id = person_id_by_bioguide[row["bioguide_id"]]
            existing = db.query(Promise.id).filter(
                Promise.person_id == person_id,
                Promise.title == row["title"],
            ).first()
            if existing:
                skipped_existing += 1
                continue
            db.add(Promise(
                person_id=person_id,
                person_name=row["person_name"],
                title=row["title"],
                description=row["description"],
                source_url=row["source_url"],
                category=row["category"],
                status="pending",
                progress=0,
            ))
            created += 1

        db.flush()
        missing = []
        for row in REVIEWED_PROMISES:
            person_id = person_id_by_bioguide[row["bioguide_id"]]
            exists = db.query(Promise.id).filter(
                Promise.person_id == person_id,
                Promise.title == row["title"],
            ).first()
            if not exists:
                missing.append(f"{row['bioguide_id']}:{row['title']}")
        if missing:
            raise RuntimeError("Reviewed promises missing before commit: " + "; ".join(missing))

        db.commit()
        result = {
            "reviewed": len(REVIEWED_PROMISES),
            "created": created,
            "skipped_existing": skipped_existing,
            "status": "pending",
            "progress": 0,
        }
        print("REVIEWED_PROMISE_PUBLISH_BEGIN")
        print(json.dumps(result, indent=2))
        print("REVIEWED_PROMISE_PUBLISH_END")
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    publish()
