from datetime import date

from connectors.cfpb_complaints import fetch_complaints
from connectors.scotus_opinions import parse_slip_opinions


def test_parse_official_scotus_slip_opinions():
    html = """
    <table>
      <tr><th>Date</th><th>Docket</th><th>Name</th><th>Opinion</th></tr>
      <tr>
        <td>12/09/26</td><td>25-123</td><td>Example v. United States</td>
        <td><a href="/opinions/26pdf/25-123_abcd.pdf">Opinion</a></td>
      </tr>
    </table>
    """
    rows = parse_slip_opinions(html, term=26)

    assert len(rows) == 1
    assert rows[0]["decision_date"] == date(2026, 12, 9)
    assert rows[0]["docket_number"] == "25-123"
    assert rows[0]["case_name"] == "Example v. United States"
    assert rows[0]["document_url"] == "https://www.supremecourt.gov/opinions/26pdf/25-123_abcd.pdf"


def test_cfpb_connector_bounds_the_requested_date_window(monkeypatch):
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"hits": {"total": {"value": 0}, "hits": []}}

    def fake_get(url, *, params, timeout):
        captured.update(params)
        return Response()

    monkeypatch.setattr("connectors.cfpb_complaints.time.sleep", lambda _: None)
    monkeypatch.setattr("connectors.cfpb_complaints.requests.get", fake_get)

    result = fetch_complaints(
        "EXAMPLE BANK",
        size=250,
        date_received_min=date(2026, 9, 20),
        date_received_max=date(2026, 12, 13),
    )

    assert result == {"complaints": [], "total": 0}
    assert captured["size"] == 250
    assert captured["date_received_min"] == "2026-09-20"
    assert captured["date_received_max"] == "2026-12-13"

