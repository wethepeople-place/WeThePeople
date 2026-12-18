"""Shared agenda-proposal creation used by posts and moderated video uploads."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.civic_models import AgendaProposal, AgendaProposalSupport
from models.issue_models import Issue
from models.social_models import DiscussionAttachment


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


def _move_source_post(
    db: Session,
    proposal: AgendaProposal,
    *,
    issue_slug: str,
    issue_title: str,
) -> None:
    """Move the proposal's original post out of the intake topic."""

    if not proposal.source_post_id:
        return
    attachment = (
        db.query(DiscussionAttachment)
        .filter_by(post_id=proposal.source_post_id, issue_slug="uncategorized")
        .first()
    )
    if attachment is not None:
        attachment.issue_slug = issue_slug
        attachment.label = issue_title


def approve_agenda_proposal(
    db: Session,
    proposal: AgendaProposal,
    *,
    reviewer_user_id: int,
    review_note: str,
) -> Issue:
    """Promote one pending proposal into a permanent community agenda."""

    if proposal.status == "approved" and proposal.approved_issue_slug:
        issue = db.get(Issue, proposal.approved_issue_slug)
        if issue is not None:
            return issue
    if proposal.status != "proposed":
        raise ValueError(f"Agenda proposal is already {proposal.status}")

    issue = db.get(Issue, proposal.slug)
    if issue is None:
        issue = Issue(slug=proposal.slug, title=proposal.title, summary=proposal.summary)
        db.add(issue)
        db.flush()
    elif issue.title != proposal.title:
        raise ValueError(f"Agenda slug is already used by {issue.title!r}")

    _move_source_post(
        db,
        proposal,
        issue_slug=issue.slug,
        issue_title=issue.title,
    )
    proposal.status = "approved"
    proposal.approved_issue_slug = issue.slug
    proposal.duplicate_of_id = None
    proposal.review_note = review_note
    proposal.reviewed_by_user_id = reviewer_user_id
    proposal.reviewed_at = datetime.now(timezone.utc)
    return issue


def merge_agenda_proposal(
    db: Session,
    proposal: AgendaProposal,
    *,
    target_issue_slug: str,
    reviewer_user_id: int,
    review_note: str,
) -> Issue:
    """Merge a proposal into an existing agenda and recategorize its source post."""

    if proposal.status != "proposed":
        raise ValueError(f"Agenda proposal is already {proposal.status}")
    target = db.get(Issue, target_issue_slug)
    if target is None or target.slug == "uncategorized":
        raise ValueError("The selected destination agenda does not exist")

    matching_proposal = (
        db.query(AgendaProposal)
        .filter(
            AgendaProposal.id != proposal.id,
            AgendaProposal.status == "approved",
            AgendaProposal.approved_issue_slug == target.slug,
        )
        .first()
    )
    _move_source_post(
        db,
        proposal,
        issue_slug=target.slug,
        issue_title=target.title,
    )
    proposal.status = "merged"
    proposal.approved_issue_slug = target.slug
    proposal.duplicate_of_id = matching_proposal.id if matching_proposal else None
    proposal.review_note = review_note
    proposal.reviewed_by_user_id = reviewer_user_id
    proposal.reviewed_at = datetime.now(timezone.utc)
    return target


def reject_agenda_proposal(
    proposal: AgendaProposal,
    *,
    reviewer_user_id: int,
    review_note: str,
) -> None:
    """Close a proposal without changing its original Uncategorized post."""

    if proposal.status != "proposed":
        raise ValueError(f"Agenda proposal is already {proposal.status}")
    proposal.status = "rejected"
    proposal.approved_issue_slug = None
    proposal.duplicate_of_id = None
    proposal.review_note = review_note
    proposal.reviewed_by_user_id = reviewer_user_id
    proposal.reviewed_at = datetime.now(timezone.utc)
