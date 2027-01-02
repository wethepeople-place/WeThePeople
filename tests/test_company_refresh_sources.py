import sqlite3

import pytest

from jobs import refresh_company_awards as awards
from jobs import refresh_company_cms as cms
from jobs import refresh_company_lobbying as lda
from jobs import refresh_company_trials as trials
from jobs import refresh_company_recalls as recalls
from jobs import refresh_company_events as events
from jobs.reclassify_publications import reclassify
from jobs.review_general_matches import unrelated


def test_attorney_general_only_requires_complete_document():
    text = "Federal Register 2026-1111 Assistant Attorney General. Billing Code"
    assert unrelated(text, "2026-1111", "general-dynamics")
    assert not unrelated(text, "2026-1112", "general-dynamics")
    assert not unrelated(text, "2026-1111", "other")
    assert not unrelated(text.replace("Billing Code", ""), "2026-1111", "general-atomics")
    for name in ("General Dynamics", "GA", "GDIT", "General Atomics", "General Motors"):
        assert not unrelated(text + " " + name, "2026-1111", "general-dynamics")


def test_history_rechecks_recent_days_and_skips_checkpointed_dates():
    days = events.history_days(events.date(2026, 10, 2), {"2026-10-02", "2026-09-29"}, 2, 3)
    assert list(map(str, days)) == [
        "2026-10-02", "2026-10-01", "2026-09-30", "2026-09-28", "2026-09-27"]
    assert events.history_days(events.date(2004, 1, 1), set(), 1, 2) == [events.date(2004, 1, 1)]


def test_publication_move_is_scoped_and_replayable():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE defense_enforcement_actions(id,company_id,dedupe_hash,case_url,case_title,penalty_amount)")
    db.execute("CREATE TABLE system_events(source_record_id,source_url,source_type,publish_state,suppression_reason)")
    title = "Privacy Act of 1974; System of Records"
    url = "https://www.federalregister.gov/documents/2024/01/01/example"
    db.executemany("INSERT INTO defense_enforcement_actions VALUES (?,?,?,?,?,?)", [
        (1, "a", "first", url, title, None), (2, "b", "second", url, title, 250),
        (3, "c", "third", url, "Notice of settlement", None)])
    for key in ("first", "second"):
        db.execute("INSERT INTO system_events VALUES (?,?,'official_enforcement_action','published',NULL)", (key, url))
    with db:
        assert reclassify(db, "defense", False) == (1, 1)
        assert reclassify(db, "defense", True) == (1, 1)
        assert reclassify(db, "defense", True) == (0, 0)
    assert db.execute("SELECT id FROM defense_general_publications").fetchall() == [(1,)]
    assert db.execute("SELECT id FROM defense_enforcement_actions ORDER BY id").fetchall() == [(2,), (3,)]
    assert db.execute("SELECT source_record_id FROM system_events WHERE publish_state='published'").fetchall() == [("second",)]


def test_payment_scheduler_rotates_and_resumes(monkeypatch):
    monkeypatch.setattr(cms, "GENERAL_PAYMENT_DATASETS", {2025: "dataset"})
    monkeypatch.setattr(cms, "fetch", lambda dataset, profile, offset: offset)
    state = {}
    seen = []
    pairs = [(str(i), str(i)) for i in range(4)]
    for _, _, profile, cursor, future in cms.scheduled_pages(pairs, state, 6, float("inf")):
        seen.append((profile, future.result()))
        cursor.update(offset=future.result() + 500, visited=len(seen), done=profile=="1")
    assert seen == [("0", 0), ("1", 0), ("2", 0), ("3", 0), ("0", 500), ("2", 500)]


def test_suspect_product_attribution():
    suspect = {"drugcharacterization": "1", "medicinalproduct": "Product",
               "openfda": {"manufacturer_name": ["Firm"]}}
    drugs = [{"drugcharacterization": "2", "medicinalproduct": "Other"}, suspect]
    report = {"patient": {"drug": drugs}, "safetyreportid": "42",
              "receivedate": "20260930", "serious": "1"}
    row = events.candidate(report, "Firm")
    assert row["drug_name"] == "Product" and "patient" not in row["raw_json"]
    assert events.candidate(report, "Other Firm") is None
    drugs.append(suspect)
    assert events.candidate(report, "Firm") is None
    drugs.pop()
    suspect["openfda"]["manufacturer_name"].append("Other Firm")
    assert events.candidate(report, "Firm") is None


