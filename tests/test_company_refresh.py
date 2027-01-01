import datetime
import json
import sqlite3

from jobs import refresh_company_sec as sec
from jobs.refresh_company_finance import financial
from jobs.refresh_company_fuel import vehicle
from jobs.refresh_company_ratings import variants
from jobs.refresh_company_vehicles import parse


def test_fuel_download_retries_temporary_failures(monkeypatch):
    import pytest
    import requests
    from jobs import refresh_company_fuel as fuel

    response = requests.Response()
    monkeypatch.setattr(fuel.requests, "get", lambda *a, **kw: response)
    response.status_code = 503
    with pytest.raises(SystemExit) as err:
        fuel.download()
    assert err.value.code == 75
    response.status_code = 404
    with pytest.raises(requests.HTTPError):
        fuel.download()
    response.status_code = 200
    response._content = b"archive"
    assert fuel.download() == b"archive"
    for error in (requests.ConnectionError, requests.Timeout):
        def unavailable(*args, **kwargs):
            raise error()
        monkeypatch.setattr(fuel.requests, "get", unavailable)
        with pytest.raises(SystemExit) as err:
            fuel.download()
        assert err.value.code == 75


def test_fuel_ornl_fallback(monkeypatch):
    import requests
    from jobs import refresh_company_fuel as fuel

    def get(url, timeout):
        if url.startswith("https://www.fueleconomy.gov/"):
            raise requests.ConnectionError()
        assert url == "https://mpg3.dmz.ornl.gov/feg/epadata/vehicles.csv.zip"
        response = requests.Response()
        response.status_code = 200
        response._content = b"mirror"
        return response

    monkeypatch.setattr(fuel.requests, "get", get)
    assert fuel.download() == b"mirror"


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


def test_rating_model_with_embedded_slash():
    name = "TUNDRA HYBRID W/ ISODYNAMIC PERFORMANCE SEAT"
    paths = []

    def fetch(path):
        paths.append(path)
        if path.endswith("TOYOTA"):
            return [{"Make": "TOYOTA", "ModelYear": 2026, "Model": name}]
        if "/model/" in path:
            return [{"VehicleId": 21672}, {"VehicleId": 21673}]
        return [{"OverallRating": "5"}]

    assert len(list(variants(fetch, 2026, "TOYOTA", name))) == 2
    assert paths[1].endswith("TUNDRA%20HYBRID%20W/%20ISODYNAMIC%20PERFORMANCE%20SEAT")


def test_issuer_evidence_is_limited_to_sec_links():
    from jobs.reconcile_company_issuers import archive_cik
    assert archive_cik("https://www.sec.gov/Archives/edgar/data/1234/ABC/") == "0000001234"
    assert archive_cik("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=12400&type=10-Q") == "0000012400"
    assert archive_cik("https://another.example/Archives/edgar/data/1234/") is None


def test_reversible_company_correction(tmp_path):
    from jobs.reconcile_company_issuers import plan, apply
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        create table tracked_tech_companies(company_id,display_name,sec_cik);
        create table sec_tech_filings(id integer primary key, company_id,accession_number unique,
            form_type,filing_date,primary_doc_url,filing_url,description,dedupe_hash);
        create table system_events(id integer primary key,publish_state,event_type,payload_json,
            source_url,suppression_reason,updated_at);
        insert into tracked_tech_companies values('abc','ABC','0000000001');
        insert into sec_tech_filings values(10,'abc','0000000001-22-000001','8-K','2022-02-02',
            null,'https://www.sec.gov/Archives/edgar/data/1/a/',null,'a');
        insert into sec_tech_filings values(11,'abc','0000000003-22-000002','8-K','2022-03-02',
            null,'https://www.sec.gov/Archives/edgar/data/3/b/',null,'b');
    """)
    old = dict(db.execute("select * from sec_tech_filings where id=10").fetchone())
    for cik in (1, 2):
        data = {"cik": cik, "name": str(cik), "filings": {"recent": {
            "accessionNumber": ["0000000002-22-000001"], "form": ["8-K"],
            "filingDate": ["2022-05-01"]}}}
        (tmp_path / f"{cik:010}.json").write_text(json.dumps(data))
    manifest = [["tech","abc","0000000001","0000000002","0000000001","ABC"]]
    for _ in range(2):
        with db:
            apply(db, list(plan(db, tmp_path, manifest)))
    assert db.execute("select count(*) from sec_tech_filings").fetchone()[0] == 2
    assert db.execute("select count(*) from company_issuer_archive").fetchone()[0] == 1
    assert json.loads(db.execute("select original_row from company_issuer_archive").fetchone()[0]) == old


def test_smog_scores_and_replay():
    import pytest
    from jobs.refresh_company_fuel import smog_scores, update_smog

    records = [dict(id=i, score=v, scoreAlt="10") for i, v in
               [("1", "6.0"), ("1", "6"), ("2", "4"), ("2", "5"), ("3", "-1"), ("4", "8")]]
    scores = smog_scores(records, {"1", "2", "3"})
    assert scores == {"1": 6, "2": None}
    for invalid in ("0", "11", "3.5", "nan", "-1"):
        with pytest.raises(ValueError):
            smog_scores([dict(id="1", score=invalid)], {"1"})
    db = sqlite3.connect(":memory:")
    db.execute("create table fuel_economy_vehicles(company_id,vehicle_id,dedupe_hash,smog_rating)")
    rows = [("company", str(i), str(i)) for i in range(1, 5)]
    db.executemany("insert into fuel_economy_vehicles values(?,?,?,7)", rows)
    update_smog(db, rows, scores)
    assert db.execute("select smog_rating from fuel_economy_vehicles order by vehicle_id").fetchall() == [
        (6,), (None,), (7,), (7,)]
    before = db.total_changes
    update_smog(db, rows, scores)
    assert db.total_changes == before
