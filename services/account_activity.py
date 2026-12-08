"""Read account activity from the application's persisted user records."""

from sqlalchemy import String, case, cast, func, literal, select, union_all
from sqlalchemy.orm import Session

from models.auth_models import UserWatchlistItem
from models.civic_models import Promise, PromiseEvidenceCommunityVote, PromiseEvidenceReview
from models.forecast_models import (
    ExternalForecastMarket,
    ExternalForecastPrediction,
    ForecastMarket,
    ForecastPrediction,
)
from models.issue_models import Video, VideoDislike, VideoLike, VideoSave
from models.social_models import (
    DiscussionBookmark,
    DiscussionFollow,
    DiscussionPost,
    DiscussionReaction,
    DiscussionReply,
)


def list_account_activity(db: Session, user_id: int, limit: int, offset: int) -> dict:
    def entry(source, action, target, label, section, *, occurred_at=None, detail=None):
        return select(
            literal(source.__tablename__).label("source"),
            source.id.label("id"),
            (literal(action) if isinstance(action, str) else action).label("action"),
            cast(target, String).label("target"),
            (literal(label) if isinstance(label, str) else label).label("label"),
            literal(section).label("section"),
            (source.created_at if occurred_at is None else occurred_at).label("occurred_at"),
            (cast(literal(None), String) if detail is None else detail).label("detail"),
        ).select_from(source)

    rows = [
        entry(model, action, Video.video_id, func.substr(Video.caption, 1, 160), "videos")
        .join(Video, Video.video_id == model.video_id)
        .where(model.user_id == user_id)
        for model, action in (
            (VideoLike, "Liked video"),
            (VideoDislike, "Disliked video"),
            (VideoSave, "Saved video"),
        )
    ]
    for prediction, market, foreign_key in (
        (ForecastPrediction, ForecastMarket, ForecastPrediction.market_id),
        (ExternalForecastPrediction, ExternalForecastMarket, ExternalForecastPrediction.external_market_id),
    ):
        rows.append(
            entry(
                prediction, "Voted on forecast", market.id, market.question, "forecasts",
                occurred_at=prediction.updated_at, detail=prediction.option_key,
            )
            .join(market, market.id == foreign_key)
            .where(prediction.user_id == user_id)
        )
    reply_target = DiscussionReply.__table__.alias("reacted_reply")
    rows.extend([
        entry(ForecastMarket, "Submitted forecast", ForecastMarket.id, ForecastMarket.question, "forecasts")
        .where(ForecastMarket.market_type == "community", ForecastMarket.created_by_user_id == user_id),
        entry(
            PromiseEvidenceCommunityVote, "Judged promise evidence", Promise.person_id, Promise.title, "promises",
            occurred_at=PromiseEvidenceCommunityVote.updated_at, detail=PromiseEvidenceCommunityVote.choice,
        )
        .join(PromiseEvidenceReview, PromiseEvidenceReview.id == PromiseEvidenceCommunityVote.review_id)
        .join(Promise, Promise.id == PromiseEvidenceReview.promise_id)
        .where(PromiseEvidenceCommunityVote.user_id == user_id),
        entry(DiscussionPost, "Created post", DiscussionPost.id, "Your post", "discuss")
        .where(DiscussionPost.author_id == user_id, DiscussionPost.moderation_status != "removed"),
        entry(DiscussionReply, "Commented", DiscussionReply.post_id, "Your comment", "discuss")
        .where(DiscussionReply.author_id == user_id, DiscussionReply.moderation_status != "removed"),
        entry(
            DiscussionReaction,
            case(
                (DiscussionReaction.reaction == "like", "Liked"),
                (DiscussionReaction.reaction == "disagree", "Disliked"),
                else_="Marked insightful",
            ),
            func.coalesce(reply_target.c.post_id, DiscussionReaction.target_id),
            case((DiscussionReaction.target_type == "reply", "Comment"), else_="Community post"),
            "discuss",
        )
        .outerjoin(
            reply_target,
            (DiscussionReaction.target_type == "reply") & (reply_target.c.id == DiscussionReaction.target_id),
        )
        .where(
            DiscussionReaction.user_id == user_id,
            (DiscussionReaction.target_type == "post") | reply_target.c.id.is_not(None),
        ),
        entry(DiscussionBookmark, "Saved post", DiscussionBookmark.post_id, "Community post", "discuss")
        .where(DiscussionBookmark.user_id == user_id),
        entry(DiscussionFollow, "Followed user", DiscussionFollow.followed_id, "Community member", "follows")
        .where(DiscussionFollow.follower_id == user_id),
        entry(UserWatchlistItem, "Followed", UserWatchlistItem.entity_id, func.coalesce(UserWatchlistItem.entity_name, UserWatchlistItem.entity_id), "follows")
        .where(UserWatchlistItem.user_id == user_id),
    ])
    activity = union_all(*rows).subquery()
    results = db.execute(
        select(activity)
        .order_by(activity.c.occurred_at.desc(), activity.c.source, activity.c.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).mappings().all()
    items = [dict(row) for row in results[:limit]]
    return {"items": items, "has_more": len(results) > limit}
