from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.database import Base
from models.social_models import DiscussionPost
from services import content_moderation


class _ModerationResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": '{"action":"hide","reason":"clear threat"}'}}]}


def test_ai_moderation_hides_an_already_published_record(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        post = DiscussionPost(author_label="Resident", body="Example content", moderation_status="published")
        db.add(post)
        db.commit()
        post_id = post.id

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(content_moderation, "SessionLocal", Session)
    monkeypatch.setattr(content_moderation.requests, "post", lambda *args, **kwargs: _ModerationResponse())

    content_moderation.moderate_discussion_record("post", post_id)

    with Session() as db:
        assert db.get(DiscussionPost, post_id).moderation_status == "hidden"

