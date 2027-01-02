"""Tests for the data-grounded Civic Guide."""

import json

from routers import guide


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_guide_uses_tool_history_and_returns_clickable_options(monkeypatch):
    calls = []
    source_url = "https://clerk.house.gov/Votes/2026123"

    responses = [
        {
            "model": "openai/gpt-5-mini",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "find_representatives",
                            "arguments": json.dumps({"zip_code": "21136"}),
                        },
                    }],
                }
            }],
            "usage": {"prompt_tokens": 20, "completion_tokens": 8, "cost": 0},
        },
        {
            "model": "openai/gpt-5-mini",
            "choices": [{
                "message": {
                    "role": "assistant",
                    "content": json.dumps({
                        "answer": "Your House member voted Yea on the latest recorded roll call.",
                        "follow_up_questions": [
                            "Show the five most recent votes.",
                            "What was that bill about?",
                        ],
                        "action": {
                            "type": "navigate",
                            "path": "/politics/find-rep?zip=21136",
                            "label": "Review representatives",
                        },
                        "sources": [{
                            "label": "Official House roll call",
                            "url": source_url,
                        }],
                    }),
                }
            }],
            "usage": {"prompt_tokens": 80, "completion_tokens": 40, "cost": 0},
        },
    ]

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return _FakeResponse(responses.pop(0))

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr(guide.requests, "post", fake_post)
    monkeypatch.setattr("services.budget.check_budget", lambda estimated_cost: (True, 5.0))
    monkeypatch.setattr(
        guide,
        "execute_guide_tool",
        lambda name, arguments: {
            "zip_code": arguments["zip_code"],
            "representatives": [{
                "person_id": "example-member",
                "name": "Example Member",
                "latest_votes": [{
                    "position": "Yea",
                    "source_url": source_url,
                }],
            }],
            "sources": [{"label": "Official House roll call", "url": source_url}],
        },
    )

    result = guide._call_guide(
        "How did my representative vote?",
        "/politics/find-rep",
        [
            guide.GuideHistoryItem(role="user", content="My ZIP is 21136."),
            guide.GuideHistoryItem(
                role="assistant",
                content="I found your federal delegation.",
            ),
        ],
    )

    assert calls[0]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert calls[0]["headers"]["HTTP-Referer"] == "https://politicsgram.com"
    assert calls[0]["headers"]["X-Title"] == "PoliticsGram AI Brain"
    system = calls[0]["json"]["messages"][0]["content"]
    assert "/politics/find-rep" in system and "representative lookup" in system
    assert calls[0]["json"]["model"] == "openai/gpt-5-mini"
    assert calls[0]["json"]["tools"]
    assert any(
        message.get("role") == "assistant"
        and message.get("content") == "I found your federal delegation."
        for message in calls[0]["json"]["messages"]
    )
    assert any(
        message.get("role") == "tool"
        and message.get("tool_call_id") == "call_1"
        for message in calls[1]["json"]["messages"]
    )
    assert result["answer"].startswith("Your House member voted Yea")
    assert result["action"]["path"] == "/politics/find-rep?zip=21136"
    assert result["suggestions"] == [
        "Show the five most recent votes.",
        "What was that bill about?",
    ]
    assert result["sources"] == [{
        "label": "Official House roll call",
        "url": source_url,
    }]


def test_guide_drops_untrusted_sources_and_navigation():
    source_url = "https://www.congress.gov/roll-call-vote/example"
    result = guide._parse_final_response(
        json.dumps({
            "answer": "Here is the grounded answer.",
            "follow_up_questions": [],
            "action": {
                "type": "navigate",
                "path": "https://malicious.example/leave",
                "label": "Leave",
            },
            "sources": [
                {"label": "Invented", "url": "https://malicious.example/source"},
                {"label": "Congress.gov", "url": source_url},
            ],
        }),
        {source_url: "Official roll call"},
    )

    assert result["action"] is None
    assert result["sources"] == [{
        "label": "Congress.gov",
        "url": source_url,
    }]


def test_fallback_asks_for_zip_instead_of_redirecting():
    result = guide._fallback_guide(
        "Show what my representative voted for.",
        "/politics/find-rep",
    )

    assert "five-digit ZIP" in result["answer"]
    assert result["action"] is None


def test_action_is_optional_and_user_controlled():
    result = guide._parse_final_response(
        json.dumps({
            "answer": "Bicameral means the legislature has two chambers.",
            "follow_up_questions": ["Why are there two chambers?"],
            "action": None,
            "sources": [],
        }),
        {},
    )

    assert result["action"] is None
    assert result["suggestions"] == ["Why are there two chambers?"]



