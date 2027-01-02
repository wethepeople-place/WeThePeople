"""Incremental EDGAR import for the InterServer SQLite database."""
import argparse
import datetime as dt
import html
import json
import pathlib
import re
import sqlite3
import time
import xml.etree.ElementTree as ET

import requests

from connectors.sec_edgar import HEADERS, SUBMISSIONS_BASE, extract_filings

SECTORS = "finance health tech energy defense transportation agriculture chemical education telecom".split()


def entities(db):
    for sector in SECTORS:
        tracked = {"finance": "tracked_institutions", "health": "tracked_companies"}.get(
            sector, f"tracked_{sector}_companies")
        key = "institution_id" if sector == "finance" else "company_id"
        table = "sec_filings" if sector == "finance" else f"sec_{sector}_filings"
        for slug, cik, ticker in db.execute(
                f"select {key},sec_cik,ticker from {tracked} where is_active=1 and sec_cik is not null"):
            if str(cik).isdigit() and int(cik):
                yield table, key, slug, str(cik).zfill(10), ticker


def download(db, folder, extra=()):
    session = requests.Session()
    session.headers.update(HEADERS)
    failures = 0
    ciks = list(dict.fromkeys(row[3] for row in entities(db)))
    for i, cik in enumerate(dict.fromkeys(ciks + list(extra))):
        path = folder / f"{cik}.json"
        if path.exists() and time.time() - path.stat().st_mtime < 3600:
            continue
        time.sleep(.24)
        try:
            response = session.get(SUBMISSIONS_BASE.format(cik=cik), timeout=15)
            if response.status_code == 404:
                print("unavailable", cik)
                failures += 1
                continue
            if response.status_code in (403, 429):
                raise RuntimeError(f"SEC requested stop {response.status_code}")
            response.raise_for_status()
            data = response.json()
            if int(data["cik"]) != int(cik) or not data.get("filings", {}).get("recent"):
                raise ValueError("invalid submissions")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
        except (requests.RequestException, KeyError, ValueError) as exc:
            failures += 1
            print("fetch failed", cik, str(exc)[:120], flush=True)
            if failures >= 40:
                raise RuntimeError("Repeated EDGAR failures") from exc
        if i % 50 == 0:
            print("checked", i+1, "of", len(ciks), flush=True)
    return failures


def normalize(ticker):
    return re.sub(r"[^A-Z0-9]", "", (ticker or "").upper())


def refresh(db, folder, write=False):
    today = dt.date.today()
    total = checked = 0
    for table, key, slug, cik, ticker in entities(db):
        path = folder / f"{cik}.json"
        if not path.exists() or time.time() - path.stat().st_mtime > 7200:
            print("missing", slug, cik)
            continue
        data = json.loads(path.read_text())
        if int(data["cik"]) != int(cik) or not normalize(ticker) or normalize(ticker) not in {
                normalize(t) for t in data.get("tickers", [])}:
            print("review", slug, ticker, data.get("name"), data.get("tickers", [])[:3])
            continue
        forms = ["10-K", "10-Q", "8-K", "S-1", "DEF 14A", "6-K", "20-F"]
        if table == "sec_filings":
            forms.extend(["4", "4/A"])
        items = extract_filings(data, form_types=forms, limit=1000)
        existing = {r[0] for r in db.execute(
            f"select accession_number from {table} where {key}=?", (slug,))}
        batch = []
        for item in items:
            acc = item["accession_number"]
            if acc in existing or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
                continue
            when = dt.date.fromisoformat(item["filing_date"])
            if not today - dt.timedelta(days=120) <= when <= today:
                continue
            batch.append((slug, acc, item["form_type"], when.isoformat(), item["filing_url"],
                          item["index_url"], item["description"], item["dedupe_hash"]))
        checked += 1
        if batch:
            if write:
                before = db.total_changes
                with db:
                    db.executemany(
                        f"insert into {table} ({key},accession_number,form_type,filing_date,"
                        "primary_doc_url,filing_url,description,dedupe_hash) values(?,?,?,?,?,?,?,?) "
                        "on conflict(accession_number) do nothing", batch)
                total += db.total_changes - before
            else:
                total += len(batch)
    print("verified", checked, "inserted" if write else "candidates", total)
    if not checked:
        raise RuntimeError("No verified issuers")
    return total


