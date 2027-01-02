"""Populate `stock_fundamentals` for every tracked entity that has a
ticker but lacks a recent snapshot.

Why a separate script:
  Existing per-sector sync jobs (sync_health_data, sync_finance_political_data,
  .) call Alpha Vantage. The free Alpha Vantage tier is 25 req/day -
  with ~545 tracked companies that's a 22-day backfill, and we'd
  burn the whole quota every time we onboarded a new sector. Yahoo's
  public chart endpoint is unauthenticated, no daily quota, and
  returns enough for the sidebar fields the app actually displays
  (price, 52-week range, market cap, P/E).

  This script walks every entity with a ticker, fetches via Yahoo,
  and inserts a StockFundamentals row. Idempotent: skips entities
  whose latest snapshot is from today.

What it persists:
  - `stock_fundamentals` row per (entity, ticker, today)

Usage:
  python jobs/backfill_stock_fundamentals.py
  python jobs/backfill_stock_fundamentals.py --dry-run
  python jobs/backfill_stock_fundamentals.py --limit 50
  python jobs/backfill_stock_fundamentals.py --table tracked_tech_companies
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("backfill_stock_fundamentals")


# (table, id_col, entity_type-for-stock_fundamentals).
# These discriminators are part of the API contract: every reader filters by
# the matching value before selecting the newest snapshot. Keep this list in
# sync with the sector router configs and the custom health/finance/tech
# routers. A generic "company" value makes rows invisible to most sectors.
TABLES = [
    ("tracked_institutions",                "institution_id", "institution"),
    ("tracked_companies",                   "company_id",     "company"),
    ("tracked_tech_companies",              "company_id",     "tech_company"),
    ("tracked_defense_companies",           "company_id",     "defense_company"),
    ("tracked_energy_companies",            "company_id",     "energy_company"),
    ("tracked_transportation_companies",    "company_id",     "transportation_company"),
    ("tracked_chemical_companies",          "company_id",     "chemicals_company"),
    ("tracked_agriculture_companies",       "company_id",     "agriculture_company"),
    ("tracked_education_companies",         "company_id",     "education_company"),
    ("tracked_telecom_companies",           "company_id",     "telecom_company"),
]

# Verified same-issuer ticker changes.  These are safe to apply because the
# legal/public company continued under the new symbol; acquisitions and
# take-private transactions are intentionally excluded.
TRACKED_TICKER_RENAMES = [
    ("tracked_agriculture_companies", "CNHI", "CNH"),
    ("tracked_chemical_companies", "CNHI", "CNH"),
    ("tracked_institutions", "BK", "BNY"),
    ("tracked_institutions", "FI", "FISV"),
    ("tracked_institutions", "FLT", "CPAY"),
    ("tracked_institutions", "NYCB", "FLG"),
    ("tracked_institutions", "SQ", "XYZ"),
    ("tracked_transportation_companies", "BMWYY", "BMWKY"),
    ("tracked_transportation_companies", "ERJ", "EMBJ"),
]


def _today_iso() -> str:
    return date.today().isoformat()


def _resolve_db_path() -> Path:
    """Resolve the canonical SQLite database used by the API container.

    Production exposes the mounted database through ``WTP_DB_URL`` while
    local one-off runs historically used ``WTP_DB_PATH``. Supporting both
    prevents a successful backfill from silently writing to a throwaway DB in
    the application directory.
    """
    explicit_path = os.getenv("WTP_DB_PATH")
    if explicit_path:
        return Path(explicit_path).expanduser().resolve()

    for env_name in ("WTP_DB_URL", "DATABASE_URL"):
        database_url = os.getenv(env_name, "")
        for prefix in ("sqlite+pysqlite:///", "sqlite:///"):
            if database_url.startswith(prefix):
                raw_path = database_url[len(prefix):]
                candidate = Path(raw_path)
                if not candidate.is_absolute():
                    candidate = ROOT / candidate
                return candidate.resolve()

    return (ROOT / "wethepeople.db").resolve()


def _snapshot_hash(
    entity_type: str,
    entity_id: str,
    ticker: str,
    snapshot_date: str,
) -> str:
    """Return an entity-aware snapshot identity.

    A ticker can legitimately appear in more than one sector. Hashing only
    ticker/date caused the first sector inserted to suppress every other one.
    """
    raw = "|".join((entity_type, entity_id, ticker.upper(), snapshot_date))
    return hashlib.sha256(raw.encode()).hexdigest()


def _has_fresh_snapshot(conn, entity_type: str, entity_id: str) -> bool:
    """True when today's row contains at least one displayed fundamental.

    Price-only Stooq fallbacks remain useful data, but they must not block a
    later yfinance retry from filling market cap, P/E, or profit margin.
    """
    row = conn.execute(
        "SELECT 1 FROM stock_fundamentals "
        "WHERE entity_type = ? AND entity_id = ? AND snapshot_date = ? "
        "AND (market_cap IS NOT NULL OR pe_ratio IS NOT NULL "
        "OR profit_margin IS NOT NULL) LIMIT 1",
        (entity_type, entity_id, _today_iso()),
    ).fetchone()
    return row is not None


def _iter_targets(conn, limit: int, restrict_table: str | None):
    """Yield (table, id_col, entity_type, entity_id, ticker, name) for
    rows that have a non-empty ticker. Caller filters fresh-snapshot
    rows so the count log matches what we actually attempt."""
    cur = conn.cursor()
    yielded = 0
    for table, id_col, entity_type in TABLES:
        if restrict_table and table != restrict_table:
            continue
        if limit and yielded >= limit:
            break
        try:
            sql = (
                f"SELECT {id_col}, ticker, display_name FROM {table} "
                f"WHERE is_active = 1 AND ticker IS NOT NULL AND ticker != '' "
                f"ORDER BY id"
            )
            cur.execute(sql)
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping %s: %s", table, exc)
            continue
        for row in cur.fetchall():
            yield table, id_col, entity_type, row[0], row[1], row[2]
            yielded += 1
            if limit and yielded >= limit:
                break


def _insert_snapshot(conn, entity_type: str, entity_id: str, ticker: str, fields: dict) -> None:
    """Write one StockFundamentals row. We use raw sqlite rather than
    SQLAlchemy here because this script runs as a thin standalone job
    against the same db file the API uses, and avoiding SA imports
    keeps cold-start fast for cron."""
    cols = [
        "entity_type", "entity_id", "ticker", "snapshot_date",
        "market_cap", "pe_ratio", "forward_pe", "peg_ratio", "price_to_book",
        "eps", "revenue_ttm", "profit_margin", "operating_margin", "return_on_equity",
        "dividend_yield", "dividend_per_share",
        "week_52_high", "week_52_low", "day_50_moving_avg", "day_200_moving_avg",
        "sector", "industry", "description", "dedupe_hash",
    ]
    snapshot_date = fields.get("snapshot_date") or _today_iso()
    dedupe_hash = _snapshot_hash(entity_type, entity_id, ticker, snapshot_date)
    values = [
        entity_type, entity_id, ticker, snapshot_date,
        fields.get("market_cap"), fields.get("pe_ratio"), fields.get("forward_pe"),
        fields.get("peg_ratio"), fields.get("price_to_book"),
        fields.get("eps"), fields.get("revenue_ttm"),
        fields.get("profit_margin"), fields.get("operating_margin"), fields.get("return_on_equity"),
        fields.get("dividend_yield"), fields.get("dividend_per_share"),
        fields.get("week_52_high"), fields.get("week_52_low"),
        fields.get("day_50_moving_avg"), fields.get("day_200_moving_avg"),
        fields.get("sector"), fields.get("industry"), fields.get("description"),
        dedupe_hash,
    ]
    placeholders = ",".join("?" * len(cols))
    update_cols = [col for col in cols if col != "dedupe_hash"]
    updates = ",".join(f"{col}=excluded.{col}" for col in update_cols)
    existing = conn.execute(
        "SELECT id FROM stock_fundamentals "
        "WHERE entity_type = ? AND entity_id = ? AND ticker = ? "
        "AND snapshot_date = ? ORDER BY id DESC LIMIT 1",
        (entity_type, entity_id, ticker, snapshot_date),
    ).fetchone()
    if existing:
        assignments = ",".join(f"{col}=?" for col in cols)
        conn.execute(
            f"UPDATE stock_fundamentals SET {assignments} WHERE id=?",
            [*values, existing[0]],
        )
        return
    conn.execute(
        f"INSERT INTO stock_fundamentals ({','.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(dedupe_hash) DO UPDATE SET {updates}",
        values,
    )


def run(limit: int, dry_run: bool, restrict_table: str | None) -> int:
    db_path = _resolve_db_path()
    if not db_path.exists():
        log.error("DB not found at %s", db_path)
        return 1
    # Production workers share the database volume across containers.
    if sys.platform.startswith("linux") and not dry_run:
        import fcntl

        with db_path.with_suffix(".stock-sync.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _run_targets(db_path, limit, dry_run, restrict_table)
    return _run_targets(db_path, limit, dry_run, restrict_table)


def _repair_dividend_units(conn: sqlite3.Connection) -> None:
    """Convert this importer's existing Yahoo yields once. Other writers use different hashes."""
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS stock_import_migrations (name TEXT PRIMARY KEY)")
        inserted = conn.execute(
            "INSERT OR IGNORE INTO stock_import_migrations VALUES (?)", ("yahoo_yield_fraction",)
        )
        if inserted.rowcount == 0:
            return
        conn.create_function("stock_import_hash", 4, _snapshot_hash)
        conn.execute("""
            UPDATE stock_fundamentals SET dividend_yield = dividend_yield / 100.0
            WHERE dividend_yield IS NOT NULL
              AND dedupe_hash = stock_import_hash(entity_type, entity_id, ticker, snapshot_date)
        """)


