"""
Civic engagement models — accountability tracking, badges, proposals,
bill annotations, and citizen verification.

Inspired by Decidim (accountability tracking) and Consul Democracy
(tiered verification, confidence scoring).
"""

from sqlalchemy import (
    Column, String, Integer, Float, DateTime, Text, ForeignKey,
    UniqueConstraint, CheckConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import math

from models.database import Base


# ── Accountability Tracking ───────────────────────────────────────────
# Decidim-inspired: Promise → Result → Milestone → Progress


class Promise(Base):
    """A campaign promise or public commitment by a politician.

    Tracks the lifecycle from promise → legislative action → outcome.
    """
    __tablename__ = "promises"

    id = Column(Integer, primary_key=True, index=True)
    person_id = Column(String(100), nullable=False, index=True)
    person_name = Column(String(300), nullable=True)

    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    source_url = Column(String(1000), nullable=True)
    promise_date = Column(DateTime, nullable=True)

    # Category: economy, healthcare, immigration, defense, environment, education, etc.
    category = Column(String(100), nullable=True, index=True)

    # Status lifecycle: pending → in_progress → partially_fulfilled → fulfilled → broken → retired
    status = Column(String(50), nullable=False, server_default="pending", index=True)
    retire_reason = Column(String(50), nullable=True)  # duplicated, superseded, irrelevant, withdrawn

    # Progress: 0-100 computed from milestones or set manually
    progress = Column(Integer, nullable=False, server_default="0")

    # Scoring
    confidence_score = Column(Float, nullable=True)  # Wilson score from votes
    hot_score = Column(Float, nullable=True, index=True)  # Temporal decay ranking

    # Linked evidence
    linked_bill_ids = Column(Text, nullable=True)  # JSON array of bill IDs
    linked_action_ids = Column(Text, nullable=True)  # JSON array of action IDs

    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    milestones = relationship("Milestone", back_populates="promise", cascade="all, delete-orphan")
    evidence_reviews = relationship("PromiseEvidenceReview", back_populates="promise", cascade="all, delete-orphan")
    votes = relationship("CivicVote", primaryjoin="and_(CivicVote.target_type=='promise', foreign(CivicVote.target_id)==Promise.id)", viewonly=True)


class PromiseEvidenceReview(Base):
    """Editorial review of a discovered bill or vote against one promise.

    Discovery can be broad, but only approved rows are eligible for the public
    action assessment. Rejected and pending rows remain available for audit.
    """

    __tablename__ = "promise_evidence_reviews"
    __table_args__ = (
        UniqueConstraint("promise_id", "evidence_key", name="uq_promise_evidence_review"),
        CheckConstraint("evidence_type IN ('bill','vote')", name="ck_promise_evidence_type"),
        CheckConstraint("review_status IN ('pending','approved','rejected')", name="ck_promise_evidence_status"),
        CheckConstraint(
            "disposition IS NULL OR disposition IN ('supports','contradicts','related')",
            name="ck_promise_evidence_disposition",
        ),
    )

    id = Column(Integer, primary_key=True)
    promise_id = Column(Integer, ForeignKey("promises.id", ondelete="CASCADE"), nullable=False, index=True)
    person_id = Column(String(100), nullable=False, index=True)
    evidence_type = Column(String(10), nullable=False, index=True)
    evidence_key = Column(String(200), nullable=False)
    bill_id = Column(String(100), nullable=True, index=True)
    vote_id = Column(Integer, nullable=True, index=True)
    review_status = Column(String(20), nullable=False, server_default="pending", index=True)
    disposition = Column(String(20), nullable=True, index=True)
    rationale = Column(Text, nullable=True)
    discovery_score = Column(Float, nullable=True)
    confidence = Column(Float, nullable=True)
    reviewer = Column(String(200), nullable=True)
    source_revision = Column(String(100), nullable=True)
    metadata_json = Column(Text, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    promise = relationship("Promise", back_populates="evidence_reviews")
    community_votes = relationship(
        "PromiseEvidenceCommunityVote",
        back_populates="review",
        cascade="all, delete-orphan",
    )


class PromiseEvidenceCommunityVote(Base):
    """One user's judgment of pending promise evidence.

    Community judgments are advisory. They never change the editorial review
    row or the official promise verdict directly.
    """

    __tablename__ = "promise_evidence_community_votes"
    __table_args__ = (
        UniqueConstraint("review_id", "user_id", name="uq_promise_evidence_community_voter"),
        CheckConstraint(
            "choice IN ('supports','contradicts','related','irrelevant')",
            name="ck_promise_evidence_community_choice",
        ),
    )

    id = Column(Integer, primary_key=True)
    review_id = Column(
        Integer,
        ForeignKey("promise_evidence_reviews.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    choice = Column(String(20), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    review = relationship("PromiseEvidenceReview", back_populates="community_votes")


class Milestone(Base):
    """A trackable checkpoint in fulfilling a promise."""
    __tablename__ = "milestones"

    id = Column(Integer, primary_key=True, index=True)
    promise_id = Column(Integer, ForeignKey("promises.id"), nullable=False, index=True)

    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    evidence_url = Column(String(1000), nullable=True)

    # Status: pending, achieved, missed
    status = Column(String(50), nullable=False, server_default="pending")
    achieved_date = Column(DateTime, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    promise = relationship("Promise", back_populates="milestones")


# ── Civic Voting (for proposals, promises, annotations) ──────────────


class CivicVote(Base):
    """User up/down vote on any civic content (promises, proposals, annotations)."""
    __tablename__ = "civic_votes"

    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_id", name="uq_civic_vote"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    target_type = Column(String(50), nullable=False, index=True)  # promise, proposal, annotation
    target_id = Column(Integer, nullable=False, index=True)
    value = Column(Integer, nullable=False)  # +1 or -1
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ── Citizen Proposals ─────────────────────────────────────────────────


class Proposal(Base):
    """Citizen-submitted proposal for policy discussion and voting.

    Lifecycle: draft → published → closed → retired
    """
    __tablename__ = "proposals"

    id = Column(Integer, primary_key=True, index=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    issue_slug = Column(String(100), ForeignKey("issues.slug", ondelete="RESTRICT"), nullable=True, index=True)
    title = Column(String(500), nullable=False)
    summary = Column(String(1000), nullable=True)
    body = Column(Text, nullable=False)

    category = Column(String(100), nullable=True, index=True)
    sector = Column(String(50), nullable=True, index=True)

    # Lifecycle
    status = Column(String(50), nullable=False, server_default="draft", index=True)
    retire_reason = Column(String(50), nullable=True)  # duplicated, started, unfeasible, done
    moderation_reason = Column(String(1000), nullable=True)
    duplicate_of_id = Column(Integer, ForeignKey("proposals.id", ondelete="RESTRICT"), nullable=True)
    latest_revision_number = Column(Integer, nullable=False, server_default="1")

    # Cached vote counts for performance
    upvotes = Column(Integer, nullable=False, server_default="0")
    downvotes = Column(Integer, nullable=False, server_default="0")

    # Scoring
    confidence_score = Column(Float, nullable=True)  # Wilson score
    hot_score = Column(Float, nullable=True, index=True)

    published_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SolutionRevision(Base):
    __tablename__ = "solution_revisions"
    __table_args__ = (UniqueConstraint("solution_id", "revision_number", name="uq_solution_revision_number"),)

    id = Column(Integer, primary_key=True)
    solution_id = Column(Integer, ForeignKey("proposals.id", ondelete="CASCADE"), nullable=False, index=True)
    editor_user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    revision_number = Column(Integer, nullable=False)
    title = Column(String(500), nullable=False)
    summary = Column(String(1000), nullable=False)
    body = Column(Text, nullable=False)
    change_note = Column(String(500), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SolutionVote(Base):
    __tablename__ = "solution_votes"
    __table_args__ = (
        UniqueConstraint("solution_id", "voter_user_id", name="uq_solution_vote_voter"),
        CheckConstraint("choice IN ('support','oppose')", name="ck_solution_vote_choice"),
    )

    id = Column(Integer, primary_key=True)
    solution_id = Column(Integer, ForeignKey("proposals.id", ondelete="CASCADE"), nullable=False, index=True)
    voter_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    choice = Column(String(10), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


# ── Community Agenda Proposals ────────────────────────────────────────


class AgendaProposal(Base):
    """A user-submitted candidate for a Community-added agenda."""

    __tablename__ = "agenda_proposals"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_agenda_proposal_slug"),
        UniqueConstraint("source_post_id", name="uq_agenda_proposal_source_post"),
        CheckConstraint(
            "status IN ('proposed','approved','merged','rejected')",
            name="ck_agenda_proposal_status",
        ),
    )

    id = Column(Integer, primary_key=True)
    slug = Column(String(120), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_post_id = Column(
        Integer,
        ForeignKey("discussion_posts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title = Column(String(160), nullable=False)
    summary = Column(String(1000), nullable=False)
    status = Column(String(20), nullable=False, server_default="proposed", index=True)
    support_count = Column(Integer, nullable=False, server_default="0")
    approved_issue_slug = Column(
        String(100),
        ForeignKey("issues.slug", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    duplicate_of_id = Column(
        Integer,
        ForeignKey("agenda_proposals.id", ondelete="RESTRICT"),
        nullable=True,
    )
    review_note = Column(String(1000), nullable=True)
    reviewed_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AgendaProposalSupport(Base):
    __tablename__ = "agenda_proposal_supports"
    __table_args__ = (
        UniqueConstraint(
            "proposal_id",
            "user_id",
            name="uq_agenda_proposal_support",
        ),
    )

    id = Column(Integer, primary_key=True)
    proposal_id = Column(
        Integer,
        ForeignKey("agenda_proposals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ── Bill Section Annotations ──────────────────────────────────────────


class BillAnnotation(Base):
    """User annotation on a specific section of a bill.

    Enables participatory text discussion a la Decidim.
    """
    __tablename__ = "bill_annotations"

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(String(100), nullable=False, index=True)  # e.g. "hr-119-1234"
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    # What section of the bill
    section_ref = Column(String(200), nullable=True)  # e.g. "Section 3(a)(1)"
    text_excerpt = Column(Text, nullable=True)  # The quoted text

    # The annotation
    comment = Column(Text, nullable=False)
    sentiment = Column(String(20), nullable=True)  # support, oppose, neutral, question

    # Cached vote counts
    upvotes = Column(Integer, nullable=False, server_default="0")
    downvotes = Column(Integer, nullable=False, server_default="0")
    confidence_score = Column(Float, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ── Gamification Badges ───────────────────────────────────────────────


class Badge(Base):
    """Badge definition. Badges are earned through civic actions."""
    __tablename__ = "badges"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    name = Column(String(200), nullable=False)
    description = Column(String(500), nullable=False)
    icon = Column(String(100), nullable=True)  # lucide icon name
    category = Column(String(50), nullable=False)  # engagement, research, verification, community

    # Threshold for earning (e.g., 10 = need 10 qualifying actions)
    threshold = Column(Integer, nullable=False, server_default="1")

    # Levels: badges can have bronze/silver/gold tiers
    level = Column(Integer, nullable=False, server_default="1")


class UserBadge(Base):
    """Badge awarded to a user."""
    __tablename__ = "user_badges"

    __table_args__ = (
        UniqueConstraint("user_id", "badge_id", name="uq_user_badge"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    badge_id = Column(Integer, ForeignKey("badges.id"), nullable=False, index=True)
    earned_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Progress toward next level
    progress_count = Column(Integer, nullable=False, server_default="0")

    badge = relationship("Badge")


# ── Scoring Utilities ─────────────────────────────────────────────────


def wilson_score(upvotes: int, downvotes: int, z: float = 1.96) -> float:
    """Wilson score interval lower bound (Consul-style confidence ranking).

    Returns a score between 0 and 1. Higher = more confidently positive.
    z=1.96 gives 95% confidence interval.
    """
    n = upvotes + downvotes
    if n == 0:
        return 0.0
    p = upvotes / n
    denominator = 1 + z * z / n
    centre_adjusted_probability = p + z * z / (2 * n)
    adjusted_standard_deviation = math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    lower_bound = (centre_adjusted_probability - z * adjusted_standard_deviation) / denominator
    return round(lower_bound, 6)


def hot_score(upvotes: int, downvotes: int, created_epoch: float) -> float:
    """Time-decay hot score (Reddit/Consul-style).

    Balances vote quality with recency. Newer content with equal votes
    ranks higher than older content.
    """
    score = upvotes - downvotes
    order = math.log10(max(abs(score), 1))
    sign = 1 if score > 0 else -1 if score < 0 else 0
    # Epoch reference: Jan 1 2026 UTC
    seconds = created_epoch - 1767225600
    return round(sign * order + seconds / 45000, 7)
