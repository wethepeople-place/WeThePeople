import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from jobs import native_quotes as q
from models.sector_schemas import StockResponse


@pytest.mark.parametrize("key", q.LISTINGS)
def test_native_currency_round_trip(key):
    listing = q.LISTINGS[key]
    ticker, symbol, issuer, exchange, currency, _ = listing
    now = int(time.time())
    meta = dict(symbol=symbol, longName=issuer, exchangeName=exchange, currency=currency,
                instrumentType="EQUITY", regularMarketPrice=1234, regularMarketTime=now)
    for field, value in (("currency", "USD"), ("symbol", "OTHER"), ("longName", "Different"),
                         ("exchangeName", "NYSE"), ("regularMarketPrice", float("nan")),
                         ("regularMarketTime", now-8*86400), ("regularMarketTime", now+100)):
        with pytest.raises(ValueError):
            q.validate(listing, {**meta, field: value}, now)
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        assert q.snapshot(db, key) is None
        con = db.connection().connection
        con.execute(q.CREATE)
        table = "tracked_chemical_companies" if currency == "INR" else "tracked_transportation_companies"
        con.execute(f"CREATE TABLE {table}(company_id,ticker,display_name,is_active)")
        con.execute(f"INSERT INTO {table} VALUES(?,?,?,1)", (key[1], ticker, issuer))
        q.store(con, key, q.validate(listing, meta, now))
        q.store(con, key, (symbol, currency, 42, now-300))
        stock = StockResponse(latest_stock=q.snapshot(db, key)).latest_stock
        assert stock.native_quote.currency == currency and stock.native_quote.amount == 1234
        assert stock.price is None and stock.market_cap is None
        con.execute("UPDATE native_quotes SET traded_at=0")
        assert q.snapshot(db, key) is None