# Reviewed SEC programs can have their own CIK and no traded symbol.
# Pin both sides of the relationship. Never copy a program CIK to the directory.
DEPOSITARY = ("F-6", "F-6EF", "F-6 POS", "F-6/A")
PROGRAMS = {
    # slug: (directory name, SEC CIKs, accepted issuer spellings)
    "air-liquide": ("Air Liquide S.A.", ("0001161167", "0001557334"), ("L Air Liquide SA",)),
    "arkema": ("Arkema SA", ("0001361053",), ("Arkema",)),
    "brenntag": ("Brenntag SE", ("0001533945",), ("Brenntag AG",)),
    "chemtura": ("Lanxess AG", ("0001311307",), ()),
    "clariant": ("Clariant AG", ("0001366235",), ()),
    "covestro": ("Covestro AG", ("0001661339",), ()),
    "evonik": ("Evonik Industries AG", ("0001634157",), ("Evonik Industries",)),
    "fidelity": ("Fidelity Investments (FMR LLC)", ("0000315066",), ("FMR LLC",)),
    "henkel": ("Henkel AG & Co. KGaA", ("0001753702",), ()),
    "nippon-paint": ("Nippon Paint Holdings Co., Ltd.", ("0001926289",), ()),
    "nufarm": ("Nufarm Limited", ("0001655964",), ("Nufarm Ltd",)),
    "roche": ("Roche Holding AG", ("0000889131",), ("Roche Holding Ltd", "Roche Holding Limited")),
    "shin-etsu": ("Shin-Etsu Chemical Co., Ltd.", ("0001442651",), ()),
    "siemens-healthineers": ("Siemens Healthineers AG", ("0001738519",), ()),
    "sika": ("Sika AG", ("0001575851",), ()),
    "solvay": ("Solvay SA", ("0000861966",), ()),
    "td-bank": ("TD Bank US Holding Company", ("0002046616",), ("TD Bank US Holding Co",)),
    "wacker-chemie": ("Wacker Chemie AG", ("0001453648",), ()),
}


def program_targets(db):
    for slug, (name, ciks, aliases) in PROGRAMS.items():
        tracked, dest, key, forms = (
            "tracked_chemical_companies", "sec_chemical_filings", "company_id", DEPOSITARY)
        if slug in ("roche", "siemens-healthineers"):
            tracked, dest = "tracked_companies", "sec_health_filings"
        elif slug == "fidelity":
            row = db.execute(
                "select display_name, sec_cik from tracked_institutions "
                "where institution_id=? and is_active=1", (slug,)).fetchone()
            if row and row[0] == name and str(row[1]).zfill(10) == ciks[0]:
                forms = ("13F-HR", "13F-HR/A", "D", "D/A", "4", "4/A")
                yield "sec_filings", "institution_id", slug, ciks[0], forms, aliases
            else:
                print("review program identity", slug)
            continue
        elif slug == "td-bank":
            tracked, dest, key, forms = "tracked_institutions", "sec_filings", "institution_id", ("40-APP",)
        elif slug == "solvay":
            forms = ("D", "D/A")
        row = db.execute(f"select display_name from {tracked} where {key}=? and is_active=1", (slug,)).fetchone()
        if row and row[0] == name:
            for cik in ciks:
                yield dest, key, slug, cik, forms, (name, *aliases)
        else:
            print("review program identity", slug)


def issuer_key(name):
    return normalize(re.sub(r"\s*/\s*(ADR|FI)$", "", name, flags=re.I).replace("&", " and "))