def test_parse_final_response_unwraps_double_encoded_json():
    payload = json.dumps({
        "answer": "A direct answer, not escaped JSON.",
        "follow_up_questions": ["What happened next?"],
        "action": None,
        "sources": [],
    })

    result = guide._parse_final_response(json.dumps(payload), {})

    assert result["answer"] == "A direct answer, not escaped JSON."
    assert result["suggestions"] == ["What happened next?"]


def test_zip_representative_vote_question_uses_verified_rows_without_model(monkeypatch):
    calls = []
    source_url = "https://clerk.house.gov/Votes/2026327"

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        raise AssertionError("vote answers should not require a model round trip")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr(guide.requests, "post", fake_post)
    monkeypatch.setattr("services.budget.check_budget", lambda estimated_cost: (True, 5.0))
    monkeypatch.setattr(
        guide,
        "execute_guide_tool",
        lambda name, arguments: {
            "zip_code": arguments["zip_code"],
            "representatives": [{
                "person_id": "h001052",
                "name": "Andy Harris",
                "party": "R",
                "chamber": "house",
                "latest_votes": [{
                    "date": "2026-11-19",
                    "position": "Yea",
                    "bill_title": "Preventive Health Savings Act",
                    "result": "Passed",
                    "source_url": source_url,
                }],
            }],
            "sources": [{"label": "Official House roll call", "url": source_url}],
        },
    )

    result = guide._call_guide(
        "Show me what my representative is voting for in 21136.",
        "/politics/find-rep",
        [],
    )

    assert calls == []
    assert result["answer"].startswith(
        "Here are the recent recorded votes returned for ZIP 21136:"
    )
    assert "Andy Harris (R, House):" in result["answer"]
    assert (
        "2026-11-19 — Yea: Preventive Health Savings Act (Passed)"
        in result["answer"]
    )
    assert result["sources"] == [{
        "label": "Official House roll call",
        "url": source_url,
    }]


def test_parse_truncated_structured_response_never_leaks_json():
    source_url = "https://clerk.house.gov/Votes/2026327"
    truncated = '"{\\\"answer\\\":\\\"Line one.\\\\nLine two'

    result = guide._parse_final_response(
        truncated,
        {source_url: "Official House roll call"},
    )

    assert result["answer"] == "Line one.\nLine two"
    assert "\\\"answer\\\"" not in result["answer"]
    assert result["sources"] == [{
        "label": "Official House roll call",
        "url": source_url,
    }]



def test_message_content_dict_is_normalized_to_structured_json():
    content = {
        "answer": "The provider returned a native object.",
        "follow_up_questions": [],
        "action": None,
        "sources": [],
    }

    result = guide._parse_final_response(guide._message_text(content), {})

    assert result["answer"] == "The provider returned a native object."


def test_object_object_gateway_response_retries_once(monkeypatch):
    calls = []
    final_content = json.dumps({
        "answer": "Andy Harris's five recent votes are ready.",
        "follow_up_questions": ["Explain the first vote."],
        "action": None,
        "sources": [],
    })

    def fake_request(messages, question, allow_tools):
        calls.append({
            "messages": messages,
            "question": question,
            "allow_tools": allow_tools,
        })
        return {
            "choices": [{
                "message": {
                    "content": final_content,
                }
            }]
        }

    monkeypatch.setattr(guide, "_openrouter_request", fake_request)

    result = guide._parse_message_with_retry(
        [{"role": "user", "content": "Show me Andy Harris's votes."}],
        {"content": "[object Object]"},
        "Show me Andy Harris's votes.",
        {},
        [],
    )

    assert len(calls) == 1
    assert calls[0]["allow_tools"] is False
    assert result["answer"].startswith("Andy Harris")
    assert result["suggestions"] == ["Explain the first vote."]



def test_repeated_object_object_uses_verified_vote_tool_result(monkeypatch):
    source_url = "https://clerk.house.gov/Votes/2026327"

    monkeypatch.setattr(
        guide,
        "_openrouter_request",
        lambda messages, question, allow_tools: {
            "choices": [{"message": {"content": "[object Object]"}}]
        },
    )

    result = guide._parse_message_with_retry(
        [{"role": "user", "content": "Show me Andy Harris's votes."}],
        {"content": "[object Object]"},
        "Show me Andy Harris's votes.",
        {source_url: "Official House roll call"},
        [{
            "name": "Andy Harris",
            "votes": [{
                "date": "2026-11-19",
                "position": "Yea",
                "bill_title": "Preventive Health Savings Act",
                "result": "Passed",
                "source_url": source_url,
            }],
        }],
    )

    assert result["answer"] == (
        "Here are Andy Harris's most recent recorded votes:\n"
        "- 2026-11-19 — Yea: Preventive Health Savings Act (Passed)"
    )
    assert result["suggestions"][0] == "Explain the first vote in plain language."
    assert result["sources"] == [{
        "label": "Official House roll call",
        "url": source_url,
    }]





