import datetime as dt
import json
import sqlite3

import pytest

from jobs import refresh_company_sec as sec


def test_fmr_directory_pin(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table tracked_institutions(institution_id,display_name,sec_cik,is_active);
        insert into tracked_institutions values('fidelity','Fidelity Investments (FMR LLC)',315066,1);
    """)
    monkeypatch.setattr(sec, "PROGRAMS", {"fidelity": sec.PROGRAMS["fidelity"]})
    target, = sec.program_targets(db)
    assert target[3] == "0000315066" and target[-1] == ("FMR LLC",)
    db.execute("update tracked_institutions set sec_cik=42")
    assert not list(sec.program_targets(db))


def test_fmr_amendment_period_and_primary_manager():
    xml = """<edgarSubmission xmlns="http://www.sec.gov/edgar/thirteenffiler">
      <headerData><submissionType>13F-HR/A</submissionType><filerInfo>
      <filer><credentials><cik>315066</cik></credentials></filer>
      <periodOfReport>03-31-2022</periodOfReport></filerInfo></headerData>
      <formData><coverPage><reportCalendarOrQuarter>03-31-2022</reportCalendarOrQuarter>
      <filingManager><name>FMR LLC</name></filingManager></coverPage>
      <otherManager><name>FMR LLC</name></otherManager></formData></edgarSubmission>"""
    args = ("0000315066", "13F-HR/A", ("FMR LLC",))
    assert "amendment for the quarter ended 2022-03-31" in sec.verify_document(*args, xml)
    notice = xml.replace("13F-HR/A", "13F-NT").replace("<coverPage>", "<coverPage><reportType>13F NOTICE</reportType>")
    assert "notice for the quarter" in sec.verify_document(args[0], "13F-NT", args[2], notice)
    assert not sec.verify_document(args[0], "13F-NT", args[2], notice.replace("13F NOTICE", "13F HOLDINGS REPORT"))
    for value in ("315066", "03-31-2022", "FMR LLC", "13F-HR/A"):
        assert not sec.verify_document(*args, xml.replace(value, "other", 1))


def test_ownership_requires_same_reporting_owner():
    xml = """<ownershipDocument><documentType>4</documentType>
      <issuer><issuerName>Example</issuerName></issuer>
      <reportingOwner><reportingOwnerId><rptOwnerCik>315066</rptOwnerCik>
      <rptOwnerName>FMR LLC</rptOwnerName></reportingOwnerId></reportingOwner>
      </ownershipDocument>"""
    args = ("0000315066", "4", ("FMR LLC",))
    assert sec.verify_document(*args, xml) == "FMR LLC ownership disclosure for Example"
    assert not sec.verify_document(*args, xml.replace("FMR LLC", "Other"))
    assert not sec.verify_document(*args, xml.replace("315066", "1"))


def test_program_without_ticker_and_deduplication(tmp_path, monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table tracked_chemical_companies(company_id,display_name,is_active);
        insert into tracked_chemical_companies values('arkema','Arkema SA',1);
        create table sec_chemical_filings(company_id, accession_number unique, form_type,
          filing_date, primary_doc_url, filing_url, description, dedupe_hash);
    """)
    monkeypatch.setattr(sec, "PROGRAMS", {"arkema": sec.PROGRAMS["arkema"]})
    monkeypatch.setattr(sec, "entities", lambda _: [])
    cik = "0001361053"
    accession = "0000123456-26-000001"
    item = {"cik": cik, "name": "ARKEMA", "tickers": [], "filings": {"recent": {
        "accessionNumber": [accession], "form": ["F-6"], "primaryDocument": ["cover.htm"],
        "filingDate": [dt.date.today().isoformat()]}}}
    path = tmp_path / (cik + ".json")
    path.write_text(json.dumps(item))
    assert sec.supplemental(db, tmp_path, cached=True) == 0
    doc = tmp_path / f"verified-{cik}-{accession}.txt"
    doc.write_text("Depositary shares ARKEMA INC (Exact name of issuer)")
    assert sec.supplemental(db, tmp_path, cached=True) == 0
    doc.write_text("Depositary shares <b>ARKEMA</b> (Exact name of issuer)")
    path.write_text(json.dumps({**item, "name": "Arkema Inc"}))
    assert sec.supplemental(db, tmp_path, cached=True) == 0
    path.write_text(json.dumps(item))
    assert sec.supplemental(db, tmp_path, cached=True) == 1
    assert sec.supplemental(db, tmp_path, write=True, cached=True) == 1
    assert sec.supplemental(db, tmp_path, write=True, cached=True) == 0
    assert db.execute("select company_id from sec_chemical_filings").fetchall() == [("arkema",)]
    db.execute("update tracked_chemical_companies set display_name='Other'")
    assert not list(sec.program_targets(db))