def _repair_tracked_tickers(conn: sqlite3.Connection) -> int:
    """Apply reviewed same-issuer ticker changes once and return rows changed."""
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS stock_import_migrations (name TEXT PRIMARY KEY)")
        inserted = conn.execute(
            "INSERT OR IGNORE INTO stock_import_migrations VALUES (?)",
            ("tracked_ticker_renames_2026_12_01",),
        )
        if inserted.rowcount == 0:
            return 0
        changed = 0
        for table, old_ticker, new_ticker in TRACKED_TICKER_RENAMES:
            result = conn.execute(
                f"UPDATE {table} SET ticker = ? WHERE ticker = ?",
                (new_ticker, old_ticker),
            )
            changed += max(result.rowcount, 0)
        return changed


def _repair_reliance_collision(conn: sqlite3.Connection) -> int:
    """Undo the short-lived RS mapping if the earlier cleanup reached production."""
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS stock_import_migrations (name TEXT PRIMARY KEY)")
        inserted = conn.execute(
            "INSERT OR IGNORE INTO stock_import_migrations VALUES (?)",
            ("restore_reliance_industries_ticker_2026_12_01",),
        )
        if inserted.rowcount == 0:
            return 0
        result = conn.execute(
            "UPDATE tracked_chemical_companies SET ticker = 'RELIANCE' "
            "WHERE ticker = 'RS' AND display_name = 'Reliance Industries Limited'"
        )
        return max(result.rowcount, 0)


