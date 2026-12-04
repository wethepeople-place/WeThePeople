"""OpenRouter-backed, source-grounded bill summary generation.

Congress.gov's CRS summaries arrive after many new bills are already visible.
For bills without CRS text, this service creates 3-5 short plain-English points
from official bill text when available (otherwise from official bill metadata),
stores the points on bills.metadata_json, and reuses them everywhere.

The public request never waits for the model. schedule_summary_generation
runs at most two generations concurrently and deduplicates bill IDs.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from typing import Any, Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = os.getenv("WTP_BILL_SUMMARY_MODEL") or os.getenv("OPENROUTER_MODEL", "openai/gpt-5-mini")
GENERATION_TIMEOUT_SECONDS = 25
TEXT_FETCH_TIMEOUT_SECONDS = 15
MAX_SOURCE_CHARACTERS = 18000
MAX_POINT_CHARACTERS = 110
MAX_POINTS = 5
_MIN_POINTS = 3

_in_flight: set[str] = set()
_in_flight_lock = threading.Lock()
_generation_slots = threading.BoundedSemaphore(2)

SYSTEM_PROMPT = """You summarize United States congressional legislation for
a nonpartisan public-records website. Return JSON only:
{"points":["point 1","point 2","point 3"]}

Rules:
- Return 3 to 5 points.
- Each point must be one short sentence, 8 to 18 words, and no more than 110 characters.
- Use plain English, neutral language, and active voice.
- Explain the main practical provisions. Do not repeat the bill title.
- Do not include legislative procedure unless it materially changes the bill.
- Use only the supplied official text and metadata. Never guess intent, effects,
  costs, eligibility, deadlines, or enforcement details.
