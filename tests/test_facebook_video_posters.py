from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import videos


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, *, url, text="", content=b"", content_type="text/html"):
        self.url = url
        self.text = text
        self.content = content
        self.headers = {"Content-Type": content_type}

    def raise_for_status(self):
        return None


def test_facebook_thumbnail_url_extracts_public_fbcdn_image(monkeypatch):
    calls = []
    page = FakeResponse(
        url="https://www.facebook.com/reel/1381393410775584",
        text='<meta property="og:image" content="https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&amp;y=2">',
    )

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return page

    monkeypatch.setattr(videos, "_webshare_proxy_url", lambda: "http://proxy.example:9000")
    monkeypatch.setattr(videos.requests, "get", fake_get)

    result = videos._facebook_thumbnail_url("https://www.facebook.com/reel/1381393410775584")

    assert result == "https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&y=2"
    assert calls[0][1]["proxies"] == {
        "http": "http://proxy.example:9000",
        "https": "http://proxy.example:9000",
    }


def test_facebook_thumbnail_url_rejects_non_facebook_image_host(monkeypatch):
    page = FakeResponse(
        url="https://www.facebook.com/reel/1381393410775584",
        text='<meta property="og:image" content="https://attacker.example/preview.jpg">',
    )
    monkeypatch.setattr(videos, "_webshare_proxy_url", lambda: None)
    monkeypatch.setattr(videos.requests, "get", lambda *args, **kwargs: page)

    with pytest.raises(ValueError, match="thumbnail unavailable"):
        videos._facebook_thumbnail_url("https://www.facebook.com/reel/1381393410775584")


def test_fetch_facebook_poster_validates_page_and_image(monkeypatch):
    page = FakeResponse(
        url="https://www.facebook.com/reel/1381393410775584",
        text='<meta property="og:image" content="https://scontent.xx.fbcdn.net/preview.webp">',
    )
    image = FakeResponse(
        url="https://scontent.xx.fbcdn.net/preview.webp",
        content=b"poster-bytes",
        content_type="image/webp",
    )
    responses = iter((page, image))
    monkeypatch.setattr(videos, "_webshare_proxy_url", lambda: "http://proxy.example:9000")
    monkeypatch.setattr(videos.requests, "get", lambda *args, **kwargs: next(responses))

    content, media_type = videos._fetch_facebook_poster(
        "https://www.facebook.com/reel/1381393410775584"
    )

    assert content == b"poster-bytes"
    assert media_type == "image/webp"


def test_facebook_community_video_advertises_poster_endpoint():
    class Query:
        def filter_by(self, **kwargs):
            return self

        def count(self):
            return 0

    class Db:
        def query(self, *args):
            return Query()

        def get(self, *args):
            return None

    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    post = SimpleNamespace(
        id=701,
        author_id=1,
        author_label="Community member",
        body="Shared a Facebook video.",
        created_at=now,
    )
    link = SimpleNamespace(
        provider="facebook",
        provider_video_id="1381393410775584",
        canonical_url="https://www.facebook.com/reel/1381393410775584",
        frame_aspect="portrait",
        frame_ratio=16 / 9,
        created_at=now,
    )
    issue = SimpleNamespace(slug="hemp-cannabis", title="Hemp & Cannabis")

    result = videos._serialize_community(
        Db(),
        (post, link, None, issue),
        interaction={
            "discussion_post_id": post.id,
            "discussion_count": 0,
            "like_count": 0,
            "dislike_count": 0,
            "liked": False,
            "disliked": False,
            "saved": False,
        },
        summary_loaded=True,
    )

    assert result["delivery"]["poster_url"] == "/videos/community/701/poster"
    assert result["delivery"]["frame_ratio"] == 16 / 9


@pytest.mark.parametrize(("markup", "expected"), [
    ('{"original_height":720,"original_width":1280}', 16 / 9),
    ('{"original_width":1080,"original_height":1920}', 9 / 16),
    ('{"original_width":1080,"original_height":1080}', 1),
    ('{"width":300,"height":300}', None),
    ('{"original_width":1280,"original_height":720} {"original_width":1080,"original_height":1920}', None),
])
def test_facebook_player_uses_source_dimensions(markup, expected):
    assert videos._facebook_player_frame_ratio(markup) == expected


def test_hetzner_deploy_adds_poster_columns_before_querying_video_links():
    script = (ROOT / ".github" / "scripts" / "deploy-backend.sh").read_text(
        encoding="utf-8"
    )

    poster_migration = script.index("python -m jobs.migrate_community_video_posters")
    facebook_migration = script.index("python -m jobs.migrate_facebook_share_video_links")
    poster_backfill = script.index("python -m jobs.backfill_community_video_posters")

    assert poster_migration < facebook_migration < poster_backfill
