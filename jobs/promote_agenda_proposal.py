"""Promote a reviewed agenda proposal into a permanent Community-added agenda."""

from __future__ import annotations

import argparse

from models.civic_models import AgendaProposal
from models.database import SessionLocal
from models.issue_models import Issue
from models.social_models import DiscussionAttachment


def promote(proposal_id: int, review_note: str | None = None) -> str:
    db = SessionLocal()
    try:
        proposal = db.get(AgendaProposal, proposal_id)
        if proposal is None:
            raise ValueError(f"Agenda proposal {proposal_id} was not found")
        if proposal.status == "approved" and proposal.approved_issue_slug:
            return proposal.approved_issue_slug
        if proposal.status in {"merged", "rejected"}:
            raise ValueError(f"Agenda proposal {proposal_id} is {proposal.status}")

        issue = db.get(Issue, proposal.slug)
        if issue is None:
            issue = Issue(
                slug=proposal.slug,
                title=proposal.title,
                summary=proposal.summary,
            )
            db.add(issue)
            db.flush()
        elif issue.title != proposal.title:
            raise ValueError(
                f"Issue slug {proposal.slug!r} is already used by {issue.title!r}"
            )

        if proposal.source_post_id:
            attachment = (
                db.query(DiscussionAttachment)
                .filter_by(
                    post_id=proposal.source_post_id,
                    issue_slug="uncategorized",
                )
                .first()
            )
            if attachment is not None:
                attachment.issue_slug = issue.slug
                attachment.label = issue.title

        proposal.status = "approved"
        proposal.approved_issue_slug = issue.slug
        proposal.review_note = review_note or proposal.review_note
        db.commit()
        return issue.slug
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Promote a reviewed community agenda proposal"
    )
    parser.add_argument("--proposal-id", required=True, type=int)
    parser.add_argument("--review-note")
    args = parser.parse_args()
    slug = promote(args.proposal_id, args.review_note)
    print(f"Agenda proposal {args.proposal_id} promoted to /issues/{slug}")


if __name__ == "__main__":
    main()
