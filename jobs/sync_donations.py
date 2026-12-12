"""
Company Donation Data Sync via FEC API

Fetches PAC/committee disbursements linked to tracked companies across all sectors.
Uses the FEC API (schedules/schedule_b for disbursements to candidates,
and schedules/schedule_a for receipts/contributions).

Strategy:
  1. Load all tracked companies from finance, health, tech, energy sectors
  2. For each company, search FEC for committees with matching names (PACs)
  3. For each PAC found, fetch disbursements to candidate committees
  4. Match candidates to tracked members where possible
  5. Store in CompanyDonation table with dedupe

Requires: FEC_API_KEY in .env (falls back to DEMO_KEY with strict rate limits)

Usage:
    python jobs/sync_donations.py
    python jobs/sync_donations.py --sector finance
    python jobs/sync_donations.py --entity-id jpmorgan
"""

import os
import sys
import hashlib
import argparse
import logging
import re
import time
from datetime import datetime, date
from typing import Iterator, Optional

import requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import Base, CompanyDonation, SessionLocal, TrackedMember, engine
from models.finance_models import TrackedInstitution
from models.health_models import TrackedCompany
from models.tech_models import TrackedTechCompany
from models.energy_models import TrackedEnergyCompany
from models.defense_models import TrackedDefenseCompany
from models.transportation_models import TrackedTransportationCompany
from models.chemicals_models import TrackedChemicalCompany
from models.agriculture_models import TrackedAgricultureCompany
from models.education_models import TrackedEducationCompany
from models.telecom_models import TrackedTelecomCompany

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_donations")

FEC_API_KEY = os.getenv("FEC_API_KEY", "DEMO_KEY")
FEC_BASE_URL = "https://api.open.fec.gov/v1"
# A standard OpenFEC key permits 1,000 calls/hour. Sleeping 3.75 seconds
# before every attempt keeps one serialized production backfill below that cap.
FEC_REQUEST_DELAY_SECONDS = max(
    0.0,
    float(os.getenv("FEC_REQUEST_DELAY_SECONDS", "3.75")),
)
FEC_PAGE_SIZE = 100
FEC_MAX_DISBURSEMENTS_PER_COMMITTEE = max(
    FEC_PAGE_SIZE,
    int(os.getenv("FEC_MAX_DISBURSEMENTS_PER_COMMITTEE", "5000")),
)


class FECRequestError(RuntimeError):
    """A sanitized OpenFEC failure that is safe to write to job logs."""

    def __init__(
        self,
        endpoint: str,
        *,
        status: Optional[int] = None,
        error_type: str = "RequestException",
    ) -> None:
        self.endpoint = endpoint
        self.status = status
        self.error_type = error_type
        status_suffix = f" (HTTP {status})" if status is not None else ""
        super().__init__(f"{error_type}{status_suffix} while requesting {endpoint}")


def current_fec_cycle(today: Optional[date] = None) -> str:
    """Return the FEC two-year transaction period containing ``today``."""
    year = (today or date.today()).year
    return str(year if year % 2 == 0 else year + 1)


def _dedupe_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _donation_exists_or_reserve(session, dedupe_hash: str, staged_hashes: set[str]) -> bool:
    """Return whether a donation is already stored or staged in this page.

    ``SessionLocal`` disables autoflush, so a query cannot see rows added earlier in
    the same page. OpenFEC can return duplicate schedule rows; reserving each hash
    before ``session.add`` prevents those rows from colliding at commit time.
    """
    if dedupe_hash in staged_hashes:
        return True

    if session.query(CompanyDonation).filter_by(dedupe_hash=dedupe_hash).first():
        return True

    staged_hashes.add(dedupe_hash)
    return False


