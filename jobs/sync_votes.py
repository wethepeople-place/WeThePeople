"""
Vote Sync Job

Fetches and stores House roll call votes from the Congress.gov API v3.
Builds a bioguide->person_id mapping from TrackedMembers so that
member_votes link to our people.

Senate votes are not yet available in the Congress.gov API v3.

Usage:
    python jobs/sync_votes.py
    python jobs/sync_votes.py --congress 119 --limit 100
    python jobs/sync_votes.py --session 1 --limit 50
"""

import argparse
import json
import os
import sys
import time
import uuid
import requests
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Optional, List, Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from connectors.congress_votes import ensure_related_bill_from_vote
from models.database import MemberVote, PipelineRun, SessionLocal, TrackedMember, Vote
from services.government_system_events import refresh_vote_system_events
from utils.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)

CONGRESS_API_KEY = os.getenv("API_KEY_CONGRESS") or os.getenv("CONGRESS_API_KEY")
BASE_URL = "https://api.congress.gov/v3"
RATE_LIMIT_DELAY = 0.5  # seconds between API calls


def current_congress(moment: datetime | None = None) -> int:
    """Return the Congress in session, including the January 1-2 boundary."""
    moment = moment or datetime.now(timezone.utc)
    year = moment.year
    if year % 2 == 1 and (moment.month, moment.day) < (1, 3):
        year -= 1
    return ((year - 1789) // 2) + 1


def build_bioguide_map() -> Dict[str, str]:
    """Build bioguide_id -> person_id mapping from TrackedMembers."""
    db = SessionLocal()
    try:
        members = db.query(TrackedMember).filter(
            TrackedMember.is_active == 1,
            TrackedMember.bioguide_id.isnot(None),
        ).all()
        mapping = {m.bioguide_id: m.person_id for m in members}
        logger.info(f"Built bioguide map: {len(mapping)} members")
        return mapping
    finally:
        db.close()


def fetch_house_votes_list(congress: int, session: int, limit: int = 250) -> List[Dict[str, Any]]:
    """Fetch the newest House roll calls from Congress.gov API v3.

    The endpoint is oldest-first and has no sort parameter.  A bounded request
    therefore has to start near the end of the result set; otherwise a repair
    with ``--limit 50`` repeatedly reconciles rolls 1-50 instead of the newest
    50 votes.
    """
    url = f"{BASE_URL}/house-vote/{congress}/{session}"
    params = {
        "api_key": CONGRESS_API_KEY,
        "format": "json",
        "limit": min(limit, 250),
    }

    all_votes = []
    offset = 0

    while len(all_votes) < limit:
        params["offset"] = offset
        try:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Congress.gov API error fetching vote list (offset=%d): %s", offset, e)
            raise RuntimeError("House vote list request failed") from e

        votes = data.get("houseRollCallVotes", [])
        if not votes:
            break

        # Congress.gov returns this collection oldest-first.  Use its total
        # count to seek to the newest bounded window before accumulating rows.
        # Full-coverage runs (limit >= count) continue from offset zero.
        if not all_votes and offset == 0:
            total = (data.get("pagination") or {}).get("count")
            try:
                total_count = int(total)
            except (TypeError, ValueError):
                total_count = 0
            newest_offset = max(total_count - limit, 0)
            if newest_offset:
                offset = newest_offset
                continue

        all_votes.extend(votes)
        offset += len(votes)

        if len(votes) < params["limit"]:
            break

        time.sleep(RATE_LIMIT_DELAY)

    # Keep processing deterministic and start with the newest roll call.
    return sorted(
        all_votes[:limit],
        key=lambda vote: int(vote.get("rollCallNumber") or 0),
        reverse=True,
    )


def fetch_vote_detail(congress: int, session: int, roll_number: int) -> Optional[Dict[str, Any]]:
    """Fetch detailed vote info from Congress.gov API v3."""
    url = f"{BASE_URL}/house-vote/{congress}/{session}/{roll_number}"
    params = {"api_key": CONGRESS_API_KEY, "format": "json"}

    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response.json().get("houseRollCallVote")
    except requests.exceptions.RequestException as e:
        logger.error("Congress.gov API error fetching vote detail %d/%d/%d: %s", congress, session, roll_number, e)
        return None


def fetch_vote_members(congress: int, session: int, roll_number: int) -> List[Dict[str, Any]]:
    """Fetch member vote positions for a specific roll call vote.
    The API returns all members in a single response (no pagination needed).
    """
    url = f"{BASE_URL}/house-vote/{congress}/{session}/{roll_number}/members"
    params = {
        "api_key": CONGRESS_API_KEY,
        "format": "json",
        "limit": 500,  # All House members fit in one request
    }

    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as e:
        logger.error("Congress.gov API error fetching vote members %d/%d/%d: %s", congress, session, roll_number, e)
        return []

    member_data = data.get("houseRollCallVoteMemberVotes", {})
    return member_data.get("results", [])


def _refresh_existing_vote_from_summary(
    vote: Vote,
    vote_summary: Dict[str, Any],
    congress: int,
) -> bool:
    """Fill source facts that older House imports skipped without refetching members."""
    changed = False

    legislation_type = vote_summary.get("legislationType")
    legislation_number = vote_summary.get("legislationNumber")
    try:
        parsed_number = int(legislation_number) if legislation_number is not None else None
    except (TypeError, ValueError):
        parsed_number = None

    updates = {
        "related_bill_congress": congress if legislation_type and parsed_number else None,
        "related_bill_type": str(legislation_type).upper() if legislation_type else None,
        "related_bill_number": parsed_number,
        "question": vote_summary.get("voteQuestion"),
        "result": vote_summary.get("result"),
    }
    start_date = vote_summary.get("startDate")
    if start_date:
        try:
            updates["vote_date"] = datetime.fromisoformat(str(start_date).replace("Z", "+00:00")).date()
        except (TypeError, ValueError):
            pass

    for field, value in updates.items():
        if value is not None and getattr(vote, field) != value:
            setattr(vote, field, value)
            changed = True

    metadata = vote.metadata_json if isinstance(vote.metadata_json, dict) else {}
    merged_metadata = {**metadata, **vote_summary}
    if merged_metadata != metadata:
        vote.metadata_json = merged_metadata
        changed = True

    if not vote.source_url and vote.vote_date:
        vote.source_url = f"https://clerk.house.gov/Votes/{vote.vote_date.year}{vote.roll_number}"
        changed = True

    return changed


def _existing_vote_source_facts(
    congress: int,
    session: int,
    roll_number: int,
    vote_summary: Dict[str, Any],
) -> tuple[Dict[str, Any], bool]:
    """Fetch item-level facts when the list response omits its legislation link."""

    if vote_summary.get("legislationType") and vote_summary.get("legislationNumber"):
        return vote_summary, False
    vote_detail = fetch_vote_detail(congress, session, roll_number)
    if not vote_detail:
        return vote_summary, True
    return {**vote_summary, **vote_detail}, True


def ingest_vote(congress: int, session: int, roll_number: int,
                vote_summary: Dict[str, Any],
                bioguide_map: Dict[str, str]) -> Optional[int]:
    """Ingest a single House vote with member positions."""
    db = SessionLocal()
    try:
        # Skip if already exists. The existence key MUST include
        # vote_session: session 1 and session 2 share roll-number
        # sequences (both start at 1), so a session-1 row with the
        # same roll_number would otherwise block ingestion of the
        # corresponding session-2 row. That's why House votes were
        # stuck at 27 session-2 ingests when 155 were available -
        # all 155 found "existing" matches against 2025 session-1
        # rows. Filter by vote_session too.
        existing = db.query(Vote).filter(
            Vote.congress == congress,
            Vote.chamber == "house",
            Vote.vote_session == session,
            Vote.roll_number == roll_number,
        ).first()
        if existing:
            source_facts, fetched_detail = _existing_vote_source_facts(
                congress,
                session,
                roll_number,
                vote_summary,
            )
            if fetched_detail:
                time.sleep(RATE_LIMIT_DELAY)
            changed = _refresh_existing_vote_from_summary(existing, source_facts, congress)
            bill_created = ensure_related_bill_from_vote(db, existing)
            if changed or bill_created:
                refresh_vote_system_events(db, {existing.id}, commit=False)
                db.commit()
                return ("updated", existing.id)
            return ("existing", existing.id)

        # Get vote detail for totals
        vote_data = fetch_vote_detail(congress, session, roll_number)
        time.sleep(RATE_LIMIT_DELAY)

        # Parse date from startDate
        vote_date = None
        start_date = vote_summary.get("startDate") or (vote_data or {}).get("startDate")
        if start_date:
            try:
                vote_date = datetime.fromisoformat(start_date).date()
            except (ValueError, TypeError) as e:
                logger.warning("Failed to parse vote date '%s' for roll %s: %s", start_date, roll_number, e)

        # Parse totals from votePartyTotal
        yea_count = 0
        nay_count = 0
        present_count = 0
        not_voting_count = 0
        if vote_data and vote_data.get("votePartyTotal"):
            for party_total in vote_data["votePartyTotal"]:
                yea_count += party_total.get("yeaTotal", 0)
                nay_count += party_total.get("nayTotal", 0)
                present_count += party_total.get("presentTotal", 0)
                not_voting_count += party_total.get("notVotingTotal", 0)

        # Parse bill fields from legislation info
        related_bill_congress = congress
        related_bill_type = None
        related_bill_number = None
        # Congress.gov exposes the legislation reference at both list and
        # detail levels, but either response may lag or omit a field.
        leg_type = vote_summary.get("legislationType") or (vote_data or {}).get("legislationType")
        leg_number = vote_summary.get("legislationNumber") or (vote_data or {}).get("legislationNumber")
        if leg_type:
            related_bill_type = leg_type.upper()
        if leg_number:
            try:
                related_bill_number = int(leg_number)
            except (ValueError, TypeError):
                related_bill_number = None

        # Build source URL
        source_url = f"https://clerk.house.gov/Votes/{vote_date.year}{roll_number}" if vote_date else None

        question = (vote_data or {}).get("voteQuestion") or "Roll call vote"

        vote = Vote(
            congress=congress,
            chamber="house",
            roll_number=roll_number,
            vote_session=session,
            question=question,
            vote_date=vote_date,
            related_bill_congress=related_bill_congress,
            related_bill_type=related_bill_type,
            related_bill_number=related_bill_number,
            result=vote_summary.get("result"),
            yea_count=yea_count or None,
            nay_count=nay_count or None,
            present_count=present_count or None,
            not_voting_count=not_voting_count or None,
            source_url=source_url,
            # Keep list-level legislation fields alongside the vote detail.
            metadata_json={**vote_summary, **(vote_data or {})},
        )
        db.add(vote)
        db.flush()

        # Fetch and ingest member votes
        members = fetch_vote_members(congress, session, roll_number)
        time.sleep(RATE_LIMIT_DELAY)

        member_count = 0
        for member in members:
            bioguide_id = member.get("bioguideID")
            position = member.get("voteCast")
            if not bioguide_id or not position:
                continue

            first_name = member.get("firstName", "")
            last_name = member.get("lastName", "")
            member_name = f"{first_name} {last_name}".strip() or None

            mv = MemberVote(
                vote_id=vote.id,
                person_id=bioguide_map.get(bioguide_id),
                bioguide_id=bioguide_id,
                position=position,
                member_name=member_name,
                party=member.get("voteParty"),
                state=member.get("voteState"),
            )
            db.add(mv)
            member_count += 1

        db.flush()
        ensure_related_bill_from_vote(db, vote)
        refresh_vote_system_events(db, {vote.id}, commit=False)
        db.commit()
        logger.info(f"Ingested vote 119/house/{roll_number} ({member_count} members)",
                     extra={"job": "sync_votes"})
        return ("new", vote.id)

    except Exception as e:
        db.rollback()
        logger.error(f"Failed vote {congress}/house/{roll_number}: {e}",
                      extra={"job": "sync_votes", "error_type": type(e).__name__})
        return None
    finally:
        db.close()


def sync_house_votes(congress: int, session: int, limit: int,
                     bioguide_map: Dict[str, str]) -> Dict[str, int]:
    """Sync House votes. Returns stats."""
    logger.info(f"Fetching House vote list (congress={congress}, session={session}, limit={limit})")
    votes = fetch_house_votes_list(congress, session, limit)
    logger.info(f"Found {len(votes)} House votes to process")

    new_count = 0
    existing_count = 0
    skipped = 0
    failed = 0

    for v in votes:
        roll_number = v.get("rollCallNumber")
        if not roll_number:
            skipped += 1
            continue

        result = ingest_vote(congress, session, int(roll_number), v, bioguide_map)
        if result is not None:
            status, _vote_id = result
            if status == "new":
                new_count += 1
            else:
                existing_count += 1
        else:
            failed += 1

        time.sleep(RATE_LIMIT_DELAY)

    return {"total": len(votes), "ingested": new_count, "existing": existing_count, "skipped": skipped, "failed": failed}


def _finish_pipeline_run(
    run_id: str,
    *,
    status: str,
    counts: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    with SessionLocal() as db:
        manifest = db.get(PipelineRun, run_id)
        manifest.status = status
        manifest.finished_at = datetime.now(timezone.utc)
        manifest.counts_json = json.dumps(counts or {}, sort_keys=True)
        manifest.error = error
        db.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync House roll call votes from Congress.gov API v3")
    parser.add_argument("--congress", type=int, default=None)
    parser.add_argument("--session", type=int, default=1)
    parser.add_argument("--limit", type=int, default=2000, help="Max votes to sync (default 2000 for full coverage)")
    args = parser.parse_args()
    congress = args.congress if args.congress is not None else current_congress()
    run_id = f"house-votes-{uuid.uuid4()}"

    with SessionLocal() as db:
        db.add(PipelineRun(
            run_id=run_id,
            started_at=datetime.now(timezone.utc),
            args_json=json.dumps({"congress": congress, "session": args.session, "limit": args.limit}),
            status="running",
        ))
        db.commit()

    if not CONGRESS_API_KEY:
        error = "Congress.gov API key not set (API_KEY_CONGRESS or CONGRESS_API_KEY)"
        logger.error(error)
        _finish_pipeline_run(run_id, status="failed", error=error)
        return 1

    try:
        bioguide_map = build_bioguide_map()
        sessions = [args.session, 2] if args.session == 1 else [args.session]
        totals = {"total": 0, "ingested": 0, "existing": 0, "skipped": 0, "failed": 0}
        per_session: dict[str, dict[str, int]] = {}
        for session in sessions:
            stats = sync_house_votes(congress, session, args.limit, bioguide_map)
            per_session[str(session)] = stats
            logger.info("Vote sync session %s complete: %s", session, stats)
            for key in totals:
                totals[key] += stats.get(key, 0)

        counts: dict[str, Any] = {**totals, "sessions": per_session}
        status = "success" if totals["failed"] == 0 else "partial"
        error = None if status == "success" else f"{totals['failed']} House votes failed"
        _finish_pipeline_run(run_id, status=status, counts=counts, error=error)
        return 0 if status == "success" else 1
    except Exception as exc:
        logger.exception("House vote sync failed")
        _finish_pipeline_run(run_id, status="failed", error=str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

