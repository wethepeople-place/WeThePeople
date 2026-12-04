"""Regression coverage for Civic Guide vote and drug-price answers."""

from datetime import date
from types import SimpleNamespace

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
        assert arguments["limit"] == 2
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
        "Show me two current prescription drug price bills with dates and summaries.",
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
    def __init__(self, rows=None):
        self.filters = []
        self.rows = list(rows or [])
        self.limit_value = None

    def filter(self, *criteria):
        self.filters.extend(criteria)
        return self

    def order_by(self, *args):
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def all(self):
        if self.limit_value is None:
            return self.rows
        return self.rows[:self.limit_value]


class _FakeSession:
    def __init__(self, rows=None):
        self.query_object = _FakeQuery(rows)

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


def test_drug_price_search_ranks_specific_bills_above_broad_health_bills(monkeypatch):
    broad = SimpleNamespace(
        bill_id="hr10924-119",
        title="Medicare for America Act of 2026",
        summary_text=(
            "Establishes national health coverage including prescription drugs "
            "and modifies health care costs."
        ),
        policy_area="Health",
        status_bucket="in_committee",
        latest_action_text="Referred to committee",
        latest_action_date=date(2026, 10, 29),
        congress=119,
        bill_type="hr",
        bill_number=10924,
    )
    specific = SimpleNamespace(
        bill_id="s5000-119",
        title="Lower Prescription Drug Costs Act",
        summary_text="Lowers negotiated prescription drug prices for patients.",
        policy_area="Health",
        status_bucket="in_committee",
        latest_action_text="Referred to committee",
        latest_action_date=date(2026, 8, 1),
        congress=119,
        bill_type="s",
        bill_number=5000,
    )
    session = _FakeSession([broad, specific])
    monkeypatch.setattr(guide_tools, "SessionLocal", lambda: session)

    result = guide_tools.search_legislation(
        "Show me prescription drug price bills",
        limit=2,
    )

    assert [bill["bill_id"] for bill in result["bills"]] == [
        "s5000-119",
        "hr10924-119",
    ]


def test_specific_bill_evidence_adds_the_exact_internal_bill_link():
    payload = {
        "answer": "The Senate amended the bill.",
        "action": None,
        "links": [],
        "suggestions": [],
        "sources": [],
    }

    result = guide._enrich_related_links(
        payload,
        "What happens next for H.R. 2347?",
        [{
            "name": "Example member",
            "votes": [{"bill_id": "hr2347-119"}],
        }],
    )

    assert result["links"][0] == {
        "path": "/politics/bill/hr2347-119",
        "label": "View H.R. 2347",
    }
    assert any(
        link["path"] == "/politics/legislation"
        for link in result["links"]
    )


def test_exact_bill_path_is_allowed_for_navigation():
    assert guide._normalise_action({
        "type": "navigate",
        "path": "/politics/bill/hr2347-119",
        "label": "View H.R. 2347",
    }) == {
        "type": "navigate",
        "path": "/politics/bill/hr2347-119",
        "label": "View H.R. 2347",
    }


def test_long_prose_is_rendered_as_short_bullet_points():
    answer = (
        "The Senate passed the bill with an amendment, so the House must "
        "consider the changed text before it can go to the President. "
        "Only identical text passed by both chambers can become law after "
        "the President signs it or Congress overrides a veto."
    )

    formatted = guide._concise_bullet_answer(answer)
    lines = formatted.splitlines()

    assert len(lines) >= 2
    assert all(line.startswith("- ") for line in lines)
    assert all(len(line[2:].split()) <= 22 for line in lines)
    assert "dense" not in formatted


def test_explicit_bill_number_and_congress_resolve_to_canonical_id():
    assert guide_tools._exact_bill_id_from_query(
        "Did H.R. 2347 in the 119th Congress pass the Senate?"
    ) == "hr2347-119"
    assert guide_tools._exact_bill_id_from_query("hr2347-119") == "hr2347-119"
    assert guide_tools._exact_bill_id_from_query("What happened to H.R. 2347?") is None


def test_explicit_bill_question_gets_link_even_before_tool_results():
    links = guide._evidence_links(
        "What happens next for H.R. 2347 in the 119th Congress?",
        [],
    )

    assert links[0] == {
        "path": "/politics/bill/hr2347-119",
        "label": "View H.R. 2347",
    }


def test_bullet_formatter_does_not_split_bill_abbreviations():
    formatted = guide._concise_bullet_answer(
        "H.R. 2347 passed the Senate. The House must consider the amendment."
    )

    assert "H.R. 2347 passed the Senate." in formatted
    assert "\n- 2347" not in formatted


def test_exact_bill_search_uses_canonical_bill_id_filter(monkeypatch):
    session = _FakeSession()
    monkeypatch.setattr(guide_tools, "SessionLocal", lambda: session)

    guide_tools.search_legislation(
        "Did H.R. 2347 in the 119th Congress pass the Senate?",
        limit=3,
    )

    compiled = " ".join(
        str(expression.compile(compile_kwargs={"literal_binds": True}))
        for expression in session.query_object.filters
    ).casefold()

    assert "hr2347-119" in compiled
    assert "%senate%" not in compiled


def test_wrapped_clauses_become_complete_capitalized_bullets():
    formatted = guide._concise_bullet_answer(
        "The bill was sent to the House\n"
        "next steps depend on whether the House accepts the Senate amendment"
    )

    assert formatted.splitlines() == [
        "- The bill was sent to the House.",
        "- Next steps depend on whether the House accepts the Senate amendment.",
    ]
