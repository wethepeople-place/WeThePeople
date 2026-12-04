from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.auth_models import User  # noqa: F401 - registers the users table
from models.database import Base
from models.social_models import DiscussionPost, DiscussionVideoLink, DiscussionVideoSummary
from services import video_summaries


def test_pending_youtube_video_is_summarized_without_storing_transcript(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'summaries.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        post = DiscussionPost(author_label="Community member", body="A debt explainer", moderation_status="published")
        post.video_link = DiscussionVideoLink(
            provider="youtube",
            provider_video_id="ssTeslcxXbY",
            canonical_url="https://www.youtube.com/watch?v=ssTeslcxXbY",
        )
        db.add(post)
        db.flush()
        db.add(DiscussionVideoSummary(post_id=post.id, points=[], status="pending"))
        db.commit()
        post_id = post.id

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(video_summaries, "SessionLocal", Session)
    monkeypatch.setattr(video_summaries, "_fetch_youtube_transcript", lambda _: "A sufficiently long transcript about debt and federal borrowing choices.")
    monkeypatch.setattr(video_summaries, "_summary_points", lambda _: [
        "Debt reflects accumulated federal borrowing.",
        "Annual deficits increase the total debt.",
        "Interest costs use part of the federal budget.",
    ])

    video_summaries.summarize_discussion_video(post_id)

    with Session() as db:
        summary = db.get(DiscussionVideoSummary, post_id)
        assert summary.status == "ready"
        assert summary.points == [
            "Debt reflects accumulated federal borrowing.",
            "Annual deficits increase the total debt.",
            "Interest costs use part of the federal budget.",
        ]
        assert not hasattr(summary, "transcript")
