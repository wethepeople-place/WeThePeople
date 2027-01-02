"""Civic forecasts: opinions, not gambling or financial products."""

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from jose import JWTError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.auth_models import User
from models.database import Bill, get_db
from models.forecast_models import (
    ExternalForecastMarket, ExternalForecastPrediction, ForecastMarket, ForecastPrediction, ForecastResolutionProposal, ForecastResolutionReceipt,
    ForecastResolutionAppeal,
    ReviewedCivicPromise,
)
from models.issue_models import IssueBill
from services.audit import log_from_request
from services.forecast_tokens import verify_election_contest
from services.forecast_promise_system_events import publish_forecast_opened, publish_forecast_resolved
from services.jwt_auth import get_current_user, get_optional_user
from services.rbac import require_role
from services.social_link_classifier import ISSUE_TERMS

router = APIRouter(prefix="/forecasts", tags=["forecasts"])
MIN_PUBLIC_RESPONSES = 5
DEMO_EMAIL_PREFIX = "demo.discussion."
LEGISLATION_RESOLUTION_HOSTS = {"congress.gov", "www.congress.gov", "govinfo.gov", "www.govinfo.gov"}


def _protect_private_forecast_response(response: Response) -> None:
    """Prevent browsers or intermediaries from retaining a viewer's choice."""
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization, Cookie"


def _reject_synthetic_user(user: User) -> None:
    if user.email.lower().startswith(DEMO_EMAIL_PREFIX):
        raise HTTPException(status_code=403, detail="Synthetic demo accounts cannot participate in Civic Forecasts")


def _approved_resolution_source(market: ForecastMarket, source_url: str) -> bool:
    host = (urlparse(source_url).hostname or "").lower()
    if market.market_type == "bill":
        return host in LEGISLATION_RESOLUTION_HOSTS
    if market.market_type == "election":
        original_host = (urlparse(market.source_url).hostname or "").lower()
        return host.endswith(".gov") or host == original_host
    if market.market_type == "community":
        original_host = (urlparse(market.source_url).hostname or "").lower()
        return bool(original_host) and host == original_host
    return False


class PredictionWrite(BaseModel):
    option_key: str = Field(min_length=1, max_length=120)


class ElectionPredictionWrite(PredictionWrite):
    contest_token: str = Field(min_length=20, max_length=5000)


class ElectionMarketLookup(BaseModel):
    contest_token: str = Field(min_length=20, max_length=5000)