def verify_document(cik, form, names, content):
    if form == "8-K/A":
        # The filing manifest and inline document type identify the form.
        # A boolean AmendmentFlag alone is inconsistent across issuers.
        root = ET.fromstring(content)
        facts = {}
        for node in root.iter("{http://www.xbrl.org/2013/inlineXBRL}nonNumeric"):
            key = node.get("name")
            if key in ("dei:EntityCentralIndexKey", "dei:DocumentType", "dei:AmendmentFlag"):
                facts.setdefault(key, set()).add("".join(node.itertext()).strip())
        if facts.get("dei:EntityCentralIndexKey") != {cik}:
            return None
        types = facts.get("dei:DocumentType")
        if types == {form} or (types == {"8-K"} and facts.get("dei:AmendmentFlag") == {"/A"}):
            return f"{names[0]} current report amendment (Form 8-K/A)"
        return None
    if form in ("13F-HR", "13F-HR/A", "13F-NT", "13F-NT/A"):
        root = ET.fromstring(content)
        ns = {"": "http://www.sec.gov/edgar/thirteenffiler"}
        header = "headerData/filerInfo/"
        cover = "formData/coverPage/"
        period = root.findtext(cover + "reportCalendarOrQuarter", "", ns)
        if (root.tag != "{" + ns[""] + "}edgarSubmission"
                or root.findtext("headerData/submissionType", "", ns) != form
                or root.findtext(header + "filer/credentials/cik", "", ns).zfill(10) != cik
                or root.findtext(header + "periodOfReport", "", ns) != period
                or issuer_key(root.findtext(cover + "filingManager/name", "", ns)) != issuer_key(names[0])):
            return None
        day = dt.datetime.strptime(period, "%m-%d-%Y").date()
        if form.startswith("13F-NT"):
            if root.findtext(cover + "reportType", "", ns) != "13F NOTICE":
                return None
            label = "Form 13F notice"
        else:
            label = "holdings report"
        if form.endswith("/A"):
            label += " amendment"
        return f"{names[0]} {label} for the quarter ended {day.isoformat()}"
    if form in ("4", "4/A"):
        root = ET.fromstring(content)
        issuer = root.findtext("issuer/issuerName", "").strip()
        if root.tag != "ownershipDocument" or root.findtext("documentType") != form or not issuer:
            return None
        for owner in root.findall("reportingOwner/reportingOwnerId"):
            if (owner.findtext("rptOwnerCik", "").zfill(10) == cik
                    and issuer_key(owner.findtext("rptOwnerName", "")) == issuer_key(names[0])):
                return f"{names[0]} ownership disclosure for {issuer}"
        return None
    if form == "25-NSE" or form in ("D", "D/A"):
        root = ET.fromstring(content)
        if form == "25-NSE":
            security = root.findtext("descriptionClassSecurity") or ""
            exchange = root.findtext("exchange/entityName")
            if (root.tag == "notificationOfRemoval" and exchange
                    and root.findtext("issuer/cik", "").zfill(10) == cik
                    and is_equity_class(security)):
                return f"Exchange removal notice filed by {exchange} for {security}"
        elif (root.findtext("submissionType", form) == form
              and root.findtext("primaryIssuer/cik", "").zfill(10) == cik
              and issuer_key(root.findtext("primaryIssuer/entityName", "")) == issuer_key(names[0])):
            return f"{form} exempt offering notice for {names[0]}"
        return None
    cover = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", content)).split())[:1400]
    if form == "40-APP":
        if normalize(names[0]) in normalize(cover):
            return f"Investment Company Act application naming {names[0]}"
    elif form in DEPOSITARY and "DEPOSITARY" in normalize(cover):
        # Require the issuer label to follow the name, not just a mention elsewhere.
        before_label = re.split(r"\(\s*exact name of issuer", cover, flags=re.I)
        if len(before_label) > 1 and any(normalize(before_label[0]).endswith(normalize(n)) for n in names):
            return f"{form} depositary share filing for {names[0]}"
    return None


def is_equity_class(description):
    # A warrant may mention the shares it can buy. Only consider the
    # security named at the beginning of each independently listed class.
    return any(re.match(
        r"^(?:class\s+[a-z0-9.-]+\s+)?(?:common (?:stock|shares|units)|ordinary shares|"
        r"subordinate voting shares)\b(?!\s+(?:warrants?|purchase rights?|rights?|options?)\b)",
        part.strip(), re.I,
    ) for part in description.split(";"))


def document_url(cik, item):
    primary = (item["filing_url"] or "").rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.(?:xml|html?|txt)", primary, re.I):
        raise ValueError("missing or invalid primary document")
    acc = item["accession_number"].replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{primary}"


INDEX_FORMS = {
    "8-A12B": "Registration of securities under Section 12(b)",
    "S-8": "Securities registration for employee benefit plans",
    "6-K/A": "Foreign issuer report amendment",
    "10-Q/A": "Quarterly report amendment",
    "10-K/A": "Annual report amendment",
}


def indexed_link(cik, item, raw):
    """A co-filer's primary document may live under the lead filer's CIK."""
    acc = item["accession_number"]
    plain = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", raw)).split())
    required = (f"Form {item['form_type']} ", f"SEC Accession No. {acc} ",
                f"Filing Date {item['filing_date']} ", f"(Filer) CIK : {cik} ")
    if not all(part in plain for part in required):
        raise ValueError("SEC index metadata mismatch")
    # Submission metadata can name a fee exhibit. Trust the typed first row.
    paths = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        if len(cells) != 5 or cells[0].strip() != "1" or cells[3].strip() != item["form_type"]:
            continue
        paths.extend(re.findall(
            r'href="(?:/ix\?doc=)?(/Archives/edgar/data/\d+/' + acc.replace("-", "")
            + r'/[A-Za-z0-9_-][A-Za-z0-9._-]*\.html?)"', cells[2], re.I))
    if len(paths) != 1:
        raise ValueError("missing or ambiguous primary document")
    return "https://www.sec.gov" + paths.pop()


def verify_index(cik, item):
    acc = item["accession_number"]
    index = document_url(cik, item).rsplit("/", 1)[0] + "/" + acc + "-index.html"
    time.sleep(.25)
    with requests.get(index, headers=HEADERS, timeout=20) as response:
        if response.status_code in (403, 429):
            raise RuntimeError(f"SEC requested stop {response.status_code}")
        response.raise_for_status()
        url = indexed_link(cik, item, response.text)
    time.sleep(.25)
    with requests.get(url, headers=HEADERS, timeout=20, stream=True) as response:
        if response.status_code in (403, 429):
            raise RuntimeError(f"SEC requested stop {response.status_code}")
        response.raise_for_status()
        if response.url != url or b"html" not in next(response.iter_content(4096), b"").lower():
            raise ValueError("unexpected primary document")
    return url, index