- If only metadata is available, describe only facts explicitly stated there.
- No markdown, labels, preamble, citations, or commentary outside the JSON.
"""


def _ensure_meta_dict(raw_meta: Any) -> dict[str, Any]:
    if isinstance(raw_meta, dict):
        return dict(raw_meta)
    if isinstance(raw_meta, str) and raw_meta.strip():
        try:
            value = json.loads(raw_meta)
            if isinstance(value, dict):
                return value
        except (TypeError, ValueError):
            pass
    return {}


def _parse_subjects(subjects_json: Any) -> list[str]:
    value = subjects_json
    if isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return []
    if isinstance(value, dict):
        value = value.get("items") or value.get("subjects") or []
    if not isinstance(value, list):
        return []
    subjects: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name")
        if item:
            subjects.append(str(item).strip())
    return [item for item in subjects if item][:8]


def _compact_point(value: str) -> str:
    point = re.sub(r"<[^>]*>", " ", value)
    point = re.sub(r"^\s*(?:[-*•●◦]|\d{1,2}[.)])\s*", "", point)
    point = re.sub(r"\s+", " ", point).strip(" \t\r\n-•")
    if not point:
        return ""
    if len(point) > MAX_POINT_CHARACTERS:
        candidate = point[:MAX_POINT_CHARACTERS]
        cut_at = candidate.rfind(" ")
        if cut_at < 72:
            cut_at = MAX_POINT_CHARACTERS - 1
        point = candidate[:cut_at].rstrip(" ,:;") + "…"
    return point


def cached_ai_points(bill) -> list[str]:
    meta = _ensure_meta_dict(getattr(bill, "metadata_json", None))
    raw_points = meta.get("ai_summary_points")
    if isinstance(raw_points, list):
        points = [_compact_point(str(point)) for point in raw_points]
        return [point for point in points if point][:MAX_POINTS]

    legacy = meta.get("ai_summary")
    if isinstance(legacy, str) and legacy.strip():
        lines = [
            _compact_point(line)
            for line in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z0-9])", legacy)
        ]
        return [line for line in lines if line][:MAX_POINTS]
    return []


def cached_ai_summary(bill) -> Optional[str]:
    points = cached_ai_points(bill)
    return "\n".join(points) if points else None


def _official_text_urls(bill) -> list[str]:
    urls: list[str] = []
    full_text_url = (getattr(bill, "full_text_url", None) or "").strip()
    if full_text_url.startswith("http"):
        urls.append(full_text_url)

    congress = getattr(bill, "congress", None)
    bill_type = (getattr(bill, "bill_type", "") or "").lower()
    bill_number = getattr(bill, "bill_number", None)
    if congress and bill_type and bill_number:
        version = "is" if bill_type.startswith("s") else "ih"
        package = f"BILLS-{congress}{bill_type}{bill_number}{version}"
        urls.extend([
            f"https://www.govinfo.gov/content/pkg/{package}/html/{package}.htm",
            f"https://www.govinfo.gov/content/pkg/{package}/xml/{package}.xml",
        ])
    return list(dict.fromkeys(urls))


def _fetch_official_text(bill) -> tuple[Optional[str], Optional[str]]:
    headers = {"User-Agent": "WeThePeople/1.0 (https://app.wethepeople.place)"}
    for url in _official_text_urls(bill):
        try:
            response = requests.get(url, timeout=TEXT_FETCH_TIMEOUT_SECONDS, headers=headers)
            if response.status_code != 200 or len(response.text or "") < 120:
                continue
            soup = BeautifulSoup(response.text, "lxml")
            for node in soup(["script", "style", "nav", "header", "footer"]):
                node.decompose()
            text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
            if len(text) >= 120:
                return text[:MAX_SOURCE_CHARACTERS], url
        except Exception as exc:
            logger.info("bill_ai_summary: official text fetch failed for %s: %s", url, exc)
    return None, None


def _build_user_prompt(bill, official_text: Optional[str]) -> str:
    subjects = _parse_subjects(getattr(bill, "subjects_json", None))
    metadata = [
        f"Bill ID: {getattr(bill, 'bill_id', '')}",
        f"Title: {(getattr(bill, 'title', '') or '').strip()}",
        f"Policy area: {getattr(bill, 'policy_area', None) or 'Not provided'}",
        f"Subjects: {', '.join(subjects) if subjects else 'Not provided'}",
        f"Latest official action: {getattr(bill, 'latest_action_text', None) or 'Not provided'}",
    ]
    if official_text:
        metadata.append("Official bill text excerpt:\n" + official_text)
    else:
        metadata.append(
            "Official bill text was not available. Keep every point strictly "
            "limited to facts explicit in the title and metadata."
        )
    return "\n".join(metadata)


def _parse_model_points(content: str) -> list[str]:
    value = (content or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
    try:
        payload = json.loads(value)
    except (TypeError, ValueError):
        logger.warning("bill_ai_summary: model returned invalid JSON")
        return []
    raw_points = payload.get("points") if isinstance(payload, dict) else None
    if not isinstance(raw_points, list):
        return []

    points: list[str] = []
    seen: set[str] = set()
    for raw in raw_points:
        point = _compact_point(str(raw))
        key = point.casefold()
        if not point or key in seen:
            continue
        seen.add(key)
        points.append(point)
        if len(points) >= MAX_POINTS:
            break
    return points if len(points) >= _MIN_POINTS else []


def generate_and_cache_summary(bill, db_session) -> Optional[str]:
    """Generate and persist compact points. Returns None on any failure."""
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        logger.info("bill_ai_summary: OPENROUTER_API_KEY unset; skipping")
        return None

    existing = cached_ai_summary(bill)
    if existing:
        return existing

    title = (getattr(bill, "title", "") or "").strip()
    if not title:
        return None

    official_text, official_text_url = _fetch_official_text(bill)
    payload = {
        "model": DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(bill, official_text)},
        ],
        "max_completion_tokens": 500,
        "reasoning": {"effort": "minimal"},
        "usage": {"include": True},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://app.wethepeople.place",
        "X-Title": "WeThePeople bill summaries",
    }

    try:
        response = requests.post(
            OPENROUTER_URL,
            json=payload,
            headers=headers,
            timeout=GENERATION_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        points = _parse_model_points(content if isinstance(content, str) else "")
    except Exception as exc:
        logger.warning(
            "bill_ai_summary: OpenRouter generation failed for %s: %s",
            getattr(bill, "bill_id", "?"),
            exc,
        )
        return None

    if not points:
        return None

    meta = _ensure_meta_dict(getattr(bill, "metadata_json", None))
    meta.update({
        "ai_summary_points": points,
        "ai_summary": "\n".join(points),
        "ai_summary_model": DEFAULT_MODEL,
        "ai_summary_basis": "official_text" if official_text else "official_metadata",
        "ai_summary_text_url": official_text_url,
    })
    try:
        bill.metadata_json = meta
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(bill, "metadata_json")
        db_session.commit()
    except Exception as exc:
        logger.warning("bill_ai_summary: failed to cache summary: %s", exc)
        try:
            db_session.rollback()
        except Exception:
            pass
        return None
    return "\n".join(points)


def schedule_summary_generation(bill_id: str) -> bool:
    """Schedule one non-blocking generation. False means in-flight or no key."""
    if not os.getenv("OPENROUTER_API_KEY", "").strip():
        return False
    with _in_flight_lock:
        if bill_id in _in_flight:
            return False
        _in_flight.add(bill_id)

    def _run() -> None:
        session = None
        try:
            with _generation_slots:
                from models.database import Bill, SessionLocal
                session = SessionLocal()
                bill = session.query(Bill).filter(Bill.bill_id == bill_id).first()
                if bill is not None and not bill.summary_text and not cached_ai_summary(bill):
                    generate_and_cache_summary(bill, session)
        except Exception as exc:
            logger.warning("bill_ai_summary: background generation failed for %s: %s", bill_id, exc)
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
            with _in_flight_lock:
                _in_flight.discard(bill_id)

    threading.Thread(target=_run, daemon=True, name=f"bill-summary-{bill_id}").start()
    return True