def test_related_links_are_internal_deduplicated_and_not_the_primary_action():
    result = guide._parse_final_response(
        json.dumps({
            "answer": "Here is the answer.",
            "follow_up_questions": [],
            "action": {
                "type": "navigate",
                "path": "/politics/legislation",
                "label": "Open legislation",
            },
            "related_links": [
                {"path": "/politics/legislation", "label": "Duplicate action"},
                {"path": "/politics/people/h001052", "label": "View Andy Harris"},
                {"path": "https://malicious.example/leave", "label": "Leave"},
                {"path": "/financeevil", "label": "Unsupported route"},
                {"path": "/influence", "label": "Trace money and influence"},
                {"path": "/issues/immigration", "label": "Immigration agenda"},
            ],
            "sources": [],
        }),
        {},
    )

    assert result["links"] == [
        {"path": "/politics/people/h001052", "label": "View Andy Harris"},
        {"path": "/influence", "label": "Trace money and influence"},
        {"path": "/issues/immigration", "label": "Immigration agenda"},
    ]


def test_representative_answer_gets_links_from_verified_evidence():
    result = guide._enrich_related_links(
        {
            "answer": "Your delegation and recent votes are shown here.",
            "action": None,
            "links": [],
            "suggestions": [],
            "sources": [],
        },
        "How did my representatives vote?",
        [{
            "zip_code": "21136",
            "representatives": [
                {
                    "person_id": "h001052",
                    "name": "Andy Harris",
                    "profile_path": "/politics/people/h001052",
                },
                {
                    "person_id": "v000128",
                    "name": "Chris Van Hollen",
                    "profile_path": "/politics/people/v000128",
                },
            ],
        }],
    )

    assert result["links"] == [
        {"path": "/politics/people/h001052", "label": "View Andy Harris"},
        {"path": "/politics/people/v000128", "label": "View Chris Van Hollen"},
        {"path": "/politics/find-rep", "label": "Review your representatives"},
    ]


def test_legislation_and_influence_answers_get_topic_specific_links():
    legislation = guide._enrich_related_links(
        {"answer": "I found related bills.", "action": None, "links": []},
        "Show me immigration legislation.",
        [{"bills": [{"bill_id": "hr123-119"}], "legislation_path": "/politics/legislation"}],
    )
    influence = guide._enrich_related_links(
        {"answer": "Here is the documented influence summary.", "action": None, "links": []},
        "Show Boeing lobbying, contracts, and donations.",
        [{
            "profile_path": "/defense/companies/boeing",
            "profile": {"display_name": "Boeing"},
        }],
    )

    assert legislation["links"][:2] == [
        {
            "path": "/politics/bill/hr123-119",
            "label": "View H.R. 123",
        },
        {
            "path": "/politics/legislation",
            "label": "Explore related legislation",
        },
    ]
    assert influence["links"] == [
        {"path": "/defense/companies/boeing", "label": "View Boeing"},
        {"path": "/influence", "label": "Trace money and influence"},
    ]


def test_legislation_results_include_three_verified_actionable_bill_cards():
    bills = []
    for number in range(1, 5):
        bill_id = f"hr{number}-119"
        bills.append({
            "bill_id": bill_id,
            "bill_number": f"H.R. {number}",
            "title": f"Example bill {number}",
            "policy_area": "Agriculture and Food",
            "status": "in_committee",
            "latest_action": "Referred to committee.",
            "latest_action_date": "2026-12-01",
            "introduced_date": "2026-11-20",
            "summary": "This bill changes a federal hemp rule and sets a compliance deadline.",
            "subjects": ["Hemp", "Agriculture"],
            "sponsor": {
                "display_name": "Example Sponsor",
                "party": "I",
                "state": "MD",
                "person_id": "example-sponsor",
            },
            "cosponsor_count": 2,
            "source_url": (
                f"https://www.congress.gov/bill/119th-congress/house-bill/{number}"
            ),
            "detail_path": f"/politics/bill/{bill_id}",
            "contact_path": (
                "/politics/find-rep?issue=hemp-cannabis"
                f"&bill_id={bill_id}&bill_number=H.R.+{number}"
                f"&bill_title=Example+bill+{number}"
            ),
        })

    result = guide._enrich_related_links(
        {"answer": "I found matching bills.", "action": None, "links": []},
        "Show me current federal hemp bills.",
        [{"bills": bills, "legislation_path": "/politics/legislation"}],
    )

    assert len(result["bill_cards"]) == 3
    first = result["bill_cards"][0]
    assert first["bill_id"] == "hr1-119"
    assert first["sponsor"]["display_name"] == "Example Sponsor"
    assert first["cosponsor_count"] == 2
    assert first["contact_path"].startswith(
        "/politics/find-rep?issue=hemp-cannabis"
    )
    assert first["source_url"].startswith("https://www.congress.gov/")


