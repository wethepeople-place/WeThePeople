"""Authenticated feed impression sync used by the main mixed feed."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.auth_models import User
from models.database import get_db
from models.feed_models import FeedImpression
from services.jwt_auth import get_current_user


router = APIRouter(prefix="/feed/impressions", tags=["feed"])


class FeedImpressionInput(BaseModel):
    item_key: str = Field(min_length=3, max_length=200)
    visible_ms: int = Field(default=0, ge=0, le=3_600_000)

    @field_validator("item_key")
    @classmethod
    def validate_item_key(cls, value: str) -> str:
        value = value.strip()
        prefix, separator, identifier = value.partition(":")
        if separator != ":" or prefix not in {"post", "video", "government"} or not identifier:
            raise ValueError("item_key must identify a post, video, or government event")
        return value


class FeedImpressionBatch(BaseModel):
    items: list[FeedImpressionInput] = Field(min_length=1, max_length=100)


class FeedImpressionItem(BaseModel):
    item_key: str
    last_seen_at: datetime
    view_count: int


class FeedImpressionList(BaseModel):
    items: list[FeedImpressionItem]


class FeedImpressionWriteResult(BaseModel):
    accepted: int


@router.get("", response_model=FeedImpressionList)
def list_feed_impressions(
    limit: int = Query(default=1500, ge=1, le=1500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedImpressionList:
    rows = (
        db.query(FeedImpression)
        .filter(FeedImpression.user_id == current_user.id)
        .order_by(FeedImpression.last_seen_at.desc(), FeedImpression.id.desc())
        .limit(limit)
        .all()
    )
    return FeedImpressionList(items=[
        FeedImpressionItem(
            item_key=row.item_key,
            last_seen_at=row.last_seen_at,
            view_count=row.view_count,
        )
        for row in rows
    ])


@router.post("", response_model=FeedImpressionWriteResult)
def record_feed_impressions(
    payload: FeedImpressionBatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedImpressionWriteResult:
    # Collapse duplicate keys in one browser flush so view_count represents
    # impressions, not duplicate observer callbacks.
    visible_by_key: dict[str, int] = {}
    for item in payload.items:
        visible_by_key[item.item_key] = max(visible_by_key.get(item.item_key, 0), item.visible_ms)

    keys = list(visible_by_key)
    existing = {
        row.item_key: row
        for row in db.query(FeedImpression).filter(
            FeedImpression.user_id == current_user.id,
            FeedImpression.item_key.in_(keys),
        ).all()
    }
    now = datetime.now(timezone.utc)
    for item_key, visible_ms in visible_by_key.items():
        row = existing.get(item_key)
        if row is None:
            db.add(FeedImpression(
                user_id=current_user.id,
                item_key=item_key,
                first_seen_at=now,
                last_seen_at=now,
                view_count=1,
                visible_ms=visible_ms,
            ))
            continue
        row.last_seen_at = now
        row.view_count += 1
        row.visible_ms += visible_ms
    try:
        db.commit()
    except IntegrityError:
        # Two tabs can report the same first impression together. The unique
        # key protects the table; retry the batch as updates instead of
        # returning a transient 500 to either tab.
        db.rollback()
        for item_key, visible_ms in visible_by_key.items():
            row = db.query(FeedImpression).filter_by(
                user_id=current_user.id,
                item_key=item_key,
            ).one_or_none()
            if row is None:
                db.add(FeedImpression(
                    user_id=current_user.id,
                    item_key=item_key,
                    first_seen_at=now,
                    last_seen_at=now,
                    view_count=1,
                    visible_ms=visible_ms,
                ))
            else:
                row.last_seen_at = now
                row.view_count += 1
                row.visible_ms += visible_ms
        db.commit()
    return FeedImpressionWriteResult(accepted=len(visible_by_key))


