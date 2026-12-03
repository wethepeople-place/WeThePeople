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


def test_zip_representative_question_uses_one_model_round_trip(monkeypatch):
    calls = []
    source_url = "https://clerk.house.gov/Votes/2026327"
    model_payload = json.dumps({
        "answer": "Andy Harris voted Yea on the latest recorded roll call.",
        "follow_up_questions": ["Show me the next four votes."],
        "action": None,
        "sources": [{"label": "Official House roll call", "url": source_url}],
    })

    def fake_post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return _FakeResponse({
            "model": "openai/gpt-5-mini",
            "choices": [{
                "message": {
                    "role": "assistant",
                    # Reproduce the double-encoded provider response observed
                    # in production.
                    "content": json.dumps(model_payload),
                }
            }],
            "usage": {"prompt_tokens": 80, "completion_tokens": 40, "cost": 0},
        })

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
                "latest_votes": [{
                    "position": "Yea",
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

    assert len(calls) == 1
    assert "tools" not in calls[0]["json"]
    assert "Verified read-only WeThePeople tool result" in calls[0]["json"]["messages"][-1]["content"]
    assert result["answer"].startswith("Andy Harris voted Yea")
    assert result["suggestions"] == ["Show me the next four votes."]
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

    assert legislation["links"][0] == {
        "path": "/politics/legislation",
        "label": "Explore related legislation",
    }
    assert influence["links"] == [
        {"path": "/defense/companies/boeing", "label": "View Boeing"},
        {"path": "/influence", "label": "Trace money and influence"},
    ]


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