def test_notice_issuer_and_security_class():
    doc = """<notificationOfRemoval><issuer><cik>1234</cik></issuer>
      <exchange><entityName>Exchange</entityName></exchange>
      <descriptionClassSecurity>Class A Common Stock</descriptionClassSecurity>
      </notificationOfRemoval>"""
    assert sec.verify_document("0000001234", "25-NSE", (), doc)
    assert not sec.verify_document("0000001235", "25-NSE", (), doc)
    assert not sec.verify_document("0000001234", "25-NSE", (), doc.replace("Common Stock", "Purchase Rights"))


@pytest.mark.parametrize("security", [
    "Redeemable Warrants, each exercisable for one share of Common Stock",
    "Class A Common Stock Purchase Rights",
    "Common stock warrants", "Notes convertible into common shares",
    "Depositary Shares each representing two ordinary shares",
])
def test_underlying_shares_are_not_the_security_being_removed(security):
    assert not sec.is_equity_class(security)
    assert sec.is_equity_class(security + "; Class B Common Stock")


def test_special_form_identity():
    xml = "<edgarSubmission><primaryIssuer><cik>861966</cik><entityName>SOLVAY SA /FI</entityName></primaryIssuer></edgarSubmission>"
    assert sec.verify_document("0000861966", "D/A", ("Solvay SA",), xml)
    assert not sec.verify_document("0000861966", "D", ("Other",), xml)
    names = ("TD Bank US Holding Company",)
    assert sec.verify_document("0002046616", "40-APP", names, "Joint application by TD Bank US Holding Company")
    assert not sec.verify_document("0002046616", "40-APP", names, "TD Bank N.A.")


@pytest.mark.parametrize("primary", ["", "file.paper", "file.htm?arg", ".."])
def test_unsafe_or_unavailable_primary_document(primary):
    with pytest.raises(ValueError):
        sec.document_url("0000001234", {"filing_url": primary, "accession_number": "0000123456-26-000001"})


def test_issuer_targets_require_current_identity(tmp_path):
    row = ("sec_filings", "institution_id", "bank", "0000001234", "BK.A")
    path = tmp_path / "0000001234.json"
    data = {"name": "Example Bank", "cik": 1234, "tickers": ["BK-A"]}
    path.write_text(json.dumps(data))
    target, = sec.issuer_targets([row], tmp_path)
    assert target == (*row[:4], ("13F-HR", "13F-HR/A", "13F-NT", "13F-NT/A", "8-K/A", "D", "D/A", *sec.INDEX_FORMS), ("Example Bank",))
    tech, = sec.issuer_targets([("sec_tech_filings", "company_id", *row[2:])], tmp_path)
    assert tech[4] == target[4]
    assert not list(sec.issuer_targets([(*row[:4], None)], tmp_path))
    for changes in ({"name": ""}, {"cik": 4567}, {"tickers": ["OTHER"]}, {"tickers": []}):
        path.write_text(json.dumps({**data, **changes}))
        assert not list(sec.issuer_targets([row], tmp_path))


@pytest.mark.parametrize("kind,flag,valid", [
    ("8-K/A", "false", True), ("8-K", "/A", True), ("8-K", "true", False), ("10-Q/A", "true", False),
])
def test_current_report_amendment(kind, flag, valid):
    doc = f"""<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">
        <ix:nonNumeric name="dei:EntityCentralIndexKey">0000012345</ix:nonNumeric>
        <ix:nonNumeric name="dei:DocumentType">{kind}</ix:nonNumeric>
        <ix:nonNumeric name="dei:AmendmentFlag">{flag}</ix:nonNumeric></html>"""
    assert bool(sec.verify_document("0000012345", "8-K/A", ("Bank",), doc)) is valid
    assert not sec.verify_document("0000012346", "8-K/A", ("Bank",), doc)

def test_joint_filing_index():
    import pytest
    item = dict(form_type="S-8", accession_number="0000001234-26-000001",
                filing_url="https://www.sec.gov/test.htm", filing_date="2026-12-10")
    path = "/Archives/edgar/data/1234/000000123426000001/test.htm"
    raw = ('Form S-8 - SEC Accession No. 0000001234-26-000001 Filing Date 2026-12-10 '
           '(Filer) CIK : 0000005678 <tr><td>1</td><td>Report</td>'
           f'<td><a href="/ix?doc={path}">test.htm</a></td><td>S-8</td><td>123</td></tr>')
    assert sec.indexed_link("0000005678", item, raw) == "https://www.sec.gov" + path
    exhibit = raw.replace("<td>1", "<td>2").replace("test.htm", "fee.htm")
    assert sec.indexed_link("0000005678", dict(item, filing_url="fee.htm"), raw + exhibit).endswith(path)
    with pytest.raises(ValueError):
        sec.indexed_link("0000005678", item, exhibit)
    for field in ("S-8", "0000005678", "2026-12-10", "0000001234-26-000001", path):
        with pytest.raises(ValueError):
            sec.indexed_link("0000005678", item, raw.replace(field, "other"))
    with pytest.raises(ValueError):
        sec.indexed_link("0000005678", item, raw + raw.replace("/1234/", "/9999/"))