def test_legislation_cards_reject_untrusted_sources_and_contact_paths():
    result = guide._enrich_related_links(
        {"answer": "I found a bill.", "action": None, "links": []},
        "Show me a bill.",
        [{
            "bills": [{
                "bill_id": "hr1-119",
                "bill_number": "H.R. 1",
                "title": "Unsafe card",
                "source_url": "https://malicious.example/bill",
                "detail_path": "/politics/bill/hr1-119",
                "contact_path": "https://malicious.example/contact",
            }],
        }],
    )

    assert result.get("bill_cards") is None


def test_hemp_legislation_uses_existing_issue_journey():
    from services.guide_tools import _legislation_issue_slug

    assert _legislation_issue_slug(
        "Tell me about current federal hemp and cannabis bills."
    ) == "hemp-cannabis"


def test_long_conversation_history_is_bounded_before_model(monkeypatch):
    calls = []

    def fake_request(messages, question, allow_tools):
        calls.append({
            "messages": messages,
            "question": question,
            "allow_tools": allow_tools,
        })
        return {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answer": "Here is a concise answer.",
                        "follow_up_questions": [],
                        "action": None,
                        "related_links": [],
                        "sources": [],
                    }),
                }
            }]
        }

    monkeypatch.setattr("services.budget.check_budget", lambda estimated_cost: (True, 5.0))
    monkeypatch.setattr(guide, "_openrouter_request", fake_request)

    history = [
        guide.GuideHistoryItem(role="assistant", content="x" * 5000),
    ]
    result = guide._call_guide("Explain this page.", "/videos", history)

    assert result["answer"] == "Here is a concise answer."
    assert len(calls[0]["messages"][1]["content"]) == 2000
    assert calls[0]["messages"][1]["content"] == "x" * 2000


def test_civic_guide_routes_are_mounted_on_public_api():
    from main import app

    paths = app.openapi()["paths"]

    assert "/guide/ask" in paths
    assert "/guide/remaining" in paths
    assert "/v1/guide/ask" in paths


def test_last_allowed_guide_question_and_daily_limit(client, db_session, monkeypatch):
    from models.rate_limit_models import RateLimitRecord

    ip = "192.0.2.100"
    monkeypatch.setattr(guide, "get_client_ip", lambda request: ip)
    monkeypatch.setattr(guide, "_call_guide", lambda *args: {"answer": "Test answer"})
    limit = guide.GUIDE_LIMIT
    for _ in range(limit - 1):
        db_session.add(RateLimitRecord(
            ip_address=ip, endpoint="guide", window_start=guide.time.time(), request_count=1
        ))
    db_session.commit()

    assert client.get("/guide/remaining").json() == {"remaining": 1, "limit": limit}
    assert client.post("/guide/ask", json={"question": "Test question"}).status_code == 200
    assert client.post("/guide/ask", json={"question": "Another question"}).status_code == 429
    assert client.get("/guide/remaining").json() == {"remaining": 0, "limit": limit}

