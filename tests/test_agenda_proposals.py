from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.auth_models import User
from models.civic_models import AgendaProposal
from models.database import Base
from models.issue_models import Issue
from models.social_models import DiscussionAttachment, DiscussionPost
from routers.agenda_proposals import (
    AgendaProposalCreate,
    AgendaProposalReview,
    AgendaProposalSupportUpdate,
    agenda_proposal_review_queue,
    create_agenda_proposal,
    review_agenda_proposal,
    update_agenda_proposal_support,
)
from routers.issues import _approved_community_topics


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_user_can_propose_and_others_can_support_a_new_agenda():
    db = _session()
    author = User(
        email="author@example.com",
        hashed_password="hash",
        display_name="Agenda Author",
    )
    supporter = User(
        email="supporter@example.com",
        hashed_password="hash",
        display_name="Agenda Supporter",
    )
    db.add_all([author, supporter, Issue(
        slug="uncategorized",
        title="New / Uncategorized",
        summary="New community topics.",
    )])
    db.flush()

    post = DiscussionPost(
        author_id=author.id,
        author_label=author.display_name,
        body="Schools need a dedicated public discussion about artificial intelligence.",
        moderation_status="published",
    )
    post.attachments.append(DiscussionAttachment(
        attachment_type="issue",
        issue_slug="uncategorized",
        label="New / Uncategorized",
    ))
    db.add(post)
    db.commit()

    created = create_agenda_proposal(
        AgendaProposalCreate(
            title="Artificial Intelligence in Schools",
            summary="How schools should use, teach, disclose, and regulate artificial intelligence.",
            source_post_id=post.id,
        ),
        user=author,
        db=db,
    )

    assert created["slug"] == "artificial-intelligence-in-schools"
    assert created["support_count"] == 1
    assert created["viewer_supports"] is True
    assert created["source_post"]["id"] == post.id

    supported = update_agenda_proposal_support(
        created["slug"],
        AgendaProposalSupportUpdate(active=True),
        user=supporter,
        db=db,
    )
    assert supported["support_count"] == 2
    assert supported["viewer_supports"] is True

    duplicate = create_agenda_proposal(
        AgendaProposalCreate(
            title="Artificial Intelligence in Schools",
            summary="A duplicate proposal should reopen the existing public proposal page.",
            source_post_id=post.id,
        ),
        user=author,
        db=db,
    )
    assert duplicate["id"] == created["id"]
    assert duplicate["existing"] is True


def test_approved_proposals_become_dynamic_community_agendas():
    db = _session()
    user = User(email="reviewed@example.com", hashed_password="hash")
    issue = Issue(
        slug="ai-in-schools",
        title="AI in Schools",
        summary="Public policy for artificial intelligence in education.",
    )
    db.add_all([user, issue])
    db.flush()
    db.add(AgendaProposal(
        slug="ai-in-schools",
        author_id=user.id,
        title=issue.title,
        summary=issue.summary,
        status="approved",
        approved_issue_slug=issue.slug,
        support_count=12,
    ))
    db.commit()

    assert _approved_community_topics(db) == [{
        "slug": "ai-in-schools",
        "title": "AI in Schools",
        "summary": "Public policy for artificial intelligence in education.",
    }]


def test_admin_can_approve_proposal_and_move_source_post_to_new_agenda():
    db = _session()
    admin = User(email="admin@example.com", hashed_password="hash", role="admin")
    author = User(email="food@example.com", hashed_password="hash", display_name="Food Member")
    db.add_all([
        admin,
        author,
        Issue(slug="uncategorized", title="New / Uncategorized", summary="Intake"),
    ])
    db.flush()
    post = DiscussionPost(
        author_id=author.id,
        author_label=author.display_name,
        body="Food standards deserve a dedicated agenda.",
        moderation_status="published",
    )
    post.attachments.append(DiscussionAttachment(
        attachment_type="issue",
        issue_slug="uncategorized",
        label="New / Uncategorized",
    ))
    db.add(post)
    db.flush()
    proposal = AgendaProposal(
        slug="food-quality",
        author_id=author.id,
        source_post_id=post.id,
        title="Food Quality",
        summary="Food safety, nutrition, labeling, and production standards.",
        status="proposed",
        support_count=4,
    )
    db.add(proposal)
    db.commit()

    result = review_agenda_proposal(
        proposal.slug,
        AgendaProposalReview(
            decision="approved",
            review_note="Distinct public policy topic with clear civic scope.",
        ),
        admin=admin,
        db=db,
    )

    assert result["status"] == "approved"
    assert result["approved_issue_slug"] == "food-quality"
    assert result["reviewed_by_user_id"] == admin.id
    assert result["reviewed_at"] is not None
    assert db.get(Issue, "food-quality").title == "Food Quality"
    attachment = db.query(DiscussionAttachment).filter_by(post_id=post.id).one()
    assert attachment.issue_slug == "food-quality"
    assert attachment.label == "Food Quality"
    queue = agenda_proposal_review_queue(admin=admin, db=db)
    assert queue["items"] == []


def test_admin_can_merge_or_reject_proposals_with_audit_notes():
    db = _session()
    admin = User(email="reviewer@example.com", hashed_password="hash", role="admin")
    author = User(email="member@example.com", hashed_password="hash")
    db.add_all([
        admin,
        author,
        Issue(slug="uncategorized", title="New / Uncategorized", summary="Intake"),
        Issue(slug="food-and-agriculture", title="Food & Agriculture", summary="Existing agenda"),
    ])
    db.flush()
    merged_post = DiscussionPost(author_id=author.id, author_label="Member", body="Merge me", moderation_status="published")
    merged_post.attachments.append(DiscussionAttachment(
        attachment_type="issue", issue_slug="uncategorized", label="New / Uncategorized"
    ))
    rejected_post = DiscussionPost(author_id=author.id, author_label="Member", body="Reject me", moderation_status="published")
    rejected_post.attachments.append(DiscussionAttachment(
        attachment_type="issue", issue_slug="uncategorized", label="New / Uncategorized"
    ))
    db.add_all([merged_post, rejected_post])
    db.flush()
    merged = AgendaProposal(
        slug="better-food",
        author_id=author.id,
        source_post_id=merged_post.id,
        title="Better Food",
        summary="A proposal that overlaps the existing food and agriculture agenda.",
        status="proposed",
    )
    rejected = AgendaProposal(
        slug="not-civic",
        author_id=author.id,
        source_post_id=rejected_post.id,
        title="Not Civic",
        summary="A proposal without a distinct government or public policy dimension.",
        status="proposed",
    )
    db.add_all([merged, rejected])
    db.commit()

    merged_result = review_agenda_proposal(
        merged.slug,
        AgendaProposalReview(
            decision="merged",
            target_issue_slug="food-and-agriculture",
            review_note="Covered by the existing Food & Agriculture agenda.",
        ),
        admin=admin,
        db=db,
    )
    rejected_result = review_agenda_proposal(
        rejected.slug,
        AgendaProposalReview(
            decision="rejected",
            review_note="No identifiable civic or public policy scope.",
        ),
        admin=admin,
        db=db,
    )

    assert merged_result["status"] == "merged"
    assert merged_result["approved_issue_slug"] == "food-and-agriculture"
    assert db.query(DiscussionAttachment).filter_by(post_id=merged_post.id).one().issue_slug == "food-and-agriculture"
    assert rejected_result["status"] == "rejected"
    assert rejected_result["approved_issue_slug"] is None
    assert db.query(DiscussionAttachment).filter_by(post_id=rejected_post.id).one().issue_slug == "uncategorized"
