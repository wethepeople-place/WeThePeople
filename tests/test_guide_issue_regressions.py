"""Regression coverage for Civic Guide vote and drug-price answers."""

from routers import guide
from services import guide_tools


def _allow_budget(monkeypatch):
    monkeypatch.setattr(
        "services.budget.check_budget",
        lambda estimated_cost: (True, 5.0),
    )


def test_zip_vote_question_always_includes_verified_vote_rows(monkeypatch):
    _allow_budget(monkeypatch)

    def fake_tool(name, arguments):
        assert name == "find_representatives"
        assert arguments == {"zip_code": "90210"}
        return {
            "zip_code": "90210",
            "representatives": [{
                "person_id": "S000344",
                "name": "Brad Sherman",
                "party": "D",
                "chamber": "house",
                "profile_path": "/politics/people/S000344",
                "latest_votes": [
                    {
                        "date": "2026-11-19",
                        "position": "Yea",
                        "bill_title": "Preventive Health Savings Act",
                        "result": "Passed",
                        "source_url": "https://clerk.house.gov/Votes/2026327",
                    },
                    {
                        "date": "2026-11-18",
                        "position": "Nay",
                        "bill_title": "Second recorded bill",
                        "result": "Passed",
                        "source_url": "https://clerk.house.gov/Votes/2026326",
                    },
                    {
                        "date": "2026-11-17",
                        "position": "Yea",
                        "question": "Motion to suspend the rules",
                        "result": "Passed",
                        "source_url": "https://clerk.house.gov/Votes/2026324",
                    },
                ],
            }],
            "sources": [{
                "label": "Official House roll call",
                "url": "https://clerk.house.gov/Votes/2026327",
            }],
        }

    monkeypatch.setattr(guide, "execute_guide_tool", fake_tool)
    monkeypatch.setattr(
        guide,
        "_openrouter_request",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("vote questions must not depend on model formatting")
        ),
    )

    result = guide._call_guide(
        "Who represents ZIP 90210, and what are three recent votes?",
        "/videos",
        [],
    )

    assert "Brad Sherman (D, House)" in result["answer"]
    assert "2026-11-19 — Yea: Preventive Health Savings Act (Passed)" in result["answer"]
    assert "2026-11-18 — Nay: Second recorded bill (Passed)" in result["answer"]
    assert "2026-11-17 — Yea: Motion to suspend the rules (Passed)" in result["answer"]
    assert "below" not in result["answer"].casefold()
    assert any(link["path"] == "/politics/people/S000344" for link in result["links"])


def test_drug_price_question_returns_concrete_verified_bills(monkeypatch):
    _allow_budget(monkeypatch)

    def fake_tool(name, arguments):
        assert name == "search_legislation"
        assert arguments["limit"] == 8
        return {
            "query": arguments["query"],
            "legislation_path": "/politics/legislation",
            "bills": [
                {
                    "bill_id": "s5785-119",
                    "title": "Prescription Drug Affordability Act",
                    "status": "introduced",
                    "latest_action_date": "2026-11-19",
                    "summary": "Requires negotiated prices and new consumer disclosures.",
                    "source_url": "https://www.congress.gov/bill/119th-congress/senate-bill/5785",
                },
                {
                    "bill_id": "hr11046-119",
                    "title": "Lower Drug Costs Act",
                    "status": "introduced",
                    "latest_action_date": "2026-11-18",
                    "summary": "Limits certain out-of-pocket prescription costs.",
                    "source_url": "https://www.congress.gov/bill/119th-congress/house-bill/11046",
                },
            ],
            "sources": [
                {
                    "label": "Congress.gov — s5785-119",
                    "url": "https://www.congress.gov/bill/119th-congress/senate-bill/5785",
                },
                {
                    "label": "Congress.gov — hr11046-119",
                    "url": "https://www.congress.gov/bill/119th-congress/house-bill/11046",
                },
            ],
        }

    monkeypatch.setattr(guide, "execute_guide_tool", fake_tool)
    monkeypatch.setattr(
        guide,
        "_openrouter_request",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("drug-price bill questions must use verified tool rows")
        ),
    )

    result = guide._call_guide(
        "Show me current prescription drug price bills with dates and summaries.",
        "/videos",
        [],
    )

    assert "s5785-119 — Prescription Drug Affordability Act" in result["answer"]
    assert "2026-11-19 (introduced)" in result["answer"]
    assert "Requires negotiated prices" in result["answer"]
    assert "hr11046-119 — Lower Drug Costs Act" in result["answer"]
    assert result["action"]["path"] == "/politics/legislation"
    assert len(result["sources"]) == 2


class _FakeQuery:
    def __init__(self):
        self.filters = []

    def filter(self, *criteria):
        self.filters.extend(criteria)
        return self

    def order_by(self, *args):
        return self

    def limit(self, value):
        return self

    def all(self):
        return []


class _FakeSession:
    def __init__(self):
        self.query_object = _FakeQuery()

    def query(self, model):
        return self.query_object

    def close(self):
        return None


def test_drug_price_search_expands_natural_language_across_bill_text(monkeypatch):
    session = _FakeSession()
    monkeypatch.setattr(guide_tools, "SessionLocal", lambda: session)

    guide_tools.search_legislation(
        "Show me the newest prescription drug price bills",
        limit=3,
    )

    compiled = " ".join(
        str(expression.compile(compile_kwargs={"literal_binds": True}))
        for expression in session.query_object.filters
    ).casefold()

    assert "%drug%" in compiled
    assert "%medication%" in compiled
    assert "%price%" in compiled
    assert "%negotia%" in compiled
    assert "summary" in compiled
    assert "latest_action" in compiled
