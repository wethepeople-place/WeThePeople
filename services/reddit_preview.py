"""Read public Reddit posts without following arbitrary redirect targets."""
import json
import re
from functools import lru_cache
from time import monotonic
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from services.discussion_links import reddit_post

MAX_BYTES = 2_000_000


def _media_url(value, *, video=False):
    if not isinstance(value, str) or len(value) > 4096:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    hosts = {"v.redd.it"} if video else {"i.redd.it", "preview.redd.it", "external-preview.redd.it"}
    if parsed.scheme == "https" and parsed.netloc in hosts and "\\" not in value:
        return value
    return None


def _media(post):
    player = post.select_one("shreddit-player, shreddit-player-2, video")
    if player or post.get("post-type") == "video":
        result = {"video": True}
        for element in (player, post):
            if not element:
                continue
            poster = _media_url(element.get("poster")) or _media_url(element.get("thumbnail"))
            if poster:
                result["poster"] = poster
                break
        for element in [*post.select("source"), player, post]:
            if not element:
                continue
            src = _media_url(element.get("src") or element.get("content-href"), video=True)
            if src and urlsplit(src).path.lower().endswith((".mp4", ".m3u8")):
                result.setdefault("hls" if ".m3u8" in urlsplit(src).path.lower() else "mp4", src)
        return result

    images = []
    def add(value):
        url = _media_url(value)
        if url and url not in images and len(images) < 20:
            images.append(url)

    gallery = post.select_one("gallery-carousel, shreddit-gallery, [gallery-data]")
    if gallery:
        try:
            items = json.loads(gallery.get("gallery-data", "[]"))
        except (ValueError, RecursionError):
            items = []
        if isinstance(items, list):
            for item in items[:20]:
                if isinstance(item, dict):
                    add(item.get("src") or item.get("url"))
    if not images:
        for image in (gallery or post).select('img[slot="image"], [slot="post-media-container"] img, img[alt="Post image"], figure img'):
            add(image.get("src"))
        if gallery and not images:
            for image in gallery.select("img"):
                add(image.get("src"))
    if not images:
        add(post.get("content-href"))
    if not images and (gallery or post.get("post-type") in {"image", "gallery"}):
        return {"needsEmbed": True}
    return {"images": images} if images else {}


def _embed_path(url):
    path = urlsplit(url).path
    if re.fullmatch(r"/r/\w+/comments/[a-zA-Z0-9]+/[a-zA-Z0-9_-]+/?", path):
        return path.rstrip("/") + "/"
    return None


def _extract(html: bytes, post_id: str) -> dict | None:
    page = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
    post = page.find("shreddit-post", id="t3_" + post_id)
    if not post or any(post.has_attr(flag) for flag in ("nsfw", "spoiler", "removed")):
        return None
    heading = post.find("h1")
    title = " ".join((post.get("post-title") or (heading.get_text(" ", strip=True) if heading else "")).split())
    body = post.select_one('[slot="text-body"]')
    text = " ".join(body.get_text(" ", strip=True).split()) if body else ""
    if not title or text.lower() in {"[removed]", "[deleted]"}:
        return None
    if len(text) > 200:
        text = (text[:200].rsplit(" ", 1)[0] or text[:200]) + "\u2026"
    return {"title": title[:300], "excerpt": text, "community": post.get("subreddit-prefixed-name", "")[:40], **_media(post)}


def reddit_preview(url: str) -> dict | None:
    link = reddit_post(url)
    if not link:
        return None
    return _fetch(link[2], int(monotonic() // 600))


@lru_cache(maxsize=512)
def _fetch(url: str, time_window: int) -> dict | None:
    # Only request reconstructed HTTPS URLs. Never forward cookies or share parameters.
    try:
        for _ in range(3):
            link = reddit_post(url)
            if not link:
                return None
            with requests.get(url, headers={"User-Agent": "PoliticsGram/1.0 (+https://politicsgram.com)"},
                              stream=True, timeout=(2, 4), allow_redirects=False) as response:
                if response.is_redirect:
                    target = urljoin(url, response.headers["Location"])
                    resolved = reddit_post(target)
                    if not resolved or resolved[1].startswith("share:"):
                        return None
                    if not link[1].startswith("share:") and resolved[1] != link[1]:
                        return None
                    url = "https://www.reddit.com" + urlsplit(target).path
                    continue
                if response.status_code != 200 or link[1].startswith("share:"):
                    return None
                data = bytearray()
                for chunk in response.iter_content(32768):
                    offset = max(0, len(data) - 32)
                    data.extend(chunk)
                    # Stop before the comments, which can dwarf the original post.
                    end = data.find(b"</shreddit-post>", offset)
                    if end >= 0:
                        del data[end + len(b"</shreddit-post>"):]
                        break
                    if len(data) > MAX_BYTES:
                        return None
                html = bytes(data)
                preview = _extract(html, link[1])
                path = _embed_path(url)
                if path and preview and (preview.get("video") or preview.pop("needsEmbed", False)):
                    preview["embedPath"] = path
                # A generic Reddit shell may still have an official browser embed.
                if path and not preview and b"<shreddit-post" not in html:
                    return {"embedPath": path}
                return preview
    except (requests.RequestException, ValueError):
        return None
    return None
