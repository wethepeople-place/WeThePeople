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
from typing import Dict, Iterable, Iterator, Optional, Sequence, Set, Tuple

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
    if not manifest:
        raise RuntimeError("USPTO PVGPATDIS manifest is unavailable; verify USPTO_API_KEY")
    assignee_info = _select_manifest_file(manifest, "g_assignee_disambiguated")
    patent_info = _select_manifest_file(manifest, "g_patent")
    cache_dir = Path(cache_dir)
    assignee_path = cache_dir / _manifest_name(assignee_info)
    patent_path = cache_dir / _manifest_name(patent_info)
    if download:
        if not assignee_path.exists():
            download_product_file(assignee_info, assignee_path)
        if not patent_path.exists():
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill tech patents from USPTO ODP bulk data")
    parser.add_argument("--company-id", required=True)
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
    result = backfill_company(
        company_id=args.company_id,
        assignee_file=assignee_file,
        patent_file=patent_file,
        dry_run=args.dry_run,
        max_inserts=args.max_inserts,
    )
    logger.info("USPTO patent backfill result: %s", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