def parse_date_str(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    val = val.strip()[:10]
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(val, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


def fec_get(endpoint: str, params: dict, retries: int = 3) -> dict:
    """Make a GET request to the FEC API with retries and rate limiting."""
    params["api_key"] = FEC_API_KEY
    url = f"{FEC_BASE_URL}/{endpoint}"

    for attempt in range(retries):
        try:
            time.sleep(FEC_REQUEST_DELAY_SECONDS)
            resp = requests.get(url, params=params, timeout=30)
            if resp.status_code == 429:
                wait = 2 ** (attempt + 1)
                log.warning(f"FEC API rate limited, waiting {wait}s (attempt {attempt + 1}/{retries})")
                if attempt == retries - 1:
                    raise FECRequestError(
                        endpoint,
                        status=429,
                        error_type="RateLimitError",
                    )
                time.sleep(wait)
                continue
            if resp.status_code == 403:
                log.error("FEC API: Forbidden - check FEC_API_KEY or request a key at https://api.open.fec.gov/developers/")
                raise FECRequestError(
                    endpoint,
                    status=403,
                    error_type="ForbiddenError",
                )
            resp.raise_for_status()
            return resp.json()
        except FECRequestError:
            raise
        except requests.exceptions.RequestException as e:
            # requests includes the fully prepared URL in exception text. That
            # URL contains the FEC API key, so never interpolate the exception
            # or request URL into logs.
            status = e.response.status_code if e.response is not None else None
            error_type = type(e).__name__
            error_summary = (
                f"{error_type} (HTTP {status})"
                if status is not None
                else error_type
            )
            log.error("FEC API error (%s): %s", endpoint, error_summary)
            if attempt < retries - 1:
                time.sleep(2)
                continue
            raise FECRequestError(
                endpoint,
                status=status,
                error_type=error_type,
            ) from None

    raise FECRequestError(endpoint, error_type="RetryExhaustedError")


def load_tracked_entities(session, sector_filter: Optional[str] = None, entity_id_filter: Optional[str] = None) -> list[dict]:
    """
    Load tracked companies from all sectors.
    Returns list of dicts: {entity_type, entity_id, display_name, pac_search_names}
    """
    entities = []

    sector_configs = [
        ("finance", TrackedInstitution, "institution_id"),
        ("health", TrackedCompany, "company_id"),
        ("tech", TrackedTechCompany, "company_id"),
        ("energy", TrackedEnergyCompany, "company_id"),
        ("defense", TrackedDefenseCompany, "company_id"),
        ("transportation", TrackedTransportationCompany, "company_id"),
        ("chemicals", TrackedChemicalCompany, "company_id"),
        ("agriculture", TrackedAgricultureCompany, "company_id"),
        ("education", TrackedEducationCompany, "company_id"),
        ("telecom", TrackedTelecomCompany, "company_id"),
    ]

    for sector, model, id_field in sector_configs:
        if sector_filter and sector != sector_filter:
            continue

        query = session.query(model)
        if entity_id_filter:
            query = query.filter(getattr(model, id_field) == entity_id_filter)

        for row in query.all():
            eid = getattr(row, id_field)
            name = row.display_name

            # Build PAC search names - companies often have PACs named like:
            # "JPMORGAN CHASE & CO PAC", "PFIZER INC PAC", etc.
            # We search by the core company name
            pac_search = _build_pac_search_name(name)

            entities.append({
                "entity_type": sector,
                "entity_id": eid,
                "display_name": name,
                "pac_search_name": pac_search,
            })

    return entities


def _build_pac_search_name(display_name: str) -> str:
    """
    Extract a clean search term from company display name for FEC committee search.
    E.g., 'JPMorgan Chase & Co.' -> 'JPMORGAN CHASE'
          'Pfizer Inc.' -> 'PFIZER'
          'Alphabet Inc.' -> 'ALPHABET'
    """
    name = display_name.upper()
    # Remove common suffixes iteratively (a name may have multiple, e.g. "FOO HOLDINGS INC.")
    changed = True
    while changed:
        changed = False
        for suffix in [" INC.", " INC", " CORP.", " CORP", " CORPORATION", " CO.", " CO",
                       " LLC", " LTD.", " LTD", " L.P.", " LP", " PLC", " GROUP",
                       " HOLDINGS", " HOLDING", " & CO.", " & CO"]:
            if name.endswith(suffix):
                name = name[: -len(suffix)]
                changed = True
    return name.strip()


def _pac_search_variants(display_name: str) -> list[str]:
    """Yield a small ranked set of search-name variants for the FEC `committees`
    endpoint. Some sectors (transportation, agriculture, telecom) have PACs
    whose names don't include the legal suffix-stripped corporate name -
    e.g., John Deere's PAC is "DEERE & COMPANY POLITICAL ACTION COMMITTEE",
    UPS's is "UNITED PARCEL SERVICE INC. POLITICAL ACTION COMMITTEE", and
    Tyson Foods is "TYSON FOODS, INC. POLITICAL ACTION COMMITTEE."

    Returns the variants in order of decreasing specificity. Caller stops
    at the first variant that returns committee hits to avoid duplicate
    work and rate-limit pressure.
    """
    primary = _build_pac_search_name(display_name)
    variants = [primary]

    # OpenFEC's committee search occasionally rejects punctuation-bearing
    # queries with HTTP 422 even when the same spelling works later. Keep the
    # specific spelling first, then provide an alphanumeric fallback so one
    # rejected spelling cannot invalidate an otherwise durable sector run.
    punctuation_safe_primary = " ".join(
        re.sub(r"[^A-Z0-9&]+", " ", primary).split()
    )
    if punctuation_safe_primary and punctuation_safe_primary != primary:
        variants.append(punctuation_safe_primary)

    # Variant 2: full display name uppercased (preserves "& CO", "FOODS",
    # "RAILROAD" etc. that are sometimes in the PAC name).
    full_upper = display_name.upper().strip()
    if full_upper and full_upper != primary:
        variants.append(full_upper)
        punctuation_safe_full = " ".join(
            re.sub(r"[^A-Z0-9&]+", " ", full_upper).split()
        )
        if punctuation_safe_full and punctuation_safe_full != full_upper:
            variants.append(punctuation_safe_full)

    # Variant 3: just the first word of the cleaned name. Catches PACs
    # named "Tyson PAC", "Cargill PAC", "Verizon Good Government Club"
    # where only the brand survives in the committee name.
    if punctuation_safe_primary:
        primary_tokens = punctuation_safe_primary.split()
        first_token = primary_tokens[0]
        if len(first_token) >= 3 and first_token != punctuation_safe_primary:
            variants.append(first_token)
        elif len(first_token) < 3 and len(primary_tokens) > 1:
            # Avoid a dangerously broad one-letter search such as "T" for
            # "T. Rowe Price"; use the remaining brand phrase instead.
            variants.append(" ".join(primary_tokens[1:]))

    # Dedupe while preserving order.
    seen = set()
    out = []
    for v in variants:
        if v and v not in seen:
            out.append(v)
            seen.add(v)
    return out


def search_committees(company_name: str) -> list[dict]:
    """
    Search FEC for committees (PACs) associated with a company name.
    Returns list of committee dicts with committee_id and name.
    """
    data = fec_get("committees/", {
        "q": company_name,
        "committee_type": ["O", "Q", "N", "W"],  # PAC types: Super PAC, Qualified, Non-qualified, Independent
        "per_page": 100,
        "sort": "-receipts",
    })
    if not data:
        return []

    results = data.get("results", [])
    log.debug(f"  Found {len(results)} committees for '{company_name}'")
    return results


def search_committee_variants(
    display_name: str,
    entity_id: str,
) -> tuple[list[dict], list[str]]:
    """Search ranked company-name variants with a safe HTTP 422 fallback.

    A 422 from the committee-search endpoint can be specific to one query
    spelling. Continue to the punctuation-safe variants, but fail closed when
    every variant is rejected or when OpenFEC reports any other final error.
    """
    committees: list[dict] = []
    tried_variants: list[str] = []
    completed_searches = 0

    for variant in _pac_search_variants(display_name):
        tried_variants.append(variant)
        try:
            committees = search_committees(variant)
        except FECRequestError as error:
            if error.status != 422:
                raise
            log.warning(
                "OpenFEC rejected one committee-search spelling for %s; "
                "trying the next safe variant",
                entity_id,
            )
            continue

        completed_searches += 1
        time.sleep(0.5)  # Rate limit between successful FEC searches
        if committees:
            break

    if completed_searches == 0:
        raise FECRequestError(
            "committees/",
            status=422,
            error_type="AllSearchVariantsRejected",
        )

    return committees, tried_variants


def iter_committee_disbursement_pages(
    committee_id: str,
    cycle: str = "2024",
    *,
    per_page: int = FEC_PAGE_SIZE,
    max_results: int = FEC_MAX_DISBURSEMENTS_PER_COMMITTEE,
) -> Iterator[list[dict]]:
    """
    Yield bounded Schedule B pages while replaying the complete FEC cursor.

    Schedule B uses compound keyset pagination. The API requires every value
    from ``pagination.last_indexes`` on the following request; sending only
    ``last_index`` produces HTTP 422 responses for amount-sorted results.
    Yielding one page at a time keeps the import's memory bounded.
    """
    cursor: dict = {}
    seen_cursors: set[tuple[tuple[str, str], ...]] = set()
    fetched = 0

    while fetched < max_results:
        params = {
            "committee_id": committee_id,
            "two_year_transaction_period": cycle,
            "per_page": per_page,
            "sort": "-disbursement_amount",
        }
        params.update(cursor)

        data = fec_get("schedules/schedule_b/", params)
        results = list(data.get("results") or [])
        if not results:
            return

        remaining = max_results - fetched
        bounded_results = results[:remaining]
        if bounded_results:
            yield bounded_results
            fetched += len(bounded_results)

        if fetched >= max_results:
            return

        pagination = data.get("pagination", {})
        next_cursor = {
            key: value
            for key, value in (pagination.get("last_indexes") or {}).items()
            if value is not None
        }
        if len(results) < per_page or not next_cursor:
            return

        cursor_fingerprint = tuple(
            sorted((key, repr(value)) for key, value in next_cursor.items())
        )
        if cursor_fingerprint in seen_cursors:
            raise FECRequestError(
                "schedules/schedule_b/",
                error_type="PaginationCursorError",
            )
        seen_cursors.add(cursor_fingerprint)
        cursor = next_cursor

        time.sleep(0.5)  # Rate limit


def fetch_committee_disbursements(
    committee_id: str,
    cycle: str = "2024",
) -> list[dict]:
    """Compatibility wrapper for callers that still need an eager list."""
    return [
        disbursement
        for page in iter_committee_disbursement_pages(committee_id, cycle)
        for disbursement in page
    ]


def match_candidate_to_member(candidate_name: str, candidate_id: str,
                              member_lookup: dict,
                              candidate_state: Optional[str] = None) -> Optional[str]:
    """
    Try to match an FEC candidate to a tracked member.

    member_lookup contains:
      - (last_name_lower, state_upper) -> person_id
      - fec_candidate_id -> person_id
      - "__name_only__" -> {last_name_lower -> person_id}  (fallback)
    """
    # Try FEC candidate ID match first
    if candidate_id and candidate_id in member_lookup:
        return member_lookup[candidate_id]

    # Try (last_name, state) match
    if candidate_name:
        # FEC names are "LASTNAME, FIRSTNAME"
        parts = candidate_name.split(",")
        if parts:
            last = parts[0].strip().lower()
            state = (candidate_state or "").upper().strip()

            if state:
                key = (last, state)
                if key in member_lookup:
                    return member_lookup[key]

            # Fall back to name-only if state is unavailable
            name_only = member_lookup.get("__name_only__", {})
            if last in name_only:
                if not state:
                    log.warning(f"  Name-only fallback match for '{candidate_name}' "
                                f"(no state available) - may be inaccurate for common surnames")
                return name_only[last]

    return None


def build_member_lookup(session) -> dict:
    """Build lookup dict for matching FEC candidates to tracked members.

    Uses (last_name, state) tuples as keys to avoid collisions for common
    surnames (Brown, Smith, Johnson, etc.).  Also keeps FEC candidate ID
    entries and a name-only fallback dict for cases where state is unavailable.
    """
    lookup = {}          # (last_name_lower, state_upper) -> person_id  AND  fec_id -> person_id
    name_only = {}       # last_name_lower -> person_id  (fallback, may collide)
    members = session.query(TrackedMember).filter_by(is_active=1).all()
    for m in members:
        last = m.display_name.split()[-1].lower()
        state = (m.state or "").upper().strip()
        if state:
            lookup[(last, state)] = m.person_id
        # Keep a name-only fallback (last writer wins, but that's OK - it's
        # only used when state is unavailable from the FEC record)
        name_only[last] = m.person_id
        # By FEC candidate ID if we have it
        if hasattr(m, "fec_candidate_id") and m.fec_candidate_id:
            lookup[m.fec_candidate_id] = m.person_id
    # Stash the name-only dict inside the main lookup under a sentinel key
    lookup["__name_only__"] = name_only
    return lookup


def main():
    parser = argparse.ArgumentParser(description="Sync company donation data from FEC API")
    parser.add_argument("--sector", choices=["finance", "health", "tech", "energy", "defense",
                                              "transportation", "chemicals", "agriculture",
                                              "education", "telecom"],
                        help="Only sync for this sector")
    parser.add_argument("--entity-id", type=str, help="Only sync for this entity_id")
    default_cycle = current_fec_cycle()
    parser.add_argument(
        "--cycle",
        type=str,
        default=default_cycle,
        help=f"FEC two-year transaction period (default: current cycle, {default_cycle})",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print what would be synced without writing")
    args = parser.parse_args()

    if FEC_API_KEY == "DEMO_KEY":
        log.warning("Using DEMO_KEY - rate limits are very strict (1,000 requests/hour). "
                     "Get a free key at https://api.open.fec.gov/developers/")

    Base.metadata.create_all(engine)
    session = SessionLocal()

    # Build member lookup for matching candidates
    member_lookup = build_member_lookup(session)
    log.info(f"Loaded {len(member_lookup)} member lookup entries")

    # Load tracked entities
    entities = load_tracked_entities(session, sector_filter=args.sector, entity_id_filter=args.entity_id)
    log.info(f"Found {len(entities)} tracked entities to process")

    total_inserted = 0
    total_dupes = 0
    total_committees = 0
    failed_entities: list[str] = []
    inserted_dedupe_hashes: set[str] = set()

    for i, entity in enumerate(entities):
        log.info(f"[{i + 1}/{len(entities)}] {entity['display_name']} ({entity['entity_type']})")

        try:
            # Search for PACs associated with this company. Try the
            # cleaned-name variant first; if FEC returns nothing, fall
            # back to the full display name (which may include the
            # legal suffix the PAC kept in its registered name) and
            # then to the first-word stem. This catches sector-PAC
            # naming patterns the original 1-shot search missed -
            # see `_pac_search_variants` for the list.
            committees, tried_variants = search_committee_variants(
                entity["display_name"],
                entity["entity_id"],
            )

            if not committees:
                log.info(f"  No committees found for '{entity['display_name']}'"
                         f" (tried variants: {tried_variants})")
                continue

            total_committees += len(committees)

            for committee in committees:
                cmte_id = committee.get("committee_id", "")
                cmte_name = committee.get("name", "")

                if not cmte_id:
                    continue

                log.info(f"  Committee: {cmte_name} ({cmte_id})")

                committee_inserted = 0
                saw_disbursements = False

                for disbursement_page in iter_committee_disbursement_pages(
                    cmte_id,
                    cycle=args.cycle,
                ):
                    saw_disbursements = True
                    page_inserted = 0
                    staged_hashes: set[str] = set()

                    for disb in disbursement_page:
                        recipient_name = disb.get("recipient_name", "")
                        amount = disb.get("disbursement_amount")
                        disb_date = disb.get("disbursement_date")
                        candidate_name = disb.get("candidate_name", "")
                        candidate_id = disb.get("candidate_id", "")
                        candidate_state = disb.get("candidate_office_state", "")

                        if not amount or amount <= 0:
                            continue

                        person_id = match_candidate_to_member(
                            candidate_name,
                            candidate_id,
                            member_lookup,
                            candidate_state=candidate_state,
                        )
                        dedupe = _dedupe_hash(
                            f"{entity['entity_id']}:{cmte_id}:"
                            f"{candidate_id or recipient_name}:{amount}:{disb_date}"
                        )

                        if not args.dry_run:
                            if _donation_exists_or_reserve(
                                session,
                                dedupe,
                                staged_hashes,
                            ):
                                total_dupes += 1
                                continue

                            session.add(CompanyDonation(
                                entity_type=entity["entity_type"],
                                entity_id=entity["entity_id"],
                                person_id=person_id,
                                committee_name=cmte_name,
                                committee_id=cmte_id,
                                candidate_name=candidate_name or recipient_name,
                                candidate_id=candidate_id if candidate_id else None,
                                amount=float(amount),
                                cycle=args.cycle,
                                donation_date=parse_date_str(disb_date),
                                source_url=(
                                    "https://www.fec.gov/data/disbursements/"
                                    f"?committee_id={cmte_id}"
                                    f"&two_year_transaction_period={args.cycle}"
                                ),
                                dedupe_hash=dedupe,
                            ))
                            inserted_dedupe_hashes.add(dedupe)
                            page_inserted += 1
                        else:
                            log.info(
                                f"    [DRY RUN] ${amount:,.0f} -> "
                                f"{candidate_name or recipient_name}"
                            )
                            page_inserted += 1

                    if page_inserted > 0:
                        if not args.dry_run:
                            session.commit()
                            session.expunge_all()
                        committee_inserted += page_inserted
                        total_inserted += page_inserted
                        log.info(
                            "    Committed %s disbursements from one FEC page",
                            page_inserted,
                        )

                if not saw_disbursements:
                    log.info(f"    No disbursements found for cycle {args.cycle}")
                elif committee_inserted > 0:
                    log.info(f"    Inserted {committee_inserted} disbursements")
        except Exception as e:
            log.error(
                "FAILED %s: %s",
                entity["entity_id"],
                type(e).__name__,
            )
            session.rollback()
            session.expunge_all()
            failed_entities.append(entity["entity_id"])

    log.info(f"\nDone! {total_inserted} new donations inserted, {total_dupes} dupes skipped, "
             f"{total_committees} total committees searched")
    if total_inserted > 0 and not args.dry_run:
        from services.influence_system_events import backfill_donation_events

        event_result = backfill_donation_events(
            session,
            candidate_limit=min(1000, max(1, len(inserted_dedupe_hashes))),
            backfill_status="live",
            dedupe_hashes=inserted_dedupe_hashes,
        )
        log.info(
            "Donation system events refreshed: scanned=%s published=%s suppressed=%s",
            event_result.scanned,
            event_result.published,
            event_result.suppressed,
        )
    session.close()

    if failed_entities:
        log.error(
            "Backfill incomplete: %s tracked entities failed",
            len(failed_entities),
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()



