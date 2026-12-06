from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.auth_models import User
from models.civic_models import AgendaProposal
from models.database import Base
from models.issue_models import Issue
from models.social_models import DiscussionAttachment, DiscussionPost
from routers.agenda_proposals import (
    AgendaProposalCreate,
    AgendaProposalSupportUpdate,
    create_agenda_proposal,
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
