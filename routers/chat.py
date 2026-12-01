"""
Chat assistant router — AI-powered conversational interface for WeThePeople.

Two-tier intent resolution:
  1. Cached Q&A pairs (free, instant)
  2. OpenAI via OpenRouter fallback (rate-limited)

Rate limit: 10 model questions per IP per day (free tier).
"""

import hashlib
import logging
import os
import threading
import time
from typing import Optional

import requests

from cachetools import TTLCache

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from services.auth import get_client_ip
from services.rate_limit_store import check_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000, description="User question")
    context: Optional[dict] = Field(None, description="Current page context: {page, entity_id}")


class ChatAction(BaseModel):
    type: str  # 'navigate' | 'search'
    path: Optional[str] = None
    query: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    action: Optional[ChatAction] = None
    cached: bool = False


# ---------------------------------------------------------------------------
# Rate limiting (10 model calls / day / IP) — persistent SQLite store
# ---------------------------------------------------------------------------

_CHAT_FREE_LIMIT = int(os.getenv("WTP_CHAT_FREE_LIMIT", "10"))
_CHAT_WINDOW = 86400  # 24 hours


def _get_remaining_questions(ip: str) -> int:
    """Return how many model questions this IP has left today (read-only)."""
    from models.database import get_db
    from services.rate_limit_store import RateLimitRecord
    db = next(get_db())
    try:
        cutoff = time.time() - _CHAT_WINDOW
        count = (
            db.query(RateLimitRecord)
            .filter(
                RateLimitRecord.ip_address == ip,
                RateLimitRecord.endpoint == "chat",
                RateLimitRecord.window_start >= cutoff,
            )
            .count()
        )
        return max(0, _CHAT_FREE_LIMIT - count)
    finally:
        db.close()


def _consume_rate_limit(ip: str) -> int:
    """Consume one rate limit token. Returns remaining. Raises 429 if exhausted."""
    allowed, remaining, _ = check_rate_limit(
        ip=ip,
        endpoint="chat",
        max_requests=_CHAT_FREE_LIMIT,
        window_seconds=_CHAT_WINDOW,
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Daily limit reached: {_CHAT_FREE_LIMIT} AI questions per day. "
                   f"Try again tomorrow, or ask a question that can be answered from our FAQ.",
        )
    return remaining


# ---------------------------------------------------------------------------
# Response cache (in-memory, keyed by normalized question hash)
# ---------------------------------------------------------------------------

_response_cache: TTLCache = TTLCache(maxsize=500, ttl=3600)
_cache_lock = threading.Lock()


def _cache_key(question: str) -> str:
    normalized = question.lower().strip()
    # Remove common filler words for better matching
    for word in ["please", "can you", "could you", "tell me", "show me", "what is", "what are"]:
        normalized = normalized.replace(word, "")
    normalized = " ".join(normalized.split())  # collapse whitespace
    return hashlib.md5(normalized.encode()).hexdigest()


def _cache_get(question: str) -> Optional[dict]:
    key = _cache_key(question)
    with _cache_lock:
        return _response_cache.get(key)


def _cache_set(question: str, response: dict) -> None:
    key = _cache_key(question)
    with _cache_lock:
        _response_cache[key] = response


# ---------------------------------------------------------------------------
# Civic Guide system prompt
# ---------------------------------------------------------------------------

_DEFAULT_CHAT_PROMPT = (
    "You are an assistant for a civic transparency platform. "
    "Be concise. Direct users to relevant pages. Never make up data."
)
CHAT_SYSTEM_PROMPT = os.getenv("CHAT_SYSTEM_PROMPT", _DEFAULT_CHAT_PROMPT).replace("\\n", "\n")

_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-5-mini")
_OPENROUTER_TIMEOUT_SECONDS = float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "30"))


# ---------------------------------------------------------------------------
# OpenRouter call
# ---------------------------------------------------------------------------

