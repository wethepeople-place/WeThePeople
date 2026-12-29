"""Keep exchange-specific local prices separate from USD stock fundamentals."""
import argparse
import math
import sqlite3
import time
from datetime import datetime, timezone, timedelta

import requests

# Directory symbol, exchange symbol, provider issuer, exchange, currency, UTC minutes.
LISTINGS = {
    ("chemicals_company", "upa"): ("UPL", "UPL.NS", "UPL Limited", "NSI", "INR", 330),
    ("chemicals_company", "reliance-industries"): (
        "RELIANCE", "RELIANCE.NS", "Reliance Industries Limited", "NSI", "INR", 330),
    ("transportation_company", "hyundai"): (
        "HYMTF", "005380.KS", "Hyundai Motor Company", "KSC", "KRW", 540),
}

CREATE = """CREATE TABLE IF NOT EXISTS native_quotes (
    entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, symbol TEXT NOT NULL,
    currency TEXT NOT NULL, amount REAL NOT NULL CHECK(amount > 0),
    traded_at INTEGER NOT NULL, PRIMARY KEY(entity_type, entity_id))"""


def validate(listing, meta, now):
    _, symbol, issuer, exchange, currency, _ = listing
    expected = (symbol, issuer, exchange, currency, "EQUITY")
    if tuple(meta.get(k) for k in ("symbol", "longName", "exchangeName", "currency", "instrumentType")) != expected:
        raise ValueError("Unexpected instrument")
    amount, ts = meta["regularMarketPrice"], meta["regularMarketTime"]
    if type(amount) not in (float, int) or not math.isfinite(amount) or amount <= 0:
        raise ValueError("Invalid price")
    if type(ts) is not int or not 0 <= now - ts <= 7 * 86400:
        raise ValueError("Invalid market timestamp")
    return symbol, currency, amount, ts


def store(db, key, quote):
    table = "tracked_chemical_companies" if key[0] == "chemicals_company" else "tracked_transportation_companies"
    row = db.execute(f"SELECT ticker,display_name FROM {table} WHERE company_id=? AND is_active=1",
                     (key[1],)).fetchone()
    if row != (LISTINGS[key][0], LISTINGS[key][2]):
        raise ValueError("Directory identity changed")
    db.execute("""INSERT INTO native_quotes VALUES (?,?,?,?,?,?)
        ON CONFLICT(entity_type,entity_id) DO UPDATE SET symbol=excluded.symbol,
        currency=excluded.currency,amount=excluded.amount,traded_at=excluded.traded_at
        WHERE excluded.traded_at >= native_quotes.traded_at""", (*key, *quote))


def snapshot(db, key):
    from sqlalchemy import inspect, text
    if key not in LISTINGS or not inspect(db.connection()).has_table("native_quotes"):
        return None
    row = db.execute(text("""SELECT symbol,currency,amount,traded_at FROM native_quotes
        WHERE entity_type=:kind AND entity_id=:slug"""), dict(kind=key[0], slug=key[1])).first()
    _, symbol, _, exchange, currency, minutes = LISTINGS[key]
    if not row or row[:2] != (symbol, currency) or not 0 <= time.time() - row.traded_at <= 7 * 86400:
        return None
    stamp = datetime.fromtimestamp(row.traded_at, timezone(timedelta(minutes=minutes)))
    return {"ticker": symbol, "snapshot_date": stamp.date().isoformat(),
            "native_quote": {"amount": row.amount, "currency": currency, "symbol": symbol,
                             "exchange": exchange, "as_of": stamp.isoformat(), "source": "Yahoo Finance"}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(f"file:{args.database}?mode={'rw' if args.apply else 'ro'}", uri=True, timeout=30)
    if args.apply:
        db.execute(CREATE)
    failed = False
    for key, listing in LISTINGS.items():
        try:
            response = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/" + listing[1],
                                    params={"interval": "1d", "range": "5d"},
                                    headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            response.raise_for_status()
            quote = validate(listing, response.json()["chart"]["result"][0]["meta"], time.time())
            if args.apply:
                with db:
                    store(db, key, quote)
            print(key, quote)
        except (requests.RequestException, ValueError, TypeError, IndexError, KeyError) as exc:
            print(key, type(exc).__name__)
            failed = True
        time.sleep(1)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