def test_live_agenda_tools_discover_new_agendas_without_code_changes(engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from models.database import Bill
    from models.issue_models import Issue
    from services import guide_tools

    TestSession = sessionmaker(bind=engine)
    monkeypatch.setattr(guide_tools, "SessionLocal", TestSession)

    with TestSession() as db:
        db.query(Bill).filter(Bill.bill_id == "hr9876-119").delete()
        db.query(Issue).filter(Issue.slug == "future-mobility").delete()
        db.add(Issue(
            slug="future-mobility",
            title="Future Mobility",
            summary="Safe autonomous transport and next-generation mobility.",
        ))
        db.add(Bill(
            bill_id="hr9876-119",
            congress=119,
            bill_type="hr",
            bill_number=9876,
            title="Future Mobility Testing Act",
            summary_text="Establishes testing requirements for autonomous transportation.",
            latest_action_text="Referred to committee.",
        ))
        db.commit()

    agendas = guide_tools.search_agendas("What is new in Future Mobility?", 3)
    assert agendas["agendas"][0]["slug"] == "future-mobility"
    assert guide_tools._legislation_issue_slug(
        "Show current Future Mobility bills."
    ) == "future-mobility"

    context = guide_tools.get_agenda_context("future-mobility", 5)
    assert context["issue"]["title"] == "Future Mobility"
    assert context["agenda_path"] == "/issues/future-mobility"
    assert [bill["bill_id"] for bill in context["bills"]] == ["hr9876-119"]

    with TestSession() as db:
        db.query(Bill).filter(Bill.bill_id == "hr9876-119").delete()
        db.query(Issue).filter(Issue.slug == "future-mobility").delete()
        db.commit()


def test_guide_exposes_live_agenda_registry_tools():
    from services.guide_tools import GUIDE_TOOL_SCHEMAS

    names = {
        item["function"]["name"]
        for item in GUIDE_TOOL_SCHEMAS
        if item.get("function")
    }
    assert {"search_agendas", "get_agenda_context"} <= names



def test_promise_tool_reads_public_tracker_and_links_to_evidence(monkeypatch):
    from contextlib import nullcontext

    from routers import civic
    from services import guide_tools

    monkeypatch.setattr(guide_tools, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(
        civic, "list_promise_candidates",
        lambda **kwargs: {"total": 1, "items": [
            {"person_id": "michael_lawler", "display_name": "Michael Lawler"},
        ]},
    )

    def record(id, status, source_url):
        return {
            "id": id, "status": status, "source_url": source_url,
            "title": "Documented commitment", "description": "", "category": None,
            "promise_date": None, "evidence_reviews": [],
        }

    def get_candidate(person_id, db):
        assert person_id == "michael_lawler"
        return {
            "candidate": {"display_name": "Michael Lawler"},
            "items": [
                record(1, "pending", "https://example.com/pending"),
                record(2, "fulfilled", "https://example.com/fulfilled"),
                record(3, "fulfilled", None),
            ],
        }

    monkeypatch.setattr(civic, "get_candidate_promises", get_candidate)

    result = guide_tools.execute_guide_tool(
        "search_promises", {"candidate_name": "Michael Lawler", "status": "fulfilled"},
    )
    assert result["outcome_counts"] == {"pending": 1, "fulfilled": 1}
    assert result["matching_record_count"] == 1
    assert result["promises"][0]["path"] == "/promises/michael_lawler/2"
    assert result["promises"][0]["recorded_outcome"] == "fulfilled"

    detail = guide_tools.search_promises(person_id="michael_lawler", promise_id=1)
    assert detail["promises"][0]["recorded_outcome"] == "pending"

def test_page_shortcuts_use_current_route_without_model(client, monkeypatch):
    def unexpected(*args):
        raise AssertionError("Page shortcuts should not require a model call")

    monkeypatch.setattr(guide, "_call_guide", unexpected)
    for path, label in [
        ("/", "home feed"), ("/watch/community-1541", "post viewer"),
        ("/politics/bill/H.R.1234", "bill page"), ("/agenda", "People’s Agenda"),
        ("/promises/example/23", "promise record"), ("/messages", "messages page"),
    ]:
        response = client.post("/guide/ask", json={
            "question": "Explain what I am looking at on this page in simple terms.",
            "context": {"page": path + "?token=secret"},
            "history": [{"role": "assistant", "content": "You were on a different page."}],
        })
        assert response.status_code == 200
        answer = response.json()["answer"]
        assert label in answer and "PoliticsGram" in answer
        assert "secret" not in answer and "URL" not in answer

    for question in ["Help me use this page. What should I do first?", "What can I do next from this page?"]:
        assert "post" in client.post("/guide/ask", json={
            "question": question, "context": {"page": "/"},
        }).json()["answer"]


def test_guide_route_privacy_and_brand():
    assert guide.current_path("/politics/bill/H.R.1234?key=private#anchor") == "/politics/bill/H.R.1234"
    assert guide.current_path("/reset-password?token=private") == "/reset-password"
    assert guide.current_path("https://other.example/path") == ""
    assert guide.current_path(None) == ""
    assert guide.page_shortcut("Who sponsored this bill?", "/politics/bill/H.R.1234") is None
    assert "PoliticsGram" in guide.GUIDE_SYSTEM_PROMPT
    assert "wethepeople" not in (guide.GUIDE_SYSTEM_PROMPT + json.dumps(guide.GUIDE_TOOL_SCHEMAS)).lower()
