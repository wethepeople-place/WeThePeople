from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import videos
from services import media_download


ROOT = Path(__file__).resolve().parents[1]


class FakeResponse:
    def __init__(self, *, url, text="", content=b"", content_type="text/html", chunks=None, location=None):
        self.url = url
        self.chunks = chunks if chunks is not None else [content or text.encode()]
        self.headers = {"Content-Type": content_type}
        self.is_redirect = location is not None
        self.status_code = 302 if self.is_redirect else 200
        if location is not None:
            self.headers["Location"] = location

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, chunk_size):
        yield from self.chunks

    def raise_for_status(self):
        return None


def test_facebook_thumbnail_url_extracts_public_fbcdn_image(monkeypatch):
    calls = []
    page = FakeResponse(
        url="https://www.facebook.com/reel/1381393410775584",
        text='<meta property="og:image" content="https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&amp;y=2">',
    )

    def fake_get(self, url, **kwargs):
        calls.append((url, kwargs))
        return page

    monkeypatch.setattr(videos, "_webshare_proxy_url", lambda: "http://proxy.example:9000")
    monkeypatch.setattr(media_download._MediaSession, "get", fake_get)

    result = videos._facebook_thumbnail_url("https://www.facebook.com/reel/1381393410775584")

    assert result == "https://scontent-bkk1-1.xx.fbcdn.net/v/t15.5256-10/preview.jpg?x=1&y=2"
    assert calls[0][1]["proxies"] == {
        "http": "http://proxy.example:9000",
        "https": "http://proxy.example:9000",
    }


@pytest.mark.parametrize("provider", ["facebook", "tiktok"])
def test_portrait_reel_keeps_top_and_bottom_after_cache_and_share(monkeypatch, provider):
    from io import BytesIO
    from PIL import Image

    frame = Image.new("RGB", (720, 1280), "black")
    frame.paste("red", (0, 0, 720, 160))
    frame.paste("blue", (0, 1120, 720, 1280))
    raw = BytesIO()
    frame.save(raw, format="JPEG")
    monkeypatch.setattr(videos, f"_fetch_{provider}_poster", lambda url: (raw.getvalue(), "image/jpeg"))
    cached, _ = videos._fetch_provider_poster(SimpleNamespace(provider=provider, canonical_url="https://example.org/video/123"))
    card = videos._community_share_card(cached, "", "")
    assert card.getpixel((600, 30))[0] > 220
    assert card.getpixel((600, 600))[2] > 220


def test_mobile_reel_background_precedes_avatar(monkeypatch):
    markup = r"""<img src="https://scontent.xx.fbcdn.net/v/t39.1/avatar.jpg">
        <i style="background: url('https\3a //scontent.xx.fbcdn.net/v/t15.5256-10/frame.jpg?x\3d 1\26 y\3d 2') no-repeat center"></i>"""
    monkeypatch.setattr(videos, "download_media", lambda *a, **kw: (markup.encode(), "text/html"))
    assert videos._facebook_thumbnail_url("https://www.facebook.com/reel/1213168107812749") == (
        "https://scontent.xx.fbcdn.net/v/t15.5256-10/frame.jpg?x=1&y=2"
    )


def test_background_rejects_untrusted_hosts_and_non_video_images():
    assert videos._facebook_background_poster("background:url('https://fbcdn.net.example.org/v/t15.1/p.jpg')") is None
    assert videos._facebook_background_poster("background:url('https://scontent.xx.fbcdn.net/v/t39.1/a.jpg')") is None


def test_facebook_thumbnail_url_rejects_non_facebook_image_host(monkeypatch):
    page = FakeResponse(
        url="https://www.facebook.com/reel/1381393410775584",
        text='<meta property="og:image" content="https://attacker.example/preview.jpg">',
    )
    monkeypatch.setattr(videos, "_webshare_proxy_url", lambda: None)
    monkeypatch.setattr(media_download._MediaSession, "get", lambda *args, **kwargs: page)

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
    monkeypatch.setattr(media_download._MediaSession, "get", lambda *args, **kwargs: next(responses))

    content, media_type = videos._fetch_facebook_poster(
        "https://www.facebook.com/reel/1381393410775584"
    )

    assert content == b"poster-bytes"
    assert media_type == "image/webp"


def test_media_download_revalidates_each_redirect_before_requesting_it(monkeypatch):
    start = "https://www.facebook.com/plugins/video.php"
    redirected = "https://m.facebook.com/reel/123"
    responses = {
        start: FakeResponse(url=start, location=redirected),
        redirected: FakeResponse(url=redirected, location="https://unapproved.example/preview"),
    }
    calls = []

    def fake_get(self, url, **kwargs):
        calls.append(url)
        assert kwargs["stream"] is True
        assert kwargs["allow_redirects"] is False
        return responses[url]

    monkeypatch.setattr(media_download._MediaSession, "get", fake_get)
    with pytest.raises(ValueError, match="Untrusted Facebook URL"):
        media_download.download_media(
            start, validate_url=videos._validated_facebook_page_url, headers={},
            max_bytes=64, content_types=videos.POSTER_HTML_TYPES,
        )
    assert calls == [start, redirected]


@pytest.mark.parametrize("declared_length", ["9", None])
def test_media_download_caps_bytes_before_buffering_the_full_body(monkeypatch, declared_length):
    url = "https://www.facebook.com/plugins/video.php"
    read = []

    def body():
        for chunk in (b"1234", b"56789", b"never read"):
            read.append(chunk)
            yield chunk

    response = FakeResponse(url=url, chunks=body())
    if declared_length is not None:
        response.headers["Content-Length"] = declared_length
    monkeypatch.setattr(media_download._MediaSession, "get", lambda *args, **kwargs: response)
    with pytest.raises(ValueError, match="exceeds its size limit"):
        media_download.download_media(
            url, validate_url=videos._validated_facebook_page_url, headers={},
            max_bytes=8, content_types=videos.POSTER_HTML_TYPES,
        )
    assert read == ([] if declared_length is not None else [b"1234", b"56789"])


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