def _remove_reliance_collision_snapshot(conn: sqlite3.Connection) -> int:
    """Remove any RS snapshot attached to the unrelated Reliance Industries entity."""
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS stock_import_migrations (name TEXT PRIMARY KEY)")
        inserted = conn.execute(
            "INSERT OR IGNORE INTO stock_import_migrations VALUES (?)",
            ("remove_wrong_reliance_snapshot_2026_12_01",),
        )
        if inserted.rowcount == 0:
            return 0
        result = conn.execute(
            "DELETE FROM stock_fundamentals "
            "WHERE entity_type = 'chemicals_company' "
            "AND entity_id = 'reliance-industries' AND ticker = 'RS'"
        )
        return max(result.rowcount, 0)


def _has_market_data(fields: dict | None) -> bool:
    """Do not let provider metadata alone supersede a valid snapshot."""
    return bool(fields) and any(fields.get(key) is not None for key in (
        "market_cap", "pe_ratio", "forward_pe", "peg_ratio", "price_to_book",
        "eps", "revenue_ttm", "profit_margin", "operating_margin", "return_on_equity",
        "dividend_yield", "dividend_per_share", "week_52_high", "week_52_low",
        "day_50_moving_avg", "day_200_moving_avg",
    ))


def _store_with_retry(conn, entity_type, entity_id, ticker, fields):
    """Retry just the write transaction, without fetching the quote twice."""
    for attempt in range(4):
        try:
            with conn:
                _insert_snapshot(conn, entity_type, entity_id, ticker, fields)
            return
        except sqlite3.OperationalError as error:
            code = getattr(error, "sqlite_errorcode", 0) & 0xff
            if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or attempt == 3:
                raise
            log.warning("Stock write busy for %s/%s, retry %s", entity_type, entity_id, attempt + 1)
            time.sleep(2 ** attempt)