def _call_openrouter(question: str, context: Optional[dict] = None) -> dict:
    """Call an explicit OpenAI model through OpenRouter and parse the response."""
    from services.budget import check_budget, log_token_usage, record_spend

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY is not configured")

    # The OpenRouter key also has a provider-side hard cap. This local check
    # preserves the application's existing defense in depth.
    allowed, _ = check_budget(estimated_cost=0.005)
    if not allowed:
        return {"answer": "I'm temporarily unavailable. Please try again later.", "action": None, "cached": False}

    user_message = question
    if context:
        import re
        # Sanitize context fields to prevent prompt injection.
        page = re.sub(r'[^a-zA-Z0-9/_-]', '', context.get("page", "unknown"))[:60]
        entity_id = re.sub(r'[^a-zA-Z0-9_-]', '', context.get("entity_id", ""))[:60]
        user_message = f"[User is on page: {page}"
        if entity_id:
            user_message += f", viewing entity: {entity_id}"
        user_message += f"]\n\n{question}"

    payload = {
        "model": _OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": CHAT_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
        "max_completion_tokens": 500,
        "reasoning": {"effort": "minimal"},
        "usage": {"include": True},
    }
    response = requests.post(
        _OPENROUTER_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://app.wethepeople.place",
            "X-Title": "WeThePeople Civic Guide",
        },
        json=payload,
        timeout=_OPENROUTER_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    data = response.json()

    choices = data.get("choices") or []
    message = choices[0].get("message", {}) if choices else {}
    text = message.get("content")
    if isinstance(text, list):
        text = "".join(
            part.get("text", "")
            for part in text
            if isinstance(part, dict) and part.get("type") == "text"
        )
    if not isinstance(text, str) or not text.strip():
        text = "I wasn't able to generate a response. Please try rephrasing your question."
    else:
        text = text.strip()

    # OpenRouter returns the exact routed model and billed cost in usage.
    usage = data.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens") or 0)
    out_tok = int(usage.get("completion_tokens") or 0)
    cost = float(usage.get("cost") or 0)
    routed_model = data.get("model") or _OPENROUTER_MODEL
    if cost > 0:
        record_spend(cost, routed_model, in_tok, out_tok)
        log_token_usage("chat_agent", routed_model, in_tok, out_tok, cost, question[:100])

    # Parse the existing ACTION convention until native tool calls are added.
    action = None
    answer_lines = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("ACTION:"):
            import json
            try:
                action_data = json.loads(stripped[7:])
                action = action_data
            except json.JSONDecodeError:
                answer_lines.append(line)
        else:
            answer_lines.append(line)

    answer = "\n".join(answer_lines).strip()
    if not answer and action:
        if action.get("type") == "navigate":
            answer = "Taking you there now."
        elif action.get("type") == "search":
            answer = f"Searching for \"{action.get('query', '')}\"..."

    result = {"answer": answer, "cached": False}
    if action:
        result["action"] = action
    return result


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/ask", response_model=ChatResponse)
def ask_question(body: ChatRequest, request: Request):
    """
    Ask a question about the platform data.

    Checks cache first, then falls back to OpenAI through OpenRouter.
    Rate limited: 10 model questions per IP per day.
    """
    question = body.question.strip()
    logger.info("Chat question received: %r", question[:100])

    # Check cache first (free, no rate limit consumed)
    cached = _cache_get(question)
    if cached:
        return ChatResponse(
            answer=cached["answer"],
            action=ChatAction(**cached["action"]) if cached.get("action") else None,
            cached=True,
        )

    # X-Forwarded-For is honored only when the immediate hop is a trusted
    # proxy; see services/auth.get_client_ip. Otherwise we use the direct
    # client IP, since the bare XFF header is trivially spoofable and would
    # let any caller bypass the per-IP rate limit (model calls are a real
    # cost vector, not just abuse).
    client_ip = get_client_ip(request)

    # Consume rate limit BEFORE the model call to prevent race conditions
    remaining = _consume_rate_limit(client_ip)

    # Call OpenAI through OpenRouter
    try:
        result = _call_openrouter(question, body.context)
    except ValueError as e:
        # OPENROUTER_API_KEY not set
        raise HTTPException(status_code=503, detail="AI chat is temporarily unavailable.")
    except Exception as e:
        logger.error("AI request failed: %s", e)
        raise HTTPException(status_code=500, detail="AI request failed. Please try again later.")

    # Cache the response
    _cache_set(question, result)

    return ChatResponse(
        answer=result["answer"],
        action=ChatAction(**result["action"]) if result.get("action") else None,
        cached=False,
    )


@router.get("/remaining")
def get_remaining_questions(request: Request):
    """Check how many AI questions the caller has remaining today."""
    client_ip = get_client_ip(request)
    try:
        remaining = _get_remaining_questions(client_ip)
    except Exception as e:
        logger.warning("rate limit check failed (table may not exist): %s", e)
        remaining = _CHAT_FREE_LIMIT
    return {"remaining": remaining, "limit": _CHAT_FREE_LIMIT}
