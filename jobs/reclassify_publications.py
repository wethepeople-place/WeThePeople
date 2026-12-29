"""Reclassify reviewed Federal Register indexes and notices, preserving complete rows."""
import argparse
import sqlite3

GENERAL_TITLES = {
    "Annual List of Defect and Noncompliance Decisions Affecting Nonconforming Imported Vehicles",
    "Defense Federal Acquisition Regulation Supplement; Miscellaneous Amendments",
    "Guidance on Multimodal State Freight Plans and State Freight Advisory Committees",
    "Implementation of Section 104 of the Communications Assistance for Law Enforcement Act",
    "Index of Administrator's Decisions and Orders in Civil Penalty Actions; Publication",
    "Index of Administrator's Decisions and Orders of Civil Penalty Actions; Publication",
    "Notice Pursuant to the National Cooperative Research and Production Act of 1993-Consortium for Energy, Environment and Demilitarization",
    "Privacy Act of 1974; Matching Program",
    "Privacy Act of 1974; System of Records",
    "Privacy Act of 1974; Systems of Records",
    "Safety Rating Program for Child Restraint Systems",
}
SECTORS = ("chemical", "defense", "transportation")
REASON = "general_publication_not_individual_action"


def general_publication(title):
    return (title or "").strip().casefold() in {name.casefold() for name in GENERAL_TITLES}


def reclassify(db, sector, apply):
    if sector not in SECTORS:
        raise ValueError(sector)
    source = sector + "_enforcement_actions"
    archive = sector + "_general_publications"
    rows = db.execute(f"""SELECT id,company_id,dedupe_hash,case_url,case_title FROM {source}
        WHERE case_url LIKE 'https://www.federalregister.gov/documents/%'
        AND penalty_amount IS NULL""").fetchall()
    selected = [row for row in rows if general_publication(row[4])]
    if apply and selected:
        db.execute(f"CREATE TABLE IF NOT EXISTS {archive} AS SELECT * FROM {source} WHERE 0")
        db.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {archive}_hash ON {archive}(dedupe_hash)")
    feeds = 0
    for uid, company, digest, url, title in selected:
        params = (digest, url)
        match = """source_record_id=? AND source_url=? AND source_type='official_enforcement_action'
                   AND publish_state='published'"""
        feeds += db.execute("SELECT count(*) FROM system_events WHERE " + match, params).fetchone()[0]
        if not apply:
            continue
        where = "id=? AND company_id=? AND dedupe_hash=? AND case_url=? AND case_title=?"
        values = (uid, company, digest, url, title)
        copied = db.execute(f"INSERT INTO {archive} SELECT * FROM {source} WHERE " + where, values)
        if copied.rowcount != 1:
            raise RuntimeError("Publication archive mismatch")
        db.execute("UPDATE system_events SET publish_state='suppressed', suppression_reason=? WHERE " + match,
                   (REASON, *params))
        if db.execute(f"DELETE FROM {source} WHERE " + where, values).rowcount != 1:
            raise RuntimeError("Publication move mismatch")
    return len(selected), feeds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--expected", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        db.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
        counts = {s: reclassify(db, s, args.apply) for s in SECTORS}
        print(counts)
        if args.apply and sum(n for n, _ in counts.values()) != args.expected:
            raise RuntimeError("Review counts before moving publications")


if __name__ == "__main__":
    main()