def _run_targets(db_path: Path, limit: int, dry_run: bool, restrict_table: str | None) -> int:
    conn = sqlite3.connect(db_path, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL;")

    if dry_run:
        client_fetch = None
    else:
        _repair_dividend_units(conn)
        renamed = _repair_tracked_tickers(conn)
        if renamed:
            log.info("updated %d tracked ticker records", renamed)
        corrected = _repair_reliance_collision(conn)
        if corrected:
            log.info("restored %d Reliance Industries ticker record", corrected)
        removed = _remove_reliance_collision_snapshot(conn)
        if removed:
            log.info("removed %d mismatched Reliance Industries snapshot", removed)
        # Imported lazily so a misconfigured env can still --dry-run.
        from connectors.yahoo_finance import fetch_overview as client_fetch  # noqa

    seen = 0
    fresh_skipped = 0
    written = 0
    failed = 0
    t0 = time.time()
    for table, id_col, entity_type, entity_id, ticker, name in _iter_targets(conn, limit, restrict_table):
        seen += 1
        if _has_fresh_snapshot(conn, entity_type, entity_id):
            fresh_skipped += 1
            continue

        if dry_run:
            log.info("DRY: would fetch %s (%s) for %s/%s", ticker, name, table, entity_id)
            continue

        fields = client_fetch(ticker)
        if not _has_market_data(fields):
            failed += 1
            log.info("? %s (%s): no usable snapshot from market providers", ticker, name)
            continue

        _store_with_retry(conn, entity_type, entity_id, ticker, fields)
        written += 1
        price = fields.get("_current_price")
        log.info("+ %s (%s): $%s, mcap=%s",
                 ticker, name, price,
                 f"{fields.get('market_cap'):,.0f}" if fields.get("market_cap") else "?")

        # 1s polite delay handled inside fetch_overview (between chart
        # and quote calls). Add a small tail-delay so we don't burst
        # consecutive entities.
        time.sleep(0.25)

    elapsed = time.time() - t0
    log.info(
        "done. seen=%d fresh_skipped=%d written=%d failed=%d in %.1fs",
        seen, fresh_skipped, written, failed, elapsed,
    )
    conn.close()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit", type=int, default=0, help="0 = unlimited")
    p.add_argument("--table", default=None,
                   help="Restrict to one table (e.g. tracked_tech_companies)")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    return run(limit=args.limit, dry_run=args.dry_run, restrict_table=args.table)


if __name__ == "__main__":
    raise SystemExit(main())

