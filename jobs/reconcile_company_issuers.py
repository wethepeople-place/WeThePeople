"""Reconcile reviewed SEC issuer mappings against local EDGAR submissions.

Run without --apply to preview the plan. Rows from unrelated issuers are
preserved as complete JSON records in company_issuer_archive.
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sqlite3

from connectors.sec_edgar import extract_filings

SECTORS = {"finance", "health", "tech", "defense", "energy", "transportation",
           "chemical", "agriculture", "education", "telecom"}


def archive_cik(url):
    match = re.match(r"https://www\.sec\.gov/Archives/edgar/data/(\d+)/", url or "", re.I)
    if not match:
        match = re.match(r"https://www\.sec\.gov/cgi-bin/browse-edgar\?action=getcompany&CIK=(\d+)&", url or "", re.I)
    return match[1].zfill(10) if match else None


def read_issuer(folder, cik):
    obj = json.loads((folder / f"{cik}.json").read_text())
    if str(obj["cik"]).zfill(10) != cik:
        raise ValueError("Staged issuer ID mismatch")
    return obj


def plan(db, folder, reviewed):
    for sector, slug, before, target, unrelated, company in reviewed:
        if sector not in SECTORS:
            raise ValueError(sector)
        key = "institution_id" if sector == "finance" else "company_id"
        tracked = {"finance": "tracked_institutions", "health": "tracked_companies"}.get(
            sector, f"tracked_{sector}_companies")
        table = "sec_filings" if sector == "finance" else f"sec_{sector}_filings"
        identity = db.execute(f"select display_name,sec_cik from {tracked} where {key}=?", (slug,)).fetchone()
        if not identity or identity[0] != company or (identity[1] or "") not in (before, target):
            raise ValueError(f"Unexpected company identity {slug}")
        obj = read_issuer(folder, target)
        forms = ["10-K", "10-Q", "8-K", "DEF 14A", "S-1", "6-K", "20-F", "40-F"]
        if sector == "finance":
            forms += ["4", "4/A"]
        items = extract_filings(obj, form_types=forms, limit=1000)
        valid = set(obj["filings"]["recent"]["accessionNumber"])
        removal = []
        if unrelated and unrelated != target:
            for source in ([table, "sec_insider_trades"] if sector == "finance" else [table]):
                for record in db.execute(f"select * from {source} where {key}=?", (slug,)):
                    r = dict(record)
                    if r["accession_number"] in valid:
                        continue
                    links = [r.get("filing_url"), r.get("primary_doc_url")]
                    evidence = {archive_cik(u) for u in links} - {None}
                    if evidence == {unrelated}:
                        removal.append((source, r))
        if removal:
            old = read_issuer(folder, unrelated)
            if old["name"] == obj["name"]:
                raise ValueError(f"Review predecessor {slug}")
        batch = []
        for item in items:
            acc = item["accession_number"]
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
                continue
            day = datetime.date.fromisoformat(item["filing_date"])
            if day > datetime.date.today() or archive_cik(item["index_url"]) != target:
                continue
            batch.append((slug, acc, item["form_type"], day.isoformat(), item["filing_url"],
                          item["index_url"], item["description"], item["dedupe_hash"]))
        yield dict(sector=sector, slug=slug, key=key, tracked=tracked, table=table,
                   before=identity[1], target=target, remove=removal, batch=batch,
                   issuer=obj["name"], previous=old["name"] if removal else "")


def archive(db, table, row, reason):
    db.execute("""insert into company_issuer_archive(source_table,source_id,reason,original_row)
                  values(?,?,?,?)""", (table, row["id"], reason, json.dumps(row)))


def apply(db, plans):
    db.execute("""create table if not exists company_issuer_archive(
        source_table text not null, source_id integer not null, reason text not null,
        original_row text not null, archived_at datetime default current_timestamp,
        unique(source_table,source_id))""")
    rejected = collections.defaultdict(set)
    for p in plans:
        if p["before"] != p["target"]:
            result = db.execute(f"update {p['tracked']} set sec_cik=? where {p['key']}=? and sec_cik is ?",
                                (p["target"], p["slug"], p["before"]))
            if result.rowcount != 1:
                raise ValueError("Concurrent identity change")
        for table, row in p["remove"]:
            current = db.execute(f"select * from {table} where id=?", (row["id"],)).fetchone()
            if not current or dict(current) != row:
                raise ValueError("Concurrent filing change")
            archive(db, table, row, f"{p['slug']}: {p['previous']} vs {p['issuer']}")
            db.execute(f"delete from {table} where id=?", (row["id"],))
            sector = {"tech": "technology", "chemical": "chemicals"}.get(p["sector"], p["sector"])
            rejected[(sector, p["slug"])].add(row["accession_number"].replace("-", ""))
    for p in plans:
        before = db.total_changes
        db.executemany(f"""insert into {p['table']} ({p['key']}, accession_number, form_type,
            filing_date, primary_doc_url, filing_url, description, dedupe_hash)
            values(?,?,?,?,?,?,?,?) on conflict(accession_number) do nothing""", p["batch"])
        p["inserted"] = db.total_changes - before
    suppressed = 0
    for row in db.execute("""select * from system_events where publish_state='published'
                            and event_type in ('sec_filing_batch','major_insider_trade')"""):
        payload = json.loads(row["payload_json"])
        invalid = rejected.get((payload.get("entity_type"), payload.get("entity_id")))
        evidence = (row["payload_json"] + row["source_url"]).replace("-", "")
        if invalid and any(a and a in evidence for a in invalid):
            archive(db, "system_events", dict(row), "wrong issuer in published source")
            db.execute("""update system_events set publish_state='suppressed',
                       suppression_reason='issuer_mismatch',updated_at=current_timestamp where id=?""",
                       (row["id"],))
            suppressed += 1
    return suppressed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("folder", type=pathlib.Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.database}?mode=rw", uri=True, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys=on")
    manifest = json.loads(pathlib.Path(__file__).with_name("issuer_review.json").read_text())
    plans = list(plan(conn, args.folder, manifest))
    # Preview rolls back every change. Use a separate snapshot for preflight.
    with conn:
        conn.execute("begin immediate")
        events = apply(conn, plans)
        archived = sum(len(p["remove"]) for p in plans) + events
        count = conn.execute("select count(*) from company_issuer_archive where json_valid(original_row)").fetchone()[0]
        if count < archived:
            raise RuntimeError("Incomplete archive")
        if not args.apply:
            conn.rollback()
    for p in plans:
        print("RESULT", p["sector"], p["slug"], len(p["remove"]), p["inserted"],
              p["before"] or "-", p["target"], p["previous"], "=>", p["issuer"])
    print("SUMMARY", len(plans), "ID changes", sum(p["target"] != p["before"] for p in plans),
          "removed", collections.Counter(t for p in plans for t, _ in p["remove"]),
          "events", events, "inserted", sum(p["inserted"] for p in plans))
