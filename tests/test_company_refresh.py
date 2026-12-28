import datetime
import json
import sqlite3

from jobs import refresh_company_sec as sec
from jobs.refresh_company_finance import financial
from jobs.refresh_company_fuel import vehicle
from jobs.refresh_company_ratings import variants
from jobs.refresh_company_vehicles import parse


def test_edgar_checks_identity_and_duplicates(tmp_path, monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("""create table sec_filings(institution_id,accession_number unique,form_type,
        filing_date,primary_doc_url,filing_url,description,dedupe_hash)""")
    monkeypatch.setattr(sec, "entities", lambda _: [
        ("sec_filings", "institution_id", "wrong", "0000001234", "OTHER"),
        ("sec_filings", "institution_id", "right", "0000001234", "BANK")])
    data = {"cik": 1234, "tickers": ["BANK"], "filings": {"recent": {
        "accessionNumber": ["0000001234-26-000001"], "form": ["4"],
        "filingDate": [datetime.date.today().isoformat()]}}}
    (tmp_path / "0000001234.json").write_text(json.dumps(data))
    assert sec.refresh(db, tmp_path, True) == 1
    assert sec.refresh(db, tmp_path, True) == 0
    assert db.execute("select institution_id from sec_filings").fetchone() == ("right",)


def test_bank_identity_and_thousands():
    row = dict(CERT=913, NAME="NORTHERN TRUST CO", REPDTE="20260930", ASSET=120)
    assert financial("northern-trust", row)[2] == 120000
    assert financial("northern-trust", dict(row, NAME="OTHER")) is None


def test_vehicle_variant_lookup():
    pages = iter([[{"ModelYear": 2025, "Make": "FORD", "Model": "X", "VehicleId": 0}],
                  [{"VehicleId": 42, "VehicleDescription": "X AWD"}],
                  [{"OverallRating": "Not Rated", "RolloverRating": "4"}]])
    row, = variants(lambda _: next(pages), 2025, "FORD")
    assert row[1:9] == ("42", "FORD", "X AWD", 2025, None, None, None, 4)


def test_complaint_excludes_free_text():
    fields = [""] * 51
    fields[1], fields[3], fields[5], fields[16], fields[19] = "123", "FORD", "2024", "20260110", "private"
    row = parse("\t".join(fields).encode(), "cmpl")
    assert row[0] == "ford" and "private" not in row


def test_fuel_negative_sentinels():
    row = vehicle(dict(make="Ford", model="Test", year="2025", id="111", fuelType="Gasoline",
                       VClass="Car", co2TailpipeGpm="-1", comb08="33"))
    assert row[7:9] == (33, None)
