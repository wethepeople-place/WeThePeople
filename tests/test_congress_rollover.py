from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from jobs import download_senate_session as senate
from jobs import sync_congress_legislation as bills
from routers import lookup
from utils.congress_term import outgoing_congress, term, vote_sessions

CUTOVER = datetime(2027, 1, 3, 17, tzinfo=timezone.utc)


def test_boundaries():
    assert term(datetime(2027, 1, 1)) == (119, 2)
    assert term(CUTOVER - timedelta(microseconds=1)) == (119, 2)
    assert term(CUTOVER.astimezone(timezone(timedelta(hours=-5)))) == (120, 1)
    assert term(CUTOVER.replace(year=2028)) == (120, 2)
    assert vote_sessions(120, moment=CUTOVER) == [1]
    assert vote_sessions(119, 1, CUTOVER) == [1]
    assert vote_sessions(119, moment=CUTOVER) == [1, 2]
    assert outgoing_congress(CUTOVER - timedelta(seconds=1)) is None
    assert outgoing_congress(CUTOVER) == 119
    assert outgoing_congress(CUTOVER + timedelta(days=45)) is None


def test_reconciliation_shares_limits(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(bills, "utcnow", lambda: CUTOVER)
    monkeypatch.setattr(bills.sys, "argv", ["job", "--db-url", "sqlite://"])
    monkeypatch.delenv("WTP_CURRENT_CONGRESS", raising=False)
    monkeypatch.setenv("WTP_SYNC_REPORT_DIR", str(tmp_path))
    monkeypatch.setenv("WTP_ENABLE_CONGRESS_LEGISLATION_SYNC", "1")
    monkeypatch.setenv("API_KEY_CONGRESS", "test")

    def run(db_url, client, **kwargs):
        calls.append((kwargs["congress"], client.max_requests, kwargs["max_seconds"]))
        return {"status": "success"}

    monkeypatch.setattr(bills, "run", run)
    assert bills.main() == 0
    assert calls == [(120, 4100, 2460), (119, 400, 240)]
    calls.clear()
    monkeypatch.setenv("WTP_CURRENT_CONGRESS", "119")
    assert bills.main() == 0
    assert calls == [(119, 4500, 2700)]


def test_retry_rolls_back_before_replaying(monkeypatch):
    log = []
    db = SimpleNamespace(commit=lambda: log.append("commit"), rollback=lambda: log.append("rollback"))
    client = SimpleNamespace(check_budget=lambda: log.append("budget"))

    def sync(*args, **kwargs):
        log.append("sync")
        if len(log) == 1:
            raise OperationalError("update", (), Exception("database is locked"))
        return "updated"

    monkeypatch.setattr(bills, "sync_bill", sync)
    monkeypatch.setattr(bills.time, "sleep", lambda _: None)
    assert bills.commit_bill(db, client, {}, False) == "updated"
    assert log == ["sync", "rollback", "budget", "sync", "commit"]


def test_senate_download_is_bound_to_one_session(tmp_path, monkeypatch):
    def download(url, path):
        if url.endswith("vote_menu_120_1.htm"):
            path.write_text("vote_119_2_00317.htm vote_120_1_00001.htm")
        else:
            assert url.endswith("/vote1201/vote_120_1_00001.xml")
            path.write_text("sample")
    monkeypatch.setattr(senate, "download", download)
    senate.fetch(tmp_path, moment=CUTOVER)
    assert (tmp_path / "term.txt").read_text() == "120 1\n"
    monkeypatch.setattr(senate, "download", lambda _, p: p.write_text("vote_119_2_00317.htm"))
    with pytest.raises(ValueError):
        senate.fetch(tmp_path, moment=CUTOVER)


def test_new_term_rejects_stale_roster_and_zip(monkeypatch):
    monkeypatch.setattr(lookup, "_current_congress_number", lambda: 120)
    monkeypatch.setattr(lookup, "_lookup_response_cache", {(119, "21136"): {"stale": True}})
    xml = b"<MemberData><title-info><congress-num>119</congress-num></title-info><members><member><statedistrict>MD02</statedistrict><member-info><bioguideID>OLD</bioguideID></member-info></member></members></MemberData>"
    monkeypatch.setattr(lookup.requests, "get", lambda *a, **k: SimpleNamespace(
        content=xml, raise_for_status=lambda: None))
    assert lookup._house_clerk_members("MD", {2}) == []
    monkeypatch.setattr(lookup, "_term_districts", lambda *args: [("MD", 2), ("MD", 3)])
    monkeypatch.setattr(lookup, "_live_congress_members", lambda *args: [
        {"chamber": "senate"}, {"chamber": "house", "district": 2}])
    result = lookup.zip_lookup("21136", db=None)
    assert result["representatives"] == [{"chamber": "senate"}]
    assert result["district_ambiguous"] and result["district_resolution_required"]


def test_district_layer_uses_positive_area_and_current_term(monkeypatch):
    monkeypatch.setattr(lookup, "_official_district_cache", {})
    def response(data):
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: data)

    def get(url, **kwargs):
        if url.endswith("MapServer"):
            return response({"layers": [{"id": 8, "name": "119th Congressional Districts"},
                                        {"id": 0, "name": "120th Congressional Districts"}]})
        return response({"features": [{"attributes": {"GEOID": "90241"}, "geometry": {"rings": []}}]})

    def post(url, data, **kwargs):
        assert url.endswith("/0/query")
        assert data["relationParam"] == "T********"
        return response({"features": [{"attributes": {"GEOID": "0641"}}]})

    monkeypatch.setattr(lookup.requests, "get", get)
    monkeypatch.setattr(lookup.requests, "post", post)
    assert lookup._term_districts("90241", "CA", 120) == [("CA", 41)]
    assert lookup._term_districts("90241", "CA", 121) == []
