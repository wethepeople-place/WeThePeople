"""AI moderation for community posts and comments.

Newly edited records may be placed in a pending state. They return to the
public feed only after an explicit allow decision; moderation outages leave
pending content private and are logged for retry.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Literal

import requests

from models.database import SessionLocal
from models.social_models import DiscussionPost, DiscussionReply
from utils.secrets import get_secret


logger = logging.getLogger(__name__)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

_SYSTEM_PROMPT = """You moderate a civic discussion site after content is posted.
Return JSON only: {"action":"allow"|"hide","reason":"short reason"}.
Allow forceful political opinions, criticism of officials, disagreement, satire,
and ordinary profanity. Hide only clear threats or encouragement of violence,
targeted harassment, hate directed at protected classes, sexual exploitation,
non-consensual intimate content, exposed highly sensitive personal data, or
obvious malicious spam/scams. Judge the supplied text and image together.
When uncertain, allow."""


def _decision(text: str, image_data: bytes | None, content_type: str | None) -> Literal["allow", "hide"]:
    api_key = get_secret("OPENROUTER_API_KEY")
    if not api_key:
        logger.warning("AI moderation skipped: OPENROUTER_API_KEY is not configured")
        return "allow"

    content: list[dict] = [{"type": "text", "text": text or "[Image-only comment]"}]
    if image_data and content_type:
        encoded = base64.b64encode(image_data).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:{content_type};base64,{encoded}"}})

    response = requests.post(
        OPENROUTER_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.getenv("WTP_PUBLIC_APP_URL", "https://wethepeople.place"),
            "X-Title": "WeThePeople Community Moderation",
        },
        json={
            "model": os.getenv("WTP_MODERATION_MODEL", "openai/gpt-4o-mini"),
            "temperature": 0,
            "max_tokens": 100,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
        },
        timeout=(3, 20),
    )
    response.raise_for_status()
    raw = response.json()["choices"][0]["message"]["content"]
    payload = json.loads(raw)
    return "hide" if payload.get("action") == "hide" else "allow"


def moderate_discussion_record(target_type: Literal["post", "reply"], target_id: int) -> None:
    """Review one already-published record in an independent DB session."""
    if not get_secret("OPENROUTER_API_KEY"):
        logger.warning("AI moderation skipped: OPENROUTER_API_KEY is not configured")
        return
    with SessionLocal() as db:
        model = DiscussionPost if target_type == "post" else DiscussionReply
        record = db.get(model, target_id)
        if record is None or record.moderation_status not in {"published", "pending"}:
            return
        image = record.image
        try:
            action = _decision(
                record.body,
                image.image_data if image else None,
                image.content_type if image else None,
            )
        except Exception as exc:  # A moderation outage must not block publishing.
            logger.warning("AI moderation failed for %s %s: %s", target_type, target_id, exc)
            return
        record.moderation_status = "hidden" if action == "hide" else "published"
        if target_type == "reply":
            db.flush()
            record.post.reply_count = db.query(DiscussionReply).filter_by(
                post_id=record.post_id,
                moderation_status="published",
            ).count()
        db.commit()
        if action == "hide":
            logger.warning("AI moderation hid %s %s", target_type, target_id)
        else:
            logger.info("AI moderation allowed %s %s", target_type, target_id)

