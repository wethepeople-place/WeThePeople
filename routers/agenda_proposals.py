"""User-submitted Community-added agenda proposals."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.auth_models import User
from models.civic_models import AgendaProposal, AgendaProposalSupport
from models.database import get_db
from models.social_models import DiscussionAttachment, DiscussionPost
from services.jwt_auth import get_current_user, get_optional_user


router = APIRouter(prefix="/agenda-proposals", tags=["agenda-proposals"])


class AgendaProposalCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    summary: str = Field(min_length=20, max_length=1000)
    source_post_id: int = Field(gt=0)

    @field_validator("title", "summary")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return " ".join(value.split())


class AgendaProposalSupportUpdate(BaseModel):
    active: bool = True


def _slugify(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value[:120] or "community-agenda"


def _serialize(
    proposal: AgendaProposal,
    db: Session,
    viewer: User | None = None,
    *,
    existing: bool = False,
) -> dict:
    author = db.get(User, proposal.author_id)
    source_post = db.get(DiscussionPost, proposal.source_post_id) if proposal.source_post_id else None
    viewer_supports = False
    if viewer is not None:
        viewer_supports = (
            db.query(AgendaProposalSupport)
            .filter_by(proposal_id=proposal.id, user_id=viewer.id)
            .first()
            is not None
        )
    return {
        "id": proposal.id,
        "slug": proposal.slug,
        "title": proposal.title,
        "summary": proposal.summary,
        "status": proposal.status,
        "support_count": proposal.support_count,
        "viewer_supports": viewer_supports,
        "author": {
            "id": author.id if author else None,
            "display_name": (author.display_name if author and author.display_name else "Community member"),
        },
        "source_post": (
            {
                "id": source_post.id,
                "body": source_post.body,
                "created_at": source_post.created_at.isoformat(),
            }
            if source_post is not None
            else None
        ),
        "approved_issue_slug": proposal.approved_issue_slug,
        "duplicate_of_id": proposal.duplicate_of_id,
        "review_note": proposal.review_note,
        "created_at": proposal.created_at.isoformat(),
        "updated_at": proposal.updated_at.isoformat(),
        "existing": existing,
    }


@router.get("")
def list_agenda_proposals(
    proposal_status: Literal["proposed", "approved", "merged", "rejected", "all"] = Query(
        default="proposed",
        alias="status",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    viewer: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    query = db.query(AgendaProposal)
    if proposal_status != "all":
        query = query.filter(AgendaProposal.status == proposal_status)
    total = query.count()
    rows = (
        query.order_by(
            AgendaProposal.support_count.desc(),
            AgendaProposal.created_at.desc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_serialize(item, db, viewer) for item in rows],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_agenda_proposal(
    body: AgendaProposalCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = db.get(DiscussionPost, body.source_post_id)
    if post is None or post.author_id != user.id:
        raise HTTPException(status_code=404, detail="Source post not found")

    uncategorized = (
        db.query(DiscussionAttachment)
        .filter_by(post_id=post.id, issue_slug="uncategorized")
        .first()
    )
    if uncategorized is None:
        raise HTTPException(
            status_code=422,
            detail="A new agenda proposal must begin from a New / Uncategorized post",
        )

    existing_for_post = (
        db.query(AgendaProposal)
        .filter_by(source_post_id=post.id)
        .first()
    )
    if existing_for_post is not None:
        return _serialize(existing_for_post, db, user, existing=True)

    slug = _slugify(body.title)
    existing = (
        db.query(AgendaProposal)
        .filter(
            (func.lower(AgendaProposal.title) == body.title.lower())
            | (AgendaProposal.slug == slug)
        )
        .order_by(AgendaProposal.created_at.desc())
        .first()
    )
    if existing is not None and existing.status != "rejected":
        return _serialize(existing, db, user, existing=True)

    base_slug = slug
    suffix = 2
    while db.query(AgendaProposal.id).filter_by(slug=slug).first() is not None:
        suffix_text = f"-{suffix}"
        slug = f"{base_slug[:120 - len(suffix_text)]}{suffix_text}"
        suffix += 1

    proposal = AgendaProposal(
        slug=slug,
        author_id=user.id,
        source_post_id=post.id,
        title=body.title,
        summary=body.summary,
        status="proposed",
        support_count=1,
    )
    db.add(proposal)
    db.flush()
    db.add(AgendaProposalSupport(proposal_id=proposal.id, user_id=user.id))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This agenda proposal already exists") from exc
    db.refresh(proposal)
    return _serialize(proposal, db, user)


@router.get("/{slug}")
def get_agenda_proposal(
    slug: str,
    viewer: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    proposal = db.query(AgendaProposal).filter_by(slug=slug).first()
    if proposal is None:
        raise HTTPException(status_code=404, detail="Agenda proposal not found")
    return _serialize(proposal, db, viewer)


@router.put("/{slug}/support")
def update_agenda_proposal_support(
    slug: str,
    body: AgendaProposalSupportUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    proposal = db.query(AgendaProposal).filter_by(slug=slug).first()
    if proposal is None:
        raise HTTPException(status_code=404, detail="Agenda proposal not found")
    if proposal.status != "proposed":
        raise HTTPException(status_code=409, detail="This proposal is no longer open for support")

    support = (
        db.query(AgendaProposalSupport)
        .filter_by(proposal_id=proposal.id, user_id=user.id)
        .first()
    )
    if body.active and support is None:
        db.add(AgendaProposalSupport(proposal_id=proposal.id, user_id=user.id))
    elif not body.active and support is not None:
        db.delete(support)
    db.flush()

    proposal.support_count = (
        db.query(func.count(AgendaProposalSupport.id))
        .filter_by(proposal_id=proposal.id)
        .scalar()
        or 0
    )
    db.commit()
    db.refresh(proposal)
    return _serialize(proposal, db, user)