def test_split_award_request(monkeypatch):
    def fetch(names, since, today):
        if len(names) > 1:
            raise awards.requests.Timeout()
        yield names[0]
    monkeypatch.setattr(awards, "awards", fetch)
    assert awards.fetch_batch(["one", "two"], None, None) == ["one", "two"]


def test_recall_identity_and_replay():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE fda_recalls(company_id,recall_number,classification,recall_initiation_date,
                product_description,reason_for_recall,status,raw_json,dedupe_hash UNIQUE)""")
    raw = {"recalling_firm": "Example, Inc.", "recall_number": "D-0000", "product_description": "test",
           "recall_initiation_date": "20261031", "reason_for_recall": "test"}
    assert recalls.save(db, {"example": "a"}, "drug", raw, True) == "unmatched"
    assert recalls.save(db, {"exampleinc": "a"}, "drug", raw, True) == "new"
    assert recalls.save(db, {"exampleinc": "a"}, "drug", raw, True) == "existing"


def test_cms_stops_on_wrong_id_or_repeated_page():
    item = {cms.FIELD: "42", "record_id": "23", "date_of_payment": "01/01/2025",
            "total_amount_of_payment_usdollars": "2"}
    data = {"count": 1, "results": [item]}
    rows, total, last = cms.validate(data, "42", 0, 0)
    assert (total, last) == (1, 23)
    for profile, previous in [("43", 0), ("42", 23)]:
        with pytest.raises(ValueError):
            cms.validate(data, profile, 0, previous)
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE cms_payments(company_id,record_id UNIQUE,payment_date,amount,
               payment_nature,physician_name,physician_specialty,state,dedupe_hash)""")
    assert cms.persist(db, "a", rows) == 1
    assert cms.persist(db, "a", rows) == 0
    with pytest.raises(ValueError):
        cms.persist(db, "b", [dict(rows[0], record_id="24"), rows[0]])
    assert db.execute("SELECT count(*) FROM cms_payments").fetchone()[0] == 1


def test_registry_status_and_owner():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE clinical_trials(company_id,nct_id UNIQUE,title,overall_status,phase,
                start_date,conditions,interventions,enrollment,dedupe_hash)""")
    study = {"protocolSection": {
        "identificationModule": {"nctId": "NCT12345678", "briefTitle": "Title"},
        "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Alpha"}},
        "statusModule": {"startDateStruct": {"date": "2025-03"}},
    }}
    assert trials.refresh(db, "a", "Al", study, True) == "other_lead"
    assert trials.refresh(db, "a", "Alpha", study, True) == "new"
    assert trials.refresh(db, "b", "Alpha", study, True) == "ownership_review"
    study["protocolSection"]["statusModule"]["overallStatus"] = "COMPLETED"
    assert trials.refresh(db, "a", "Alpha", study, True) == "updated"
    assert trials.refresh(db, "a", "Alpha", study, True) == "unchanged"
    assert db.execute("SELECT start_date FROM clinical_trials").fetchone() == (None,)


def test_disclosure_filters():
    assert lda.key("A & B Inc.") == lda.key("A and B, Inc")
    assert lda.save(None, {"alpha": {1, 2}}, {"client": {"name": "Alpha"}}, True) == "unmatched"
    assert awards.save(None, {"ALPHA GROUP": 1}, {"Recipient Name": "Alpha Group Services"}, True) == "unmatched"


def test_award_replay():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE government_contracts(company_id,award_id,award_amount,awarding_agency,
                description,start_date,end_date,contract_type,dedupe_hash UNIQUE)""")
    index = {"ALPHA GROUP": ("government_contracts", "alpha", "Alpha Group")}
    item = {"Award ID": "ABC", "Recipient Name": "Alpha Group Inc", "Award Amount": 100,
            "Awarding Agency": "Agency", "Start Date": "2026-12-01"}
    assert awards.save(db, index, item, True) == "new"
    assert awards.save(db, index, item, True) == "existing"
