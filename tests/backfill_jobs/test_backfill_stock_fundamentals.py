"""Database-contract tests for the cross-sector stock backfill."""

from __future__ import annotations

import sqlite3
import sys
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jobs import backfill_stock_fundamentals as job


EXPECTED_TABLE_TYPES = {
    "tracked_institutions": "institution",
    "tracked_companies": "company",
    "tracked_tech_companies": "tech_company",
    "tracked_defense_companies": "defense_company",
    "tracked_energy_companies": "energy_company",
    "tracked_transportation_companies": "transportation_company",
    "tracked_chemical_companies": "chemicals_company",
    "tracked_agriculture_companies": "agriculture_company",
    "tracked_education_companies": "education_company",
    "tracked_telecom_companies": "telecom_company",
}


def _stock_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE stock_fundamentals (
            id INTEGER PRIMARY KEY,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            ticker TEXT NOT NULL,
            snapshot_date TEXT NOT NULL,
            market_cap REAL,
            pe_ratio REAL,
            forward_pe REAL,
            peg_ratio REAL,
            price_to_book REAL,
            eps REAL,
            revenue_ttm REAL,
            profit_margin REAL,
            operating_margin REAL,
            return_on_equity REAL,
            dividend_yield REAL,
            dividend_per_share REAL,
            week_52_high REAL,
            week_52_low REAL,
            day_50_moving_avg REAL,
            day_200_moving_avg REAL,
            sector TEXT,
            industry TEXT,
            description TEXT,
            dedupe_hash TEXT NOT NULL UNIQUE
        )
        """
    )
    return conn


def _fields(**overrides):
    fields = {
        "snapshot_date": date.today().isoformat(),
        "market_cap": None,
        "pe_ratio": None,
        "profit_margin": None,
        "week_52_high": 100.0,
        "week_52_low": 80.0,
    }
    fields.update(overrides)
    return fields


def test_every_tracked_table_uses_the_reader_discriminator():
    assert {table: entity_type for table, _, entity_type in job.TABLES} == EXPECTED_TABLE_TYPES


def test_health_table_is_included_in_cross_sector_backfill():
    assert any(table == "tracked_companies" for table, _, _ in job.TABLES)


def test_iter_targets_emits_sector_specific_type():
    conn = _stock_db()
    conn.execute(
        "CREATE TABLE tracked_defense_companies "
        "(id INTEGER PRIMARY KEY, company_id TEXT, ticker TEXT, display_name TEXT, is_active INTEGER)"
    )
    conn.execute(
        "INSERT INTO tracked_defense_companies "
        "(company_id, ticker, display_name, is_active) "
        "VALUES ('aerovironment', 'AVAV', 'AeroVironment Inc.', 1)"
    )

    targets = list(job._iter_targets(conn, limit=0, restrict_table="tracked_defense_companies"))

    assert targets == [
        (
            "tracked_defense_companies",
            "company_id",
            "defense_company",
            "aerovironment",
            "AVAV",
            "AeroVironment Inc.",
        )
    ]


def test_iter_targets_ignores_inactive_entities():
    conn = _stock_db()
    conn.execute(
        "CREATE TABLE tracked_defense_companies "
        "(id INTEGER PRIMARY KEY, company_id TEXT, ticker TEXT, display_name TEXT, is_active INTEGER)"
    )
    conn.execute(
        "INSERT INTO tracked_defense_companies "
        "(company_id, ticker, display_name, is_active) "
        "VALUES ('spirit', 'SPR', 'Spirit AeroSystems', 0)"
    )

    assert list(job._iter_targets(conn, 0, "tracked_defense_companies")) == []


def test_price_only_snapshot_does_not_block_rich_retry():
    conn = _stock_db()
    job._insert_snapshot(conn, "defense_company", "aerovironment", "AVAV", _fields())
    conn.commit()

    assert job._has_fresh_snapshot(conn, "defense_company", "aerovironment") is False

    job._insert_snapshot(
        conn,
        "defense_company",
        "aerovironment",
        "AVAV",
        _fields(market_cap=9_500_000_000.0),
    )
    conn.commit()

    assert job._has_fresh_snapshot(conn, "defense_company", "aerovironment") is True
    row = conn.execute(
        "SELECT COUNT(*), market_cap FROM stock_fundamentals"
    ).fetchone()
    assert row == (1, 9_500_000_000.0)


def test_legacy_ticker_date_row_is_enriched_in_place():
    conn = _stock_db()
    today = date.today().isoformat()
    conn.execute(
        """
        INSERT INTO stock_fundamentals
            (entity_type, entity_id, ticker, snapshot_date, dedupe_hash)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("company", "abbvie", "ABBV", today, "legacy-ticker-date-hash"),
    )
    job._insert_snapshot(
        conn,
        "company",
        "abbvie",
        "ABBV",
        _fields(market_cap=300_000_000_000.0),
    )
    conn.commit()

    row = conn.execute(
        "SELECT COUNT(*), market_cap, dedupe_hash FROM stock_fundamentals"
    ).fetchone()
    assert row[0] == 1
    assert row[1] == 300_000_000_000.0
    assert row[2] == job._snapshot_hash("company", "abbvie", "ABBV", today)


