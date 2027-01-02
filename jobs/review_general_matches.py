"""Retain Attorney General-only matches separately from named company actions."""
import argparse
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

COMPANIES = {"general-dynamics": "dynamics", "general-atomics": "atomics", "general-motors": "motors"}


def unrelated(text, number, company):
    body = " ".join(text.casefold().split())
    if (company not in COMPANIES or number.casefold() not in body or "billing code" not in body
            or "federal register" not in body or "attorney general" not in body):
        return False
    return not re.search(r"\bgeneral|dynamics|atomics|motors|\b(?:gd|ga|gm|gdit|gdls)\b",
                         body.replace("attorney general", ""))


def review(db, folder, apply):
    count = feed = 0
    for sector in ("defense", "transportation"):
        src = sector + "_enforcement_actions"
        dst = sector + "_unverified_matches"
        rows = db.execute(f"""SELECT id,company_id,case_url,dedupe_hash FROM {src}
                WHERE penalty_amount IS NULL AND case_url LIKE 'https://www.federalregister.gov/documents/%'""")
        for uid, company, url, digest in rows.fetchall():
            path = urlsplit(url).path.split("/")
            if company not in COMPANIES or len(path) < 6 or not re.fullmatch(r"[\w-]+", path[5]):
                continue
            file = folder / (path[5] + ".txt")
            if not file.exists() or not unrelated(file.read_text(encoding="utf-8"), path[5], company):
                continue
            count += 1
            predicate = """source_type='official_enforcement_action' AND source_record_id=?
                           AND source_url=? AND publish_state='published'"""
            feed += db.execute("SELECT count(*) FROM system_events WHERE " + predicate, (digest, url)).fetchone()[0]
            if apply:
                db.execute(f"CREATE TABLE IF NOT EXISTS {dst} AS SELECT * FROM {src} WHERE 0")
                db.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {dst}_hash ON {dst}(dedupe_hash)")
                where = "id=? AND company_id=? AND case_url=? AND dedupe_hash=?"
                params = (uid, company, url, digest)
                if db.execute(f"INSERT INTO {dst} SELECT * FROM {src} WHERE " + where, params).rowcount != 1:
                    raise RuntimeError("Archive mismatch")
                db.execute("""UPDATE system_events SET publish_state='suppressed',
                            suppression_reason='attorney_general_only' WHERE """ + predicate, (digest, url))
                if db.execute(f"DELETE FROM {src} WHERE " + where, params).rowcount != 1:
                    raise RuntimeError("Move mismatch")
            print(sector, company, uid, path[5])
    return count, feed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected", type=int)
    args = parser.parse_args()
    conn = sqlite3.connect(args.database, timeout=20)
    conn.execute("PRAGMA foreign_keys=ON")
    with conn:
        conn.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
        result = review(conn, args.folder, args.apply)
        print("matches and feed", result)
        if args.apply and args.expected != result[0]:
            raise RuntimeError("Unexpected match count")