class CommunityForecastWrite(BaseModel):
    question: str = Field(min_length=12, max_length=500)
    topic_slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    closes_at: datetime
    resolves_at: datetime
    resolution_criteria: str = Field(min_length=40, max_length=3000)
    source_url: str = Field(min_length=8, max_length=500, pattern=r"^https://")
    background_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")

    @field_validator("question", "resolution_criteria")
    @classmethod
    def clean_text(cls, value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()


class CommunityForecastReview(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=10, max_length=2000)


class ResolutionWrite(BaseModel):
    status: Literal["resolved", "void"]
    resolved_option: str | None = Field(default=None, max_length=120)
    source_url: str = Field(min_length=8, max_length=500, pattern=r"^https://")
    reason: str = Field(min_length=20, max_length=2000)


class ResolutionReview(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=20, max_length=2000)


class AppealWrite(BaseModel):
    source_url: str = Field(min_length=8, max_length=500, pattern=r"^https://")
    reason: str = Field(min_length=40, max_length=3000)


class AppealReview(BaseModel):
    decision: Literal["accepted", "rejected"]
    reason: str = Field(min_length=20, max_length=2000)


class ReviewedPromiseWrite(BaseModel):
    person_id: str = Field(min_length=1, max_length=100)
    person_name: str = Field(min_length=2, max_length=300)
    office: str = Field(min_length=2, max_length=300)
    exact_quote: str = Field(min_length=10, max_length=5000)
    source_url: str = Field(min_length=8, max_length=500, pattern=r"^https://")
    promise_date: datetime
    jurisdiction: str = Field(min_length=2, max_length=200)
    government_level: Literal["federal", "state", "local", "tribal", "territorial"]
    deadline: datetime
    measurable_criteria: str = Field(min_length=40, max_length=5000)
    evidence_plan: str = Field(min_length=40, max_length=5000)
    template_version: str = Field(min_length=1, max_length=30)


class ReviewedPromiseDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=20, max_length=2000)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _normalized_question(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", value.lower()).split())


def _question_similarity(left: str, right: str) -> float:
    left_words = set(_normalized_question(left).split())
    right_words = set(_normalized_question(right).split())
    if not left_words or not right_words:
        return 0.0
    return len(left_words & right_words) / len(left_words | right_words)


def _similar_forecasts(db: Session, question: str, limit: int = 5) -> list[dict]:
    """Return only reviewed forecasts that are safe to show publicly."""
    normalized = _normalized_question(question)
    candidates = db.query(ForecastMarket).filter(
        ForecastMarket.status.in_(("open", "locked", "resolved")),
    ).order_by(ForecastMarket.created_at.desc()).limit(250).all()
    matches = []
    for market in candidates:
        score = 1.0 if _normalized_question(market.question) == normalized else _question_similarity(question, market.question)
        if score >= 0.42:
            matches.append({"id": market.id, "question": market.question, "status": market.status, "score": round(score, 2)})
    return sorted(matches, key=lambda item: (-item["score"], item["id"]))[:limit]


def _has_similar_pending_forecast(db: Session, question: str) -> bool:
    """Check private submissions without returning content that could leak it."""
    normalized = _normalized_question(question)
    candidates = db.query(ForecastMarket.question).filter(
        ForecastMarket.market_type == "community",
        ForecastMarket.status == "pending",
    ).order_by(ForecastMarket.created_at.desc()).limit(250).all()
    for (candidate_question,) in candidates:
        score = (
            1.0
            if _normalized_question(candidate_question) == normalized
            else _question_similarity(question, candidate_question)
        )
        if score >= 0.72:
            return True
    return False


def _validate_community_dates(body: CommunityForecastWrite) -> None:
    now = datetime.now(timezone.utc)
    closes_at = _utc(body.closes_at)
    resolves_at = _utc(body.resolves_at)
    if closes_at <= now:
        raise HTTPException(status_code=422, detail="The prediction closing date must be in the future")
    if resolves_at < closes_at:
        raise HTTPException(status_code=422, detail="The resolution date cannot be earlier than the prediction closing date")
    if resolves_at > now + timedelta(days=3653):
        raise HTTPException(status_code=422, detail="The resolution date must be within ten years")
    question = body.question.strip()
    if not question.endswith("?"):
        raise HTTPException(status_code=422, detail="Write the forecast as a clear question ending with a question mark")
    if not re.match(r"^(will|is|are|does|do|has|have|can|could|would|should)\b", question, flags=re.I):
        raise HTTPException(status_code=422, detail="Write an objective Yes or No question, such as: Will ...?")


def _context_bullets(text: str | None, limit: int = 4) -> list[str]:
    """Turn sourced civic text into short, scan-friendly statements."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return []
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", clean)
    bullets: list[str] = []
    for sentence in sentences:
        sentence = sentence.strip(" -•")
        if not sentence:
            continue
        if len(sentence) > 220:
            sentence = f"{sentence[:217].rsplit(' ', 1)[0]}…"
        bullets.append(sentence)
        if len(bullets) >= limit:
            break
    return bullets


def _bill_context(bill: Bill | None) -> tuple[str | None, list[str], str | None]:
    if bill is None:
        return None, [], None
    bullets = _context_bullets(bill.summary_text)
    if not bullets and bill.title:
        bullets.append(f'This measure is titled "{bill.title}."')
    if bill.policy_area and len(bullets) < 4:
        bullets.append(f"Policy area: {bill.policy_area}.")
    if bill.status_bucket and len(bullets) < 4:
        bullets.append(f"Current legislative stage: {bill.status_bucket.replace('_', ' ')}.")
    if bill.latest_action_text and len(bullets) < 4:
        bullets.extend(_context_bullets(f"Latest action: {bill.latest_action_text}", limit=4 - len(bullets)))
    return bill.title, bullets[:4], "Congress.gov / CRS"


def promise_forecasts_enabled() -> bool:
    """Fail closed; counsel and owner must explicitly enable production use."""
    return os.getenv("WTP_ENABLE_REVIEWED_PROMISE_FORECASTS", "false").lower() == "true"


def _market_payload(market: ForecastMarket, db: Session, user: User | None) -> dict:
    bill = db.get(Bill, market.subject_id) if market.market_type == "bill" else None
    context_title, context_bullets, context_source = _bill_context(bill)
    creator = db.get(User, market.created_by_user_id) if market.created_by_user_id else None
    if market.market_type == "community":
        context_title = "How this community forecast will be decided"
        context_bullets = _context_bullets(market.resolution_criteria, limit=4)
        context_source = (urlparse(market.source_url).hostname or market.source_url).removeprefix("www.")
    rows = db.query(ForecastPrediction.option_key).filter_by(market_id=market.id).all()
    counts = {str(option["key"]): 0 for option in market.options_json}
    for (choice,) in rows:
        if choice in counts:
            counts[choice] += 1
    total = sum(counts.values())
    visible = total >= MIN_PUBLIC_RESPONSES
    current = None
    if user:
        prediction = db.query(ForecastPrediction).filter_by(market_id=market.id, user_id=user.id).first()
        current = prediction.option_key if prediction else None
    return {
        "id": market.id,
        "market_type": market.market_type,
        "subject_id": market.subject_id,
        "question": market.question,
        "bill_title": bill.title if bill else None,
        "bill_summary": bill.summary_text if bill else None,
        "options": [{**option, "responses": counts[option["key"]] if visible else None,
                     "share": round(counts[option["key"]] * 100 / total) if visible and total else None}
                    for option in market.options_json],
        "status": "locked" if market.status == "open" and _utc(market.closes_at) <= datetime.now(timezone.utc) else market.status,
        "closes_at": market.closes_at.isoformat(),
        "source_url": market.source_url,
        "topic_slug": market.topic_slug,
        "resolves_at": market.resolves_at.isoformat() if market.resolves_at else None,
        "resolution_criteria": market.resolution_criteria,
        "background_url": market.background_url,
        "community_submitted": market.market_type == "community",
        "creator": ({"id": creator.id, "display_name": creator.display_name or "Community member"} if creator else None),
        "response_count": total if visible else None,
        "privacy_threshold": MIN_PUBLIC_RESPONSES,
        "current_user_choice": current,
        "context_title": context_title,
        "context_bullets": context_bullets,
        "context_source": context_source,
        "resolved_option": market.resolved_option,
        "resolution_source_url": market.resolution_source_url,
        "resolution_reason": market.resolution_reason,
        "resolved_at": market.resolved_at.isoformat() if market.resolved_at else None,
        "rules": "One changeable forecast per signed-in user. No money, purchases, prizes, payouts, or transferable points.",
    }


def _save_prediction(market: ForecastMarket, choice: str, user: User, db: Session) -> None:
    _reject_synthetic_user(user)
    if market.status != "open" or _utc(market.closes_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This forecast is closed")
    choices = {str(option["key"]) for option in market.options_json}
    if choice not in choices:
        raise HTTPException(status_code=422, detail="Choose one of the published forecast options")
    row = db.query(ForecastPrediction).filter_by(market_id=market.id, user_id=user.id).first()
    if row is None:
        row = ForecastPrediction(market_id=market.id, user_id=user.id, option_key=choice)
        db.add(row)
    else:
        row.option_key = choice
    db.commit()


def _external_option_key(label: object) -> str:
    return str(label).strip().lower()


def _external_market_payload(market: ExternalForecastMarket, db: Session, user: User | None) -> dict:
    keys = [_external_option_key(label) for label in market.outcomes_json]
    rows = db.query(ExternalForecastPrediction.option_key).filter_by(external_market_id=market.id).all()
    counts = {key: 0 for key in keys}
    for (choice,) in rows:
        if choice in counts:
            counts[choice] += 1
    total = sum(counts.values())
    visible = total >= MIN_PUBLIC_RESPONSES
    current = None
    if user:
        prediction = db.query(ExternalForecastPrediction).filter_by(external_market_id=market.id, user_id=user.id).first()
        current = prediction.option_key if prediction else None
    context_bullets = _context_bullets(market.description, limit=3)
    if not context_bullets:
        context_bullets = [
            "The market resolves according to the published rules linked below.",
            "The displayed probability reflects trading activity, not a public-opinion poll.",
            f"The current resolution deadline is {market.closes_at.strftime('%B %d, %Y')}.",
        ]
    return {
        "id": market.id, "provider_market_id": market.provider_market_id, "question": market.question,
        "outcomes": [{
            "key": keys[index], "label": label,
            "probability": round(float(market.implied_probabilities_json[index]) * 100, 1),
            "responses": counts[keys[index]] if visible else None,
            "share": round(counts[keys[index]] * 100 / total) if visible and total else None,
        } for index, label in enumerate(market.outcomes_json)],
        "volume": float(market.volume or 0), "liquidity": float(market.liquidity or 0),
        "closes_at": market.closes_at.isoformat(), "source_url": market.source_url,
        "observed_at": market.last_observed_at.isoformat(), "quality_score": market.quality_score,
        "matched_market_id": market.matched_market_id, "label": "Polymarket market-implied probability",
        "response_count": total if visible else None, "privacy_threshold": MIN_PUBLIC_RESPONSES,
        "current_user_choice": current,
        "context_title": "What this forecast is measuring",
        "context_bullets": context_bullets,
        "context_source": "Polymarket resolution rules",
        "rules": "One changeable prediction per signed-in user. No money, purchases, prizes, payouts, or transferable points.",
    }


def _bill_market(bill: Bill, db: Session) -> ForecastMarket:
    market = db.query(ForecastMarket).filter_by(market_type="bill", subject_id=bill.bill_id).first()
    if market:
        return market
    closes_at = datetime(bill.congress + 1908, 1, 3, tzinfo=timezone.utc)
    type_paths = {
        "hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution",
        "sjres": "senate-joint-resolution", "hconres": "house-concurrent-resolution",
        "sconres": "senate-concurrent-resolution", "hres": "house-resolution", "sres": "senate-resolution",
    }
    market = ForecastMarket(
        market_type="bill", subject_id=bill.bill_id,
        question=f"Will {bill.bill_type.upper()}. {bill.bill_number} become law before the end of the {bill.congress}th Congress?",
        options_json=[{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}],
        closes_at=closes_at,
        source_url=f"https://www.congress.gov/bill/{bill.congress}th-congress/{type_paths.get(bill.bill_type, 'house-bill')}/{bill.bill_number}",
    )
    db.add(market)
    try:
        db.flush()
        publish_forecast_opened(db, market)
        db.commit()
    except IntegrityError:
        db.rollback()
        market = db.query(ForecastMarket).filter_by(market_type="bill", subject_id=bill.bill_id).one()
    db.refresh(market)
    return market


def _election_market_identity(contest_token: str) -> tuple[dict, str]:
    try:
        contest = verify_election_contest(contest_token)
    except JWTError as exc:
        raise HTTPException(status_code=422, detail="Election forecast reference expired; refresh your official ballot") from exc
    options = contest.get("options") or []
    canonical = json.dumps({"election_id": contest.get("election_id"), "office": contest.get("office"),
                            "district": contest.get("district"), "options": options}, sort_keys=True, separators=(",", ":"))
    return contest, f"{contest.get('election_id')}:{hashlib.sha256(canonical.encode()).hexdigest()[:24]}"


@router.get("")
def open_forecasts(response: Response, market_type: Literal["bill", "election", "community"] | None = None,
                   issue_slug: str | None = Query(default=None, min_length=1, max_length=100),
                   limit: int = Query(default=50, ge=1, le=100),
                   user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    query = db.query(ForecastMarket).filter(
        ForecastMarket.status == "open",
        ForecastMarket.closes_at > datetime.now(timezone.utc),
    )
    if market_type:
        query = query.filter(ForecastMarket.market_type == market_type)
    if issue_slug:
        matching_bill_ids = db.query(IssueBill.bill_id).filter(IssueBill.issue_slug == issue_slug)
        query = query.filter(
            or_(
                and_(ForecastMarket.market_type == "bill", ForecastMarket.subject_id.in_(matching_bill_ids)),
                and_(ForecastMarket.market_type == "community", ForecastMarket.topic_slug == issue_slug),
            )
        )
    markets = query.order_by(ForecastMarket.closes_at.asc(), ForecastMarket.id.asc()).limit(limit).all()
    return {"items": [_market_payload(market, db, user) for market in markets], "privacy_threshold": MIN_PUBLIC_RESPONSES}


@router.get("/market/{market_id}")
def forecast_market(market_id: int, response: Response, user: User | None = Depends(get_optional_user),
                    db: Session = Depends(get_db)):
    """Return one published native forecast, including the viewer's saved choice."""
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None or market.status not in {"open", "locked", "resolved", "void"}:
        raise HTTPException(status_code=404, detail="Forecast not found")
    return _market_payload(market, db, user)


@router.put("/market/{market_id}")
def predict_forecast_market(market_id: int, body: PredictionWrite, response: Response,
                            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save a prediction from a feed card without exposing private subject identifiers."""
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None or market.status != "open":
        raise HTTPException(status_code=404, detail="Forecast not found")
    _save_prediction(market, body.option_key, user, db)
    return _market_payload(market, db, user)


@router.get("/community/similar")
def similar_community_forecasts(question: str = Query(min_length=8, max_length=500),
                                db: Session = Depends(get_db)):
    return {"items": _similar_forecasts(db, question)}


@router.post("/community", status_code=201)
def submit_community_forecast(body: CommunityForecastWrite, request: Request, response: Response,
                              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _reject_synthetic_user(user)
    _validate_community_dates(body)
    pending_count = db.query(ForecastMarket).filter_by(
        market_type="community", created_by_user_id=user.id, status="pending",
    ).count()
    if pending_count >= 5:
        raise HTTPException(status_code=429, detail="You already have five forecasts waiting for review")
    similar = _similar_forecasts(db, body.question)
    if similar and similar[0]["score"] >= 0.72:
        raise HTTPException(status_code=409, detail=f"A very similar forecast already exists: {similar[0]['question']}")
    if _has_similar_pending_forecast(db, body.question):
        raise HTTPException(status_code=409, detail="A similar forecast submission is already awaiting review")
    market = ForecastMarket(
        market_type="community",
        subject_id=f"community-{uuid.uuid4().hex}",
        question=body.question,
        options_json=[{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}],
        status="pending",
        closes_at=_utc(body.closes_at),
        resolves_at=_utc(body.resolves_at),
        source_url=body.source_url,
        topic_slug=body.topic_slug,
        resolution_criteria=body.resolution_criteria,
        background_url=body.background_url,
        created_by_user_id=user.id,
    )
    db.add(market)
    db.flush()
    log_from_request(db, request, action="community_forecast_submitted", user_id=user.id,
                     resource="forecast_market", resource_id=str(market.id),
                     details={"question": market.question, "topic_slug": market.topic_slug})
    db.refresh(market)
    return {"id": market.id, "status": market.status, "question": market.question,
            "message": "Your forecast was submitted for review."}


@router.get("/community/mine")
def my_community_forecasts(response: Response, user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    rows = db.query(ForecastMarket).filter_by(
        market_type="community", created_by_user_id=user.id,
    ).order_by(ForecastMarket.created_at.desc()).limit(50).all()
    return {"items": [{"id": row.id, "question": row.question, "status": row.status,
                       "topic_slug": row.topic_slug, "review_reason": row.review_reason,
                       "created_at": row.created_at.isoformat()} for row in rows]}


@router.put("/community/{market_id}/prediction")
def predict_community(market_id: int, body: PredictionWrite, response: Response,
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None or market.market_type != "community" or market.status != "open":
        raise HTTPException(status_code=404, detail="Community forecast not found")
    _save_prediction(market, body.option_key, user, db)
    return _market_payload(market, db, user)


@router.get("/admin/community-submissions")
def community_forecast_review_queue(response: Response,
                                    status: Literal["pending", "approved", "rejected"] = "pending",
                                    admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    stored_status = "open" if status == "approved" else status
    rows = db.query(ForecastMarket).filter_by(
        market_type="community", status=stored_status,
    ).order_by(ForecastMarket.created_at.asc()).limit(100).all()
    return {"items": [{**_market_payload(row, db, admin), "review_reason": row.review_reason,
                       "created_at": row.created_at.isoformat()} for row in rows]}


@router.post("/admin/community-submissions/{market_id}/review")
def review_community_forecast(market_id: int, body: CommunityForecastReview, request: Request,
                              response: Response, admin: User = Depends(require_role("admin")),
                              db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None or market.market_type != "community":
        raise HTTPException(status_code=404, detail="Community forecast submission not found")
    if market.status != "pending":
        raise HTTPException(status_code=409, detail="This forecast has already been reviewed")
    market.status = "open" if body.decision == "approved" else "rejected"
    market.reviewed_by_user_id = admin.id
    market.reviewed_at = datetime.now(timezone.utc)
    market.review_reason = body.reason.strip()
    if market.status == "open":
        publish_forecast_opened(db, market)
    log_from_request(db, request, action=f"community_forecast_{body.decision}", user_id=admin.id,
                     resource="forecast_market", resource_id=str(market.id),
                     details={"reason": market.review_reason, "creator_user_id": market.created_by_user_id})
    db.refresh(market)
    return {"id": market.id, "status": market.status, "question": market.question}


@router.get("/external")
def external_forecasts(response: Response, provider: Literal["polymarket"] = "polymarket",
                       limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
                       issue_slug: str | None = Query(default=None, min_length=1, max_length=100),
                       user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    """Published signals plus privacy-safe WeThePeople participation."""
    _protect_private_forecast_response(response)
    now = datetime.now(timezone.utc)
    query = db.query(ExternalForecastMarket).filter(
        ExternalForecastMarket.provider == provider,
        ExternalForecastMarket.quality_status == "published",
        ExternalForecastMarket.closes_at > now,
    )
    if issue_slug:
        linked_market_ids = [
            market_id for market_id, in db.query(ForecastMarket.id).join(
                IssueBill, IssueBill.bill_id == ForecastMarket.subject_id
            ).filter(
                ForecastMarket.market_type == "bill",
                IssueBill.issue_slug == issue_slug,
            ).all()
        ]
        issue_matches = []
        if linked_market_ids:
            issue_matches.append(ExternalForecastMarket.matched_market_id.in_(linked_market_ids))
        for term in ISSUE_TERMS.get(issue_slug, ()):
            pattern = f"%{term}%"
            issue_matches.extend((
                ExternalForecastMarket.question.ilike(pattern),
                ExternalForecastMarket.description.ilike(pattern),
            ))
        query = query.filter(or_(*issue_matches)) if issue_matches else query.filter(False)
    total = query.count()
    rows = query.order_by(ExternalForecastMarket.quality_score.desc(), ExternalForecastMarket.last_observed_at.desc()).offset(offset).limit(limit).all()
    return {"provider": provider, "total": total, "limit": limit, "offset": offset,
            "items": [_external_market_payload(row, db, user) for row in rows]}


@router.get("/external/{external_market_id}")
def external_forecast(external_market_id: int, response: Response, user: User | None = Depends(get_optional_user),
                      db: Session = Depends(get_db)):
    """Load a published question and the viewer's private choice, including after close."""
    _protect_private_forecast_response(response)
    market = db.get(ExternalForecastMarket, external_market_id)
    if market is None or market.quality_status != "published":
        raise HTTPException(status_code=404, detail="External forecast not found")
    return _external_market_payload(market, db, user)


@router.put("/external/{external_market_id}")
def predict_external(external_market_id: int, body: PredictionWrite, response: Response,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _reject_synthetic_user(user)
    market = db.get(ExternalForecastMarket, external_market_id)
    if market is None or market.quality_status != "published":
        raise HTTPException(status_code=404, detail="External forecast not found")
    if _utc(market.closes_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="This forecast is closed")
    choice = body.option_key.strip().lower()
    if choice not in {_external_option_key(label) for label in market.outcomes_json}:
        raise HTTPException(status_code=422, detail="Choose one of the published forecast options")
    row = db.query(ExternalForecastPrediction).filter_by(external_market_id=market.id, user_id=user.id).first()
    if row is None:
        db.add(ExternalForecastPrediction(external_market_id=market.id, user_id=user.id, option_key=choice))
    else:
        row.option_key = choice
    db.commit()
    return _external_market_payload(market, db, user)


@router.get("/bills/{bill_id}")
def bill_forecast(bill_id: str, response: Response, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.query(ForecastMarket).filter_by(market_type="bill", subject_id=bill_id).first()
    if market is None:
        raise HTTPException(status_code=404, detail="No forecast has been opened for this bill")
    return _market_payload(market, db, user)


@router.put("/bills/{bill_id}")
def predict_bill(bill_id: str, body: PredictionWrite, response: Response,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _reject_synthetic_user(user)
    bill = db.get(Bill, bill_id)
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")
    market = _bill_market(bill, db)
    _save_prediction(market, body.option_key, user, db)
    return _market_payload(market, db, user)


@router.put("/elections")
def predict_election(body: ElectionPredictionWrite, response: Response,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _reject_synthetic_user(user)
    contest, subject_id = _election_market_identity(body.contest_token)
    options = contest.get("options") or []
    market = db.query(ForecastMarket).filter_by(market_type="election", subject_id=subject_id).first()
    if market is None:
        market = ForecastMarket(
            market_type="election", subject_id=subject_id,
            question=f"Who will win {contest.get('office')}" + (f" · {contest.get('district')}?" if contest.get("district") else "?"),
            options_json=options, closes_at=datetime.fromisoformat(str(contest["closes_at"]).replace("Z", "+00:00")),
            source_url=str(contest["source_url"]),
        )
        db.add(market)
        try:
            db.flush()
            publish_forecast_opened(db, market)
            db.commit()
        except IntegrityError:
            db.rollback()
            market = db.query(ForecastMarket).filter_by(market_type="election", subject_id=subject_id).one()
        db.refresh(market)
    _save_prediction(market, body.option_key, user, db)
    return _market_payload(market, db, user)


@router.post("/elections/market")
def election_forecast(body: ElectionMarketLookup, response: Response,
                      user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _, subject_id = _election_market_identity(body.contest_token)
    market = db.query(ForecastMarket).filter_by(market_type="election", subject_id=subject_id).first()
    if market is None:
        raise HTTPException(status_code=404, detail="No forecast has been opened for this contest")
    return _market_payload(market, db, user)


@router.post("/admin/{market_id}/resolution-proposals", status_code=201)
@router.patch("/admin/{market_id}", status_code=201)
def propose_resolution(market_id: int, body: ResolutionWrite, request: Request,
                   response: Response, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None:
        raise HTTPException(status_code=404, detail="Forecast not found")
    if market.status in {"resolved", "void"}:
        raise HTTPException(status_code=409, detail="A final forecast resolution cannot be replaced")
    options = {str(option["key"]) for option in market.options_json}
    if body.status == "resolved" and body.resolved_option not in options:
        raise HTTPException(status_code=422, detail="Resolution must match a published option")
    if not _approved_resolution_source(market, body.source_url):
        raise HTTPException(status_code=422, detail="Resolution source must be an approved authoritative publisher")
    pending = db.query(ForecastResolutionProposal).filter_by(market_id=market.id, review_status="pending").first()
    if pending:
        raise HTTPException(status_code=409, detail="This forecast already has a pending resolution proposal")
    proposal = ForecastResolutionProposal(
        market_id=market.id, proposed_status=body.status,
        proposed_option=body.resolved_option if body.status == "resolved" else None,
        source_url=body.source_url, reason=body.reason, proposed_by_user_id=admin.id,
    )
    db.add(proposal)
    log_from_request(db, request, action="forecast_resolution_proposed", user_id=admin.id,
                     resource="forecast_market", resource_id=str(market.id),
                     details={"status": body.status, "option": body.resolved_option, "source_url": body.source_url, "reason": body.reason})
    db.commit()
    db.refresh(proposal)
    return {"id": proposal.id, "market_id": market.id, "review_status": "pending",
            "message": "A different administrator must approve this proposal before it takes effect."}


@router.post("/admin/{market_id}/correction-proposals", status_code=201)
def propose_correction(market_id: int, body: ResolutionWrite, request: Request, response: Response,
                       admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None:
        raise HTTPException(status_code=404, detail="Forecast not found")
    if market.status not in {"resolved", "void"}:
        raise HTTPException(status_code=409, detail="Only a finalized forecast can receive a correction")
    options = {str(option["key"]) for option in market.options_json}
    if body.status == "resolved" and body.resolved_option not in options:
        raise HTTPException(status_code=422, detail="Correction must match a published option")
    if not _approved_resolution_source(market, body.source_url):
        raise HTTPException(status_code=422, detail="Correction source must be an approved authoritative publisher")
    if db.query(ForecastResolutionProposal).filter_by(market_id=market.id, review_status="pending").first():
        raise HTTPException(status_code=409, detail="This forecast already has a pending proposal")
    proposal = ForecastResolutionProposal(
        market_id=market.id, proposal_type="correction", proposed_status=body.status,
        proposed_option=body.resolved_option if body.status == "resolved" else None,
        source_url=body.source_url, reason=body.reason, proposed_by_user_id=admin.id,
    )
    db.add(proposal)
    log_from_request(db, request, action="forecast_correction_proposed", user_id=admin.id,
                     resource="forecast_market", resource_id=str(market.id),
                     details={"status": body.status, "option": body.resolved_option, "source_url": body.source_url})
    db.commit(); db.refresh(proposal)
    return {"id": proposal.id, "market_id": market.id, "proposal_type": "correction", "review_status": "pending"}


@router.post("/admin/resolution-proposals/{proposal_id}/review")
def review_resolution(proposal_id: int, body: ResolutionReview, request: Request, response: Response,
                      admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    proposal = db.get(ForecastResolutionProposal, proposal_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Resolution proposal not found")
    if proposal.review_status != "pending":
        raise HTTPException(status_code=409, detail="This proposal has already been reviewed")
    if proposal.proposed_by_user_id == admin.id:
        raise HTTPException(status_code=403, detail="A different administrator must review this proposal")
    market = db.get(ForecastMarket, proposal.market_id)
    if market is None:
        raise HTTPException(status_code=409, detail="Forecast no longer exists")
    if proposal.proposal_type == "resolution" and market.status in {"resolved", "void"}:
        raise HTTPException(status_code=409, detail="Forecast is no longer eligible for initial resolution")
    if proposal.proposal_type == "correction" and market.status not in {"resolved", "void"}:
        raise HTTPException(status_code=409, detail="Forecast is not eligible for correction")
    proposal.review_status = body.decision
    proposal.reviewed_by_user_id = admin.id
    proposal.reviewed_at = datetime.now(timezone.utc)
    proposal.review_reason = body.reason
    if body.decision == "approved":
        rows = db.query(ForecastPrediction.option_key).filter_by(market_id=market.id).all()
        counts = {str(o["key"]): 0 for o in market.options_json}
        for (choice,) in rows:
            if choice in counts:
                counts[choice] += 1
        total = sum(counts.values())
        sequence = db.query(ForecastResolutionReceipt).filter_by(market_id=market.id).count() + 1
        receipt = ForecastResolutionReceipt(
            market_id=market.id, proposal_id=proposal.id, sequence=sequence,
            status=proposal.proposed_status, resolved_option=proposal.proposed_option,
            source_url=proposal.source_url, reason=proposal.reason,
            aggregate_snapshot_json={"total": total, "counts": counts} if total >= MIN_PUBLIC_RESPONSES else None,
        )
        db.add(receipt)
        market.status = proposal.proposed_status
        market.resolved_option = proposal.proposed_option if proposal.proposed_status == "resolved" else None
        market.resolution_source_url = proposal.source_url
        market.resolution_reason = proposal.reason
        market.resolved_by_user_id = admin.id
        market.resolved_at = proposal.reviewed_at
        publish_forecast_resolved(db, market)
    log_from_request(db, request, action=f"forecast_resolution_{body.decision}", user_id=admin.id,
                     resource="forecast_resolution_proposal", resource_id=str(proposal.id),
                     details={"review_reason": body.reason})
    db.commit()
    return {"id": proposal.id, "review_status": proposal.review_status,
            "market": _market_payload(market, db, admin)}


@router.post("/{market_id}/appeals", status_code=201)
def submit_resolution_appeal(market_id: int, body: AppealWrite, request: Request, response: Response,
                             user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    _reject_synthetic_user(user)
    market = db.get(ForecastMarket, market_id)
    if market is None or market.status not in {"resolved", "void"}:
        raise HTTPException(status_code=409, detail="Only a finalized forecast can be appealed")
    appeal = ForecastResolutionAppeal(
        market_id=market.id, reporter_user_id=user.id,
        source_url=body.source_url, reason=body.reason,
    )
    db.add(appeal)
    log_from_request(db, request, action="forecast_resolution_appealed", user_id=user.id,
                     resource="forecast_market", resource_id=str(market.id), details={"appeal_id": None})
    db.commit(); db.refresh(appeal)
    return {"id": appeal.id, "status": "pending", "visibility": "private_until_reviewed"}


@router.post("/admin/appeals/{appeal_id}/review")
def review_appeal(appeal_id: int, body: AppealReview, request: Request, response: Response,
                  admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    appeal = db.get(ForecastResolutionAppeal, appeal_id)
    if appeal is None:
        raise HTTPException(status_code=404, detail="Appeal not found")
    if appeal.status != "pending":
        raise HTTPException(status_code=409, detail="Appeal has already been reviewed")
    appeal.status = body.decision; appeal.decision_reason = body.reason
    appeal.reviewed_by_user_id = admin.id; appeal.reviewed_at = datetime.now(timezone.utc)
    log_from_request(db, request, action=f"forecast_appeal_{body.decision}", user_id=admin.id,
                     resource="forecast_resolution_appeal", resource_id=str(appeal.id), details={"reason": body.reason})
    db.commit()
    return {"id": appeal.id, "status": appeal.status,
            "next_step": "Submit a two-person correction proposal" if appeal.status == "accepted" else None}


@router.get("/{market_id}/receipts")
def public_resolution_receipts(market_id: int, response: Response, db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    market = db.get(ForecastMarket, market_id)
    if market is None:
        raise HTTPException(status_code=404, detail="Forecast not found")
    receipts = db.query(ForecastResolutionReceipt).filter_by(market_id=market_id).order_by(ForecastResolutionReceipt.sequence).all()
    return {"market_id": market_id, "question": market.question, "options": market.options_json,
            "closes_at": market.closes_at.isoformat(), "receipts": [{
                "sequence": r.sequence, "status": r.status, "resolved_option": r.resolved_option,
                "source_url": r.source_url, "reason": r.reason, "aggregate": r.aggregate_snapshot_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "supersedes_sequence": r.sequence - 1 if r.sequence > 1 else None,
            } for r in receipts]}


@router.post("/admin/reviewed-promises", status_code=201)
def submit_reviewed_promise(body: ReviewedPromiseWrite, request: Request, response: Response,
                            admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    if _utc(body.deadline) <= _utc(body.promise_date):
        raise HTTPException(status_code=422, detail="Promise deadline must be after the documented promise date")
    item = ReviewedCivicPromise(
        **body.model_dump(), review_status="pending", submitted_by_user_id=admin.id,
    )
    db.add(item)
    log_from_request(db, request, action="reviewed_promise_submitted", user_id=admin.id,
                     resource="reviewed_civic_promise", details={"person_id": body.person_id})
    db.commit(); db.refresh(item)
    return {"id": item.id, "review_status": item.review_status,
            "message": "A different administrator must review this record."}


@router.post("/admin/reviewed-promises/{promise_id}/review")
def review_civic_promise(promise_id: int, body: ReviewedPromiseDecision, request: Request, response: Response,
                         admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    item = db.get(ReviewedCivicPromise, promise_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Reviewed promise record not found")
    if item.review_status != "pending":
        raise HTTPException(status_code=409, detail="Promise record has already been reviewed")
    if item.submitted_by_user_id == admin.id:
        raise HTTPException(status_code=403, detail="A different administrator must review this promise")
    item.review_status = body.decision; item.reviewed_by_user_id = admin.id
    item.reviewed_at = datetime.now(timezone.utc)
    log_from_request(db, request, action=f"reviewed_promise_{body.decision}", user_id=admin.id,
                     resource="reviewed_civic_promise", resource_id=str(item.id), details={"reason": body.reason})
    db.commit()
    return {"id": item.id, "review_status": item.review_status,
            "forecast_feature_enabled": promise_forecasts_enabled()}


@router.get("/reviewed-promises")
def list_approved_reviewed_promises(response: Response, limit: int = Query(default=50, ge=1, le=100),
                                    db: Session = Depends(get_db)):
    _protect_private_forecast_response(response)
    items = db.query(ReviewedCivicPromise).filter_by(review_status="approved").order_by(
        ReviewedCivicPromise.deadline.asc()).limit(limit).all()
    return {"forecast_feature_enabled": promise_forecasts_enabled(), "items": [{
        "id": p.id, "person_id": p.person_id, "person_name": p.person_name, "office": p.office,
        "exact_quote": p.exact_quote, "source_url": p.source_url,
        "promise_date": p.promise_date.isoformat(), "jurisdiction": p.jurisdiction,
        "government_level": p.government_level, "deadline": p.deadline.isoformat(),
        "measurable_criteria": p.measurable_criteria, "evidence_plan": p.evidence_plan,
        "template_version": p.template_version,
    } for p in items]}