def test_same_ticker_can_be_stored_for_multiple_sectors():
    conn = _stock_db()
    fields = _fields(market_cap=1_000_000_000.0)

    job._insert_snapshot(conn, "tech_company", "shared-tech", "SHRD", fields)
    job._insert_snapshot(conn, "defense_company", "shared-defense", "SHRD", fields)
    conn.commit()

    rows = conn.execute(
        "SELECT entity_type, entity_id, dedupe_hash FROM stock_fundamentals ORDER BY entity_type"
    ).fetchall()
    assert len(rows) == 2
    assert rows[0][2] != rows[1][2]


def test_database_url_resolves_to_the_mounted_sqlite_file(monkeypatch, tmp_path):
    db_path = tmp_path / "production.db"
    db_path.touch()
    monkeypatch.delenv("WTP_DB_PATH", raising=False)
    monkeypatch.setenv("WTP_DB_URL", f"sqlite:///{db_path.as_posix()}")

    assert job._resolve_db_path() == db_path.resolve()


def test_yield_repair_is_idempotent_and_preserves_other_sources():
    conn = _stock_db()
    job._insert_snapshot(conn, "institution", "aflac", "AFL", _fields(dividend_yield=2.03))
    job._insert_snapshot(conn, "institution", "other", "OTH", _fields(dividend_yield=0.034))
    conn.execute("UPDATE stock_fundamentals SET dedupe_hash='other-source' WHERE ticker='OTH'")
    job._repair_dividend_units(conn)
    job._repair_dividend_units(conn)
    yields = dict(conn.execute("SELECT ticker, round(dividend_yield, 4) FROM stock_fundamentals"))
    assert yields == {"AFL": 0.0203, "OTH": 0.034}


def test_ticker_repair_updates_reviewed_symbols_once():
    conn = _stock_db()
    for table, _, _ in job.TRACKED_TICKER_RENAMES:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {table} "
            "(id INTEGER PRIMARY KEY, ticker TEXT, is_active INTEGER)"
        )
    conn.execute("INSERT INTO tracked_institutions (ticker, is_active) VALUES ('FI', 1)")
    conn.execute("INSERT INTO tracked_transportation_companies (ticker, is_active) VALUES ('ERJ', 1)")

    assert job._repair_tracked_tickers(conn) == 2
    assert job._repair_tracked_tickers(conn) == 0
    assert conn.execute("SELECT ticker FROM tracked_institutions").fetchone()[0] == "FISV"
    assert conn.execute("SELECT ticker FROM tracked_transportation_companies").fetchone()[0] == "EMBJ"


def test_reliance_collision_repair_never_substitutes_us_reliance():
    conn = _stock_db()
    conn.execute(
        "CREATE TABLE tracked_chemical_companies "
        "(id INTEGER PRIMARY KEY, display_name TEXT, ticker TEXT, is_active INTEGER)"
    )
    conn.execute(
        "INSERT INTO tracked_chemical_companies (display_name, ticker, is_active) "
        "VALUES ('Reliance Industries Limited', 'RS', 1)"
    )

    assert job._repair_reliance_collision(conn) == 1
    assert job._repair_reliance_collision(conn) == 0
    assert conn.execute("SELECT ticker FROM tracked_chemical_companies").fetchone()[0] == "RELIANCE"


def test_reliance_collision_snapshot_is_removed_once():
    conn = _stock_db()
    job._insert_snapshot(
        conn,
        "chemicals_company",
        "reliance-industries",
        "RS",
        _fields(market_cap=10_000_000_000),
    )
    job._insert_snapshot(
        conn,
        "chemicals_company",
        "other-company",
        "RS",
        _fields(market_cap=20_000_000_000),
    )

    assert job._remove_reliance_collision_snapshot(conn) == 1
    assert job._remove_reliance_collision_snapshot(conn) == 0
    rows = conn.execute("SELECT entity_id, ticker FROM stock_fundamentals").fetchall()
    assert rows == [("other-company", "RS")]


def test_busy_stock_write_retries_same_snapshot(monkeypatch):
    db = _stock_db()
    attempts = []
    original = job._insert_snapshot

    def write(*args):
        attempts.append(args[-1])
        original(*args)
        if len(attempts) == 1:
            error = sqlite3.OperationalError("database is locked")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

    monkeypatch.setattr(job, "_insert_snapshot", write)
    monkeypatch.setattr(job.time, "sleep", lambda _: None)
    job._store_with_retry(db, "company", "example", "XYZ", {"market_cap": 1000})
    assert len(attempts) == 2
    assert attempts[0] is attempts[1]
    assert db.execute("select count(*) from stock_fundamentals").fetchone()[0] == 1


def test_stock_retry_does_not_hide_schema_error(monkeypatch):
    import pytest
    db = sqlite3.connect(":memory:")
    monkeypatch.setattr(job.time, "sleep", lambda _: pytest.fail("unexpected retry"))
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        job._store_with_retry(db, "company", "example", "XYZ", {})


def test_metadata_only_responses_are_not_market_snapshots():
    assert not job._has_market_data(None)
    assert not job._has_market_data({"description": "Old issuer", "market_cap": None})
    assert not job._has_market_data({"_current_price": 10, "snapshot_date": "2026-12-29"})
    assert job._has_market_data({"dividend_yield": 0})
    assert job._has_market_data({"week_52_high": 20})
