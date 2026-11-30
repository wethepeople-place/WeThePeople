"""Tests for /chat router endpoints."""

import pytest

from routers import chat


class _FakeOpenRouterResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "model": "openai/gpt-5-mini",
            "choices": [{
                "message": {
                    "content": 'Here is the page.\\nACTION:{"type":"navigate","path":"/representatives"}'
                }
            }],
            "usage": {
                "prompt_tokens": 20,
                "completion_tokens": 10,
                "cost": 0.000025,
            },
        }


def test_openrouter_call_uses_openai_model(monkeypatch):
    """Civic Guide calls the pinned OpenAI model through OpenRouter."""
    captured = {}
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr("services.budget.check_budget", lambda estimated_cost: (True, 5.0))
    monkeypatch.setattr("services.budget.record_spend", lambda *args: None)
    monkeypatch.setattr("services.budget.log_token_usage", lambda *args: None)

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeOpenRouterResponse()

    monkeypatch.setattr(chat.requests, "post", fake_post)
    result = chat._call_openrouter("Show my representatives", {"page": "/home"})

    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["json"]["model"] == "openai/gpt-5-mini"
    assert captured["json"]["messages"][0]["role"] == "system"
    assert captured["headers"]["Authorization"] == "Bearer test-openrouter-key"
    assert result["answer"] == "Here is the page."
    assert result["action"] == {"type": "navigate", "path": "/representatives"}


def test_openrouter_call_requires_key(monkeypatch):
    """Missing OpenRouter configuration fails closed before a network call."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        chat._call_openrouter("Hello")




def test_chat_ask_422_empty_body(client):
    """POST /chat/ask with empty body returns 422."""
    r = client.post("/chat/ask", json={})
    assert r.status_code == 422


def test_chat_ask_422_empty_question(client):
    """POST /chat/ask with empty question string returns 422."""
    r = client.post("/chat/ask", json={"question": ""})
    assert r.status_code == 422


def test_chat_ask_faq_response(client):
    """POST /chat/ask with a known FAQ-like question returns a response."""
    r = client.post("/chat/ask", json={"question": "What is WeThePeople?"})
    # May return 200 (FAQ hit or OpenRouter call) or 500 (no API key)
    # Either way, should not be 422
    assert r.status_code in (200, 429, 500)
    if r.status_code == 200:
        data = r.json()
        assert "answer" in data
        assert isinstance(data["answer"], str)
        assert len(data["answer"]) > 0


def test_chat_ask_with_context(client):
    """POST /chat/ask with page context is accepted."""
    r = client.post("/chat/ask", json={
        "question": "What data do you have?",
        "context": {"page": "/finance", "entity_id": "test-bank"},
    })
    # Should not fail validation
    assert r.status_code in (200, 429, 500)


def test_chat_ask_question_too_long(client):
    """POST /chat/ask with question exceeding max length returns 422."""
    r = client.post("/chat/ask", json={"question": "x" * 2001})
    assert r.status_code == 422
