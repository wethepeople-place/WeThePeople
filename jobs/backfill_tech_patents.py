"""Backfill tracked-company patents from USPTO ODP bulk files.

USPTO retired the PatentsView search API in 2026. Its replacement publishes
quarterly bulk TSV archives. This job downloads only the two tables needed for
the company profile (disambiguated assignees and patents), streams them, and
upserts matching grants without extracting multi-gigabyte archives.

Examples:
    python jobs/backfill_tech_patents.py --company-id northrop-grumman --dry-run
    python jobs/backfill_tech_patents.py --company-id northrop-grumman
    python jobs/backfill_tech_patents.py --company-id northrop-grumman \
        --assignee-file C:/data/g_assignee_disambiguated.tsv.zip \
        --patent-file C:/data/g_patent.tsv.zip --dry-run
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import sys
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Iterator, Mapping, Optional, Sequence, Set, Tuple

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from connectors.uspto_odp import (
    download_product_file,
    list_files_for_product,
)
from models.database import SessionLocal
from models.tech_models import TechPatent, TrackedTechCompany
from utils.company_source_identities import get_tech_uspto_assignee_patterns
from utils.logging import get_logger, setup_logging


setup_logging()
logger = get_logger(__name__)

PRODUCT_ID = "PVGPATDIS"
DEFAULT_CACHE_DIR = ROOT / "var" / "cache" / "uspto"
BATCH_SIZE = 500
PUBLIC_FALLBACK_FILES = {
    "g_assignee_disambiguated": {
        "fileName": "g_assignee_disambiguated.tsv.zip",
        "fileDownloadURI": (
            "https://zenodo.org/records/15783125/files/"
            "g_assignee_disambiguated.tsv.zip?download=1"
        ),
        "md5": "7fa0f23627570ce599d81d6fbb97fb98",
    },
    "g_patent": {
        "fileName": "g_patent.tsv.zip",
        "fileDownloadURI": (
            "https://zenodo.org/records/15783125/files/g_patent.tsv.zip?download=1"
        ),
        "md5": "f74fbde4b2adbf980b8e4ed5394f16d2",
    },
}


def _normalize_org(value: str) -> str:
    normalized = re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper())
    return re.sub(r"\s+", " ", normalized).strip()


def _matches_org(value: str, patterns: Sequence[str]) -> bool:
    candidate = _normalize_org(value)
    for pattern in patterns:
        expected = _normalize_org(pattern)
        if candidate == expected or candidate.startswith(expected + " "):
            return True
    return False


def _pick_column(fieldnames: Sequence[str], candidates: Sequence[str]) -> str:
    by_lower = {str(name).lower(): str(name) for name in fieldnames if name}
    for candidate in candidates:
        if candidate.lower() in by_lower:
            return by_lower[candidate.lower()]
    raise ValueError(
        f"Expected one of {', '.join(candidates)}; archive columns are: "
        f"{', '.join(str(name) for name in fieldnames)}"
    )


@contextmanager
def _open_delimited_rows(path: Path) -> Iterator[csv.DictReader]:
    """Open a TSV/CSV directly or the first matching member of a ZIP."""
    path = Path(path)
    if zipfile.is_zipfile(path):
        archive = zipfile.ZipFile(path)
        members = [
            name for name in archive.namelist()
            if not name.endswith("/") and name.lower().endswith((".tsv", ".txt", ".csv"))
        ]
        if not members:
            archive.close()
            raise ValueError(f"No delimited data file found in {path}")
        raw = archive.open(members[0], "r")
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
        try:
            delimiter = "," if members[0].lower().endswith(".csv") else "\t"
            yield csv.DictReader(text, delimiter=delimiter)
        finally:
            text.close()
            archive.close()
        return

    text = path.open("r", encoding="utf-8-sig", errors="replace", newline="")
    try:
        delimiter = "," if path.suffix.lower() == ".csv" else "\t"
        yield csv.DictReader(text, delimiter=delimiter)
    finally:
        text.close()


def collect_company_patent_ids(
    assignee_file: Path,
    assignee_patterns: Sequence[str],
) -> Tuple[Set[str], int]:
    """Return patent IDs whose disambiguated organization matches a company."""
    matched: Set[str] = set()
    scanned = 0
    with _open_delimited_rows(assignee_file) as rows:
        fieldnames = rows.fieldnames or []
        patent_col = _pick_column(fieldnames, ("patent_id", "patent_number", "patnum", "doc_id"))
        org_col = _pick_column(
            fieldnames,
            (
                "disambig_assignee_organization",
                "assignee_organization",
                "organization",
                "raw_assignee_organization",
            ),
        )
        for row in rows:
            scanned += 1
            patent_id = str(row.get(patent_col) or "").strip()
            if patent_id and _matches_org(row.get(org_col) or "", assignee_patterns):
                matched.add(patent_id)
    return matched, scanned


def collect_companies_patent_ids(
    assignee_file: Path,
    company_patterns: Mapping[str, Sequence[str]],
) -> Tuple[Dict[str, Set[str]], int]:
    """Scan the assignee archive once for a guarded batch of companies."""
    matched = {company_id: set() for company_id in company_patterns}
    normalized_patterns = {
        company_id: tuple(_normalize_org(pattern) for pattern in patterns)
        for company_id, patterns in company_patterns.items()
    }
    scanned = 0
    with _open_delimited_rows(assignee_file) as rows:
        fieldnames = rows.fieldnames or []
        patent_col = _pick_column(fieldnames, ("patent_id", "patent_number", "patnum", "doc_id"))
        org_col = _pick_column(
            fieldnames,
            (
                "disambig_assignee_organization",
                "assignee_organization",
                "organization",
                "raw_assignee_organization",
            ),
        )
        for row in rows:
            scanned += 1
            patent_id = str(row.get(patent_col) or "").strip()
            if not patent_id:
                continue
            organization = _normalize_org(row.get(org_col) or "")
            for company_id, patterns in normalized_patterns.items():
                if any(
                    organization == pattern or organization.startswith(pattern + " ")
                    for pattern in patterns
                ):
                    matched[company_id].add(patent_id)
    return matched, scanned


def iter_matching_patents(patent_file: Path, patent_ids: Set[str]) -> Iterable[Dict[str, object]]:
    """Stream normalized patent records for a preselected set of patent IDs."""
    with _open_delimited_rows(patent_file) as rows:
        fieldnames = rows.fieldnames or []
        patent_id_col = _pick_column(fieldnames, ("patent_id", "patent_number", "patnum", "doc_id"))
        optional_columns = {
            "number": ("patent_number", "patent_id", "patnum", "doc_id"),
            "title": ("patent_title", "title", "invention_title"),
            "date": ("patent_date", "grant_date", "date"),
            "abstract": ("patent_abstract", "abstract"),
            "claims": ("num_claims", "number_of_claims", "claims"),
        }
        selected: Dict[str, Optional[str]] = {}
        for key, candidates in optional_columns.items():
            try:
                selected[key] = _pick_column(fieldnames, candidates)
            except ValueError:
                selected[key] = None

        for row in rows:
            patent_id = str(row.get(patent_id_col) or "").strip()
            if patent_id not in patent_ids:
                continue
            number_col = selected["number"]
            number = str(row.get(number_col) or patent_id).strip() if number_col else patent_id
            claims = None
            claims_col = selected["claims"]
            if claims_col and row.get(claims_col):
                try:
                    claims = int(float(str(row[claims_col]).strip()))
                except (TypeError, ValueError):
                    claims = None
            yield {
                "source_patent_id": patent_id,
                "patent_number": number,
                "patent_title": row.get(selected["title"]) if selected["title"] else None,
                "patent_date": row.get(selected["date"]) if selected["date"] else None,
                "patent_abstract": row.get(selected["abstract"]) if selected["abstract"] else None,
                "num_claims": claims,
            }


def _parse_date(value: object):
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def _manifest_name(item: Dict[str, object]) -> str:
    return str(item.get("fileName") or item.get("fileNameText") or "")


def _select_manifest_file(files: Sequence[Dict[str, object]], stem: str) -> Dict[str, object]:
    matches = [item for item in files if stem in _manifest_name(item).lower()]
    if not matches:
        raise RuntimeError(f"USPTO {PRODUCT_ID} manifest does not contain {stem}")
    matches.sort(key=lambda item: str(item.get("fileLastModifiedDateTime") or ""), reverse=True)
    return matches[0]


def _download_public_file(file_info: Dict[str, object], destination: Path) -> Path:
    """Download a public USPTO-authored fallback archive atomically."""
    uri = str(file_info["fileDownloadURI"])
    expected_md5 = str(file_info.get("md5") or "")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.md5()
    try:
        with requests.get(
            uri,
            headers={"User-Agent": "WeThePeople-Patent-Sync/1.0"},
            stream=True,
            timeout=(30, 120),
        ) as response:
            response.raise_for_status()
            with partial.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        digest.update(chunk)
                        output.write(chunk)
        if expected_md5 and digest.hexdigest() != expected_md5:
            raise RuntimeError(
                f"Checksum mismatch for {destination.name}: "
                f"expected {expected_md5}, received {digest.hexdigest()}"
            )
        partial.replace(destination)
        return destination
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def resolve_bulk_files(
    cache_dir: Path,
    assignee_file: Optional[Path] = None,
    patent_file: Optional[Path] = None,
    download: bool = True,
) -> Tuple[Path, Path]:
    if bool(assignee_file) != bool(patent_file):
        raise ValueError("--assignee-file and --patent-file must be supplied together")
    if assignee_file and patent_file:
        return Path(assignee_file), Path(patent_file)

    manifest = list_files_for_product(PRODUCT_ID)
    using_public_fallback = not manifest
    if using_public_fallback:
        logger.warning(
            "USPTO ODP manifest unavailable; using the USPTO-authored "
            "PatentsView 2024 public archive fallback"
        )
        assignee_info = PUBLIC_FALLBACK_FILES["g_assignee_disambiguated"]
        patent_info = PUBLIC_FALLBACK_FILES["g_patent"]
    else:
        assignee_info = _select_manifest_file(manifest, "g_assignee_disambiguated")
        patent_info = _select_manifest_file(manifest, "g_patent")
    cache_dir = Path(cache_dir)
    assignee_path = cache_dir / _manifest_name(assignee_info)
    patent_path = cache_dir / _manifest_name(patent_info)
    if download:
        if not assignee_path.exists():
            if using_public_fallback:
                _download_public_file(assignee_info, assignee_path)
            else:
                download_product_file(assignee_info, assignee_path)
        if not patent_path.exists():
            if using_public_fallback:
                _download_public_file(patent_info, patent_path)
            else:
                download_product_file(patent_info, patent_path)
    return assignee_path, patent_path


def backfill_company(
    company_id: str,
    assignee_file: Path,
    patent_file: Path,
    dry_run: bool = False,
    max_inserts: Optional[int] = None,
) -> Dict[str, object]:
    db = SessionLocal()
    try:
        company = db.query(TrackedTechCompany).filter_by(company_id=company_id).first()
        if not company:
            raise ValueError(f"Unknown tracked tech company: {company_id}")
        patterns = get_tech_uspto_assignee_patterns(company_id, company.uspto_assignee_name)
        if not patterns:
            raise ValueError(f"No audited USPTO assignee identity for {company_id}")

        patent_ids, assignee_rows_scanned = collect_company_patent_ids(assignee_file, patterns)
        existing = {row[0] for row in db.query(TechPatent.patent_number).all()}
        inserted = 0
        matched_records = 0
        sample = []
        for patent in iter_matching_patents(patent_file, patent_ids):
            matched_records += 1
            number = str(patent["patent_number"])
            if len(sample) < 10:
                sample.append({"patent_number": number, "patent_title": patent.get("patent_title")})
            if dry_run or number in existing:
                continue
            db.add(TechPatent(
                company_id=company_id,
                patent_number=number,
                patent_title=patent.get("patent_title"),
                patent_date=_parse_date(patent.get("patent_date")),
                patent_abstract=patent.get("patent_abstract"),
                num_claims=patent.get("num_claims"),
                cpc_codes=None,
                dedupe_hash=hashlib.md5(number.encode("utf-8")).hexdigest(),
            ))
            existing.add(number)
            inserted += 1
            if inserted % BATCH_SIZE == 0:
                db.commit()
            if max_inserts and inserted >= max_inserts:
                break

        if dry_run:
            db.rollback()
        else:
            company.last_full_refresh_at = datetime.now(timezone.utc)
            db.commit()
        return {
            "company_id": company_id,
            "dry_run": dry_run,
            "assignee_rows_scanned": assignee_rows_scanned,
            "matched_patent_ids": len(patent_ids),
            "matched_patent_records": matched_records,
            "new_patents": inserted,
            "sample": sample,
        }
    finally:
        db.close()


def backfill_companies(
    company_ids: Sequence[str],
    assignee_file: Path,
    patent_file: Path,
    dry_run: bool = False,
    max_inserts_per_company: Optional[int] = None,
) -> Dict[str, object]:
    """Backfill multiple companies while streaming each USPTO archive once."""
    requested = list(dict.fromkeys(company_ids))
    if not requested:
        raise ValueError("At least one company ID is required")

    db = SessionLocal()
    try:
        companies = {
            company.company_id: company
            for company in db.query(TrackedTechCompany)
            .filter(TrackedTechCompany.company_id.in_(requested))
            .all()
        }
        missing = sorted(set(requested) - set(companies))
        if missing:
            raise ValueError(f"Unknown tracked tech companies: {missing}")

        patterns_by_company = {}
        for company_id in requested:
            company = companies[company_id]
            patterns = get_tech_uspto_assignee_patterns(company_id, company.uspto_assignee_name)
            if not patterns:
                raise ValueError(f"No audited USPTO assignee identity for {company_id}")
            patterns_by_company[company_id] = patterns

        patent_ids_by_company, assignee_rows_scanned = collect_companies_patent_ids(
            assignee_file,
            patterns_by_company,
        )
        owners_by_patent: Dict[str, Set[str]] = {}
        for company_id, patent_ids in patent_ids_by_company.items():
            for patent_id in patent_ids:
                owners_by_patent.setdefault(patent_id, set()).add(company_id)
        ambiguous_ids = {patent_id for patent_id, owners in owners_by_patent.items() if len(owners) > 1}
        unambiguous_ids = set(owners_by_patent) - ambiguous_ids

        existing = {row[0] for row in db.query(TechPatent.patent_number).all()}
        results = {
            company_id: {
                "company_id": company_id,
                "matched_patent_ids": len(patent_ids_by_company[company_id]),
                "matched_patent_records": 0,
                "new_patents": 0,
                "would_insert": 0,
                "sample": [],
            }
            for company_id in requested
        }

        for patent in iter_matching_patents(patent_file, unambiguous_ids):
            source_id = str(patent.get("source_patent_id") or "")
            owners = owners_by_patent.get(source_id) or set()
            if len(owners) != 1:
                continue
            company_id = next(iter(owners))
            company_result = results[company_id]
            company_result["matched_patent_records"] += 1
            number = str(patent["patent_number"])
            if len(company_result["sample"]) < 10:
                company_result["sample"].append(
                    {"patent_number": number, "patent_title": patent.get("patent_title")}
                )
            if number in existing:
                continue
            if max_inserts_per_company and company_result["would_insert"] >= max_inserts_per_company:
                continue
            company_result["would_insert"] += 1
            if dry_run:
                continue
            db.add(TechPatent(
                company_id=company_id,
                patent_number=number,
                patent_title=patent.get("patent_title"),
                patent_date=_parse_date(patent.get("patent_date")),
                patent_abstract=patent.get("patent_abstract"),
                num_claims=patent.get("num_claims"),
                cpc_codes=None,
                dedupe_hash=hashlib.md5(number.encode("utf-8")).hexdigest(),
            ))
            existing.add(number)
            company_result["new_patents"] += 1
            if sum(item["new_patents"] for item in results.values()) % BATCH_SIZE == 0:
                db.commit()

        if dry_run:
            db.rollback()
        else:
            refreshed_at = datetime.now(timezone.utc)
            for company_id in requested:
                companies[company_id].last_full_refresh_at = refreshed_at
            db.commit()
        return {
            "dry_run": dry_run,
            "assignee_rows_scanned": assignee_rows_scanned,
            "ambiguous_patent_ids_skipped": len(ambiguous_ids),
            "companies": [results[company_id] for company_id in requested],
        }
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill tech patents from USPTO ODP bulk data")
    parser.add_argument("--company-id", action="append", required=True)
    parser.add_argument("--assignee-file", type=Path)
    parser.add_argument("--patent-file", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-inserts", type=int)
    args = parser.parse_args()

    assignee_file, patent_file = resolve_bulk_files(
        cache_dir=args.cache_dir,
        assignee_file=args.assignee_file,
        patent_file=args.patent_file,
        download=True,
    )
    result = backfill_companies(
        company_ids=args.company_id,
        assignee_file=assignee_file,
        patent_file=patent_file,
        dry_run=args.dry_run,
        max_inserts_per_company=args.max_inserts,
    )
    logger.info("USPTO patent backfill result: %s", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