def issuer_targets(rows, folder):
    """Require a current directory symbol and matching EDGAR issuer before XML checks."""
    for table, key, slug, cik, ticker in rows:
        if not normalize(ticker):
            continue
        path = folder / f"{cik}.json"
        if not path.exists() or time.time() - path.stat().st_mtime > 7200:
            continue
        data = json.loads(path.read_text())
        name = data.get("name") or ""
        if (int(data["cik"]) == int(cik) and issuer_key(name)
                and normalize(ticker) in {normalize(t) for t in data.get("tickers", [])}):
            forms = ("13F-HR", "13F-HR/A", "13F-NT", "13F-NT/A", "8-K/A", "D", "D/A", *INDEX_FORMS)
            yield table, key, slug, cik, forms, (name,)


def supplemental(db, folder, write=False, cached=False):
    """Verify additional documents before opening a short write transaction."""
    targets = list(program_targets(db))
    rows = list(entities(db))
    targets.extend(issuer_targets(rows, folder))
    targets.extend((t, k, slug, cik, ("25-NSE",), ()) for t, k, slug, cik, _ in rows)
    today = dt.date.today()
    total = failed = 0
    for table, key, slug, cik, forms, names in targets:
        path = folder / f"{cik}.json"
        if not path.exists() or time.time() - path.stat().st_mtime > 7200:
            continue
        data = json.loads(path.read_text())
        if int(data["cik"]) != int(cik) or (names and issuer_key(data["name"]) not in {issuer_key(n) for n in names}):
            print("review source identity", slug, cik)
            continue
        items = extract_filings(data, form_types=forms, limit=1000)
        for item in items:
            acc, form = item["accession_number"], item["form_type"]
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
                continue
            day = dt.date.fromisoformat(item["filing_date"])
            if not today - dt.timedelta(days=120) <= day <= today:
                continue
            if db.execute(f"select 1 from {table} where accession_number=?", (acc,)).fetchone():
                continue
            try:
                if form in INDEX_FORMS:
                    if cached:
                        print("index requires live verification", slug, acc)
                        continue
                    url, filing_url = verify_index(cik, item)
                    desc = f"{INDEX_FORMS[form]} (Form {form})"
                else:
                    url = document_url(cik, item)
                    doc = folder / f"verified-{cik}-{acc}.txt"
                    if not doc.exists():
                        if cached:
                            print("document not cached", slug, acc)
                            continue
                        time.sleep(.25)
                        response = requests.get(url, headers=HEADERS, timeout=20)
                        if response.status_code in (403, 429):
                            raise RuntimeError(f"SEC requested stop {response.status_code}")
                        response.raise_for_status()
                        content = response.text
                    else:
                        content = doc.read_text(encoding="utf-8")
                    desc = verify_document(cik, form, names, content)
                    if not desc:
                        print("review document", slug, acc)
                        continue
                    if not doc.exists():
                        tmp = doc.with_suffix(".tmp")
                        tmp.write_text(content, encoding="utf-8")
                        tmp.replace(doc)
                    filing_url = url.rsplit("/", 1)[0] + "/"
            except (ET.ParseError, ValueError, requests.RequestException) as exc:
                print("document failed", slug, acc, type(exc).__name__)
                failed += 1
                continue
            if write:
                with db:
                    cursor = db.execute(
                        f"insert into {table} ({key},accession_number,form_type,filing_date,"
                        "primary_doc_url,filing_url,description,dedupe_hash) values(?,?,?,?,?,?,?,?) "
                        "on conflict(accession_number) do nothing",
                        (slug, acc, form, day.isoformat(), url, filing_url, desc, item["dedupe_hash"]))
                    total += cursor.rowcount
            else:
                print("verified candidate", slug, form, acc)
                total += 1
    print("supplemental", "inserted" if write else "candidates", total, "failed", failed)
    if failed:
        raise RuntimeError("Incomplete SEC document verification")
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("cache", type=pathlib.Path, nargs="?", default=pathlib.Path("/srv/wethepeople/data/company-sync"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    mode = "rw" if args.apply else "ro"
    conn = sqlite3.connect(f"file:{args.database}?mode={mode}", uri=True, timeout=15)
    conn.execute("pragma foreign_keys=on")
    args.cache.mkdir(exist_ok=True)
    extra = [target[3] for target in program_targets(conn)]
    failures = 0 if args.cached else download(conn, args.cache, extra)
    refresh(conn, args.cache, args.apply)
    supplemental(conn, args.cache, args.apply, args.cached)
    if failures:
        print("unavailable CIKs", failures)
