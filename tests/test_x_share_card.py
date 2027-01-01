import json
from io import BytesIO

import pytest
from PIL import Image

from services import x_share_card as cards


def test_quote_preview_with_verified_authors_and_bounded_text(monkeypatch):
    avatar = "https://pbs.twimg.com/profile_images/123/pic.jpg"
    author = {"name": "Example", "screen_name": "sample", "avatar_url": avatar, "verification": {"verified": True}}
    tweet = {
        "id": "123456",
        "author": author,
        "quote": {
            "author": dict(author, name="Quoted author", screen_name="quoted"),
            "text": "Another view from @source. " * 40,
        },
    }
    photo = BytesIO()
    Image.new("RGB", (100, 100), "red").save(photo, format="JPEG")

    def download(url, **kwargs):
        assert kwargs["max_redirects"] == 0
        if url == avatar:
            return photo.getvalue(), "image/jpeg"
        assert url == "https://api.fxtwitter.com/i/status/123456"
        return json.dumps({"tweet": tweet}).encode(), "application/json"

    monkeypatch.setattr(cards, "download_media", download)
    original = cards.ImageDraw.ImageDraw.text
    labels = []

    def record(self, pos, text, *args, **kwargs):
        labels.append(text)
        assert self.textbbox(pos, text, font=kwargs["font"], anchor=kwargs["anchor"])[2] < 1188
        return original(self, pos, text, *args, **kwargs)

    monkeypatch.setattr(cards.ImageDraw.ImageDraw, "text", record)
    image = Image.open(BytesIO(cards.render_x_card("Example", "sample", "Hi @name. " * 500, "123456")))
    assert image.size == (1200, 630)
    for point in [(95, 81), (98, 427)]:
        red, green, blue = image.getpixel(point)
        assert red > 245 and green < 10 and blue < 10
    assert {"@quoted", "@name", "Quoted author", " Show more"}.issubset(labels)
    assert cards._details("123456", "unrelated") == {}
    tweet["id"] = "654321"
    assert cards._details("123456", "sample") == {}


@pytest.mark.parametrize(
    "url",
    [
        "https://pbs.twimg.com.example.org/profile_images/a.jpg",
        "https://pbs.twimg.com/profile_images/../a.jpg",
        "http://pbs.twimg.com/profile_images/a.jpg",
    ],
)
def test_avatar_rejects_untrusted_urls_without_download(monkeypatch, url):
    monkeypatch.setattr(cards, "download_media", lambda *a, **k: pytest.fail("Unexpected download"))
    assert cards._photo(url, 44) is None


def test_unavailable_details_keep_readable_short_card(monkeypatch):
    def offline(*args, **kwargs):
        raise cards.requests.Timeout()

    monkeypatch.setattr(cards, "download_media", offline)
    image = Image.open(BytesIO(cards.render_x_card("Example", "sample", "A short post", "123456")))
    assert image.getpixel((600, 400)) == (255, 255, 255)
