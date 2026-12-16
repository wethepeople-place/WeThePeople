"""Shared agenda-proposal creation used by posts and moderated video uploads."""

from __future__ import annotations

import re
import unicodedata

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.civic_models import AgendaProposal, AgendaProposalSupport


def slugify_agenda_title(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value[:120] or "community-agenda"


def create_agenda_proposal_record(
    db: Session,
    *,
    author_id: int,
    source_post_id: int,
    title: str,
    summary: str,
) -> tuple[AgendaProposal, bool]:
    """Create one proposal for a post, returning ``(proposal, already_existed)``."""

    existing_for_post = (
        db.query(AgendaProposal).filter_by(source_post_id=source_post_id).first()
    )
    if existing_for_post is not None:
        return existing_for_post, True

    slug = slugify_agenda_title(title)
    existing = (
        db.query(AgendaProposal)
        .filter(
            (func.lower(AgendaProposal.title) == title.lower())
            | (AgendaProposal.slug == slug)
        )
        .order_by(AgendaProposal.created_at.desc())
        .first()
    )
    if existing is not None and existing.status != "rejected":
        return existing, True

    base_slug = slug
    suffix = 2
    while db.query(AgendaProposal.id).filter_by(slug=slug).first() is not None:
        suffix_text = f"-{suffix}"
        slug = f"{base_slug[:120 - len(suffix_text)]}{suffix_text}"
        suffix += 1

    proposal = AgendaProposal(
        slug=slug,
        author_id=author_id,
        source_post_id=source_post_id,
        title=title,
        summary=summary,
        status="proposed",
        support_count=1,
    )
    db.add(proposal)
    db.flush()
    db.add(AgendaProposalSupport(proposal_id=proposal.id, user_id=author_id))
    return proposal, False

