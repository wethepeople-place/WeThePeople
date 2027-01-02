from unittest.mock import MagicMock

from services.reddit_preview import _extract, _fetch


def test_extract_only_original_post():
    html = b'<shreddit-post id="t3_abc" post-title="Title &amp; topic"><div slot="text-body"><p>Hello</p><p>there</p></div><p>Reply</p></shreddit-post>'
    assert _extract(html, "abc") == {"title": "Title & topic", "excerpt": "Hello there", "community": ""}
    assert _extract(html, "xyz") is None
    assert _extract(b"<title>Sign in</title>", "abc") is None
    assert _extract(html.replace(b"Hello", b"[removed]").replace(b"there", b""), "abc") is None


def test_safe_share_redirect(monkeypatch):
    get = MagicMock()
    monkeypatch.setattr("services.reddit_preview.requests.get", get)
    redirect, page = MagicMock(), MagicMock()
    redirect.__enter__.return_value = redirect
    page.__enter__.return_value = page
    redirect.headers = {"Location": "https://www.reddit.com/r/history/comments/abc/title/?tracking=1"}
    page.is_redirect = False
    page.status_code = 200
    page.iter_content.return_value = [b'<shreddit-post id="t3_abc" post-title="Title"><div slot="text-body">',
                                      b"word " * 100, b"</div></shreddit-", b"post>", b"x" * 2_000_001]
    get.side_effect = [redirect, page, redirect]
    url = "https://www.reddit.com/r/history/s/Abcde"
    result = _fetch(url, -1)
    assert result["excerpt"].endswith("\u2026") and len(result["excerpt"]) <= 201
    assert get.call_args.args[0] == "https://www.reddit.com/r/history/comments/abc/title/"
    redirect.headers = {"Location": "https://example.org/comments/abc/"}
    assert _fetch(url, -2) is None
    assert get.call_count == 3

def test_gallery_and_video_media_are_limited_to_reddit():
    def media(markup):
        return _extract(('<shreddit-post id="t3_abc" post-title="Example">' + markup + '</shreddit-post>').encode(), "abc")

    gallery = media("""<gallery-carousel gallery-data='[{"src":"https://i.redd.it/first.jpg"},
        {"src":"https://i.redd.it.example.org/evil.jpg"},{"src":"https://preview.redd.it/second.jpg?a=1&amp;b=2"}]'></gallery-carousel>""")
    assert gallery["images"] == ["https://i.redd.it/first.jpg", "https://preview.redd.it/second.jpg?a=1&b=2"]
    assert media('<img slot="image" src="https://i.redd.it/photo.png">')["images"] == ["https://i.redd.it/photo.png"]
    video = media("""<shreddit-player poster="https://preview.redd.it/poster.jpg">
        <source src="https://v.redd.it/clip/HLSPlaylist.m3u8">
        <source src="https://v.redd.it/clip/DASH_720.mp4">
        </shreddit-player>""")
    assert video["poster"] == "https://preview.redd.it/poster.jpg"
    assert video["mp4"].endswith("720.mp4")
    assert video["hls"].endswith(".m3u8")
    assert "mp4" not in media('<video src="https://example.org/clip.mp4"></video>')
    assert _extract(b'<shreddit-post id="t3_abc" post-title="Example" nsfw></shreddit-post>', "abc") is None
