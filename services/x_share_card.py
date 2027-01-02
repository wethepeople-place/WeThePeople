"""Static 1200x630 previews for text posts shared from X."""

import json
import math
import re
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from services.media_download import download_media

INK, BLUE, GREY, EDGE = "#0f1419", "#087bd8", "#536471", "#cfd9de"
HEADERS = {"User-Agent": "PoliticsGramBot/1.0 (+https://politicsgram.com)"}


def _details(status_id, handle):
    if not re.fullmatch(r"[0-9]{5,30}", status_id):
        return {}
    try:
        data, _ = download_media(
            f"https://api.fxtwitter.com/i/status/{status_id}",
            headers=HEADERS,
            validate_url=lambda value: value,
            max_redirects=0,
            max_bytes=512_000,
            content_types=frozenset({"application/json"}),
        )
        tweet = json.loads(data)["tweet"]
        if str(tweet["id"]) == status_id and tweet["author"]["screen_name"].lower() == handle.lower():
            return tweet
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return {}


def _photo(url, size):
    def validate(value):
        if not re.fullmatch(r"https://pbs\.twimg\.com/profile_images/[a-zA-Z0-9_./-]+", value) or ".." in value:
            raise ValueError("Invalid profile photo")
        return value

    if not isinstance(url, str) or not url:
        return None
    try:
        data, _ = download_media(
            validate(url),
            validate_url=validate,
            max_redirects=0,
            max_bytes=1_000_000,
            headers=HEADERS,
            content_types=frozenset({"image/jpeg", "image/png", "image/webp"}),
        )
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height <= 4_000_000:
                return ImageOps.fit(source.convert("RGB"), (size, size))
    except (requests.RequestException, ValueError, OSError, Image.DecompressionBombError):
        pass
    return None


def _font(size, bold=False):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def _fit(text, font, width, suffix="…"):
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + suffix) > width:
        text = text[:-1]
    return text.rstrip() + suffix


def _author(canvas, draw, author, name, handle, quoted=False):
    x, y, size = (76, 405, 44) if quoted else (51, 37, 88)
    photo = _photo(author.get("avatar_url"), size)
    if photo:
        mask = Image.new("L", (size, size))
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        canvas.paste(photo, (x, y), mask)
    else:
        draw.ellipse((x, y, x + size, y + size), fill="#e2eef9")
        draw.text((x + size // 2, y + size // 2), handle[0].upper(), font=_font(size // 2, True), fill=INK, anchor="mm")
    x, y = (133, 427) if quoted else (158, 59)
    face = _font(27 if quoted else 34, True)
    label = _fit(" ".join(name[:100].split()), face, 585 if quoted else 835)
    draw.text((x, y), label, font=face, fill=INK, anchor="lm")
    end = x + face.getlength(label)
    verification = author.get("verification")
    if isinstance(verification, dict) and verification.get("verified") is True:
        r = 14 if quoted else 17
        cx = end + r + 7
        points = []
        for i in range(24):
            angle = i * math.pi / 12
            radius = r * (0.87 if i % 2 else 1)
            points.append((cx + math.cos(angle) * radius, y + math.sin(angle) * radius))
        draw.polygon(points, fill="#1d9bf0")
        draw.line(
            [(cx - r * 0.44, y), (cx - r * 0.12, y + r * 0.3), (cx + r * 0.44, y - r * 0.32)], fill="white", width=3
        )
        end = cx + r
    pos = (end + 12, y) if quoted else (x, 103)
    draw.text(pos, "@" + handle, font=_font(25 if quoted else 28), fill=GREY, anchor="lm")


def _body(draw, text, quoted=False, has_quote=False):
    x, y, width = (76, 475, 1048) if quoted else (52, 169, 1096)
    count = 2 if quoted else (5 if has_quote else 8)
    size, step = (29, 36) if quoted else (35, 44)
    face = _font(size)
    words = " ".join(text[:1600].split()).split()
    for index in range(count):
        line = ""
        while words:
            word = words[0][:100]
            candidate = (line + " " + word).strip()
            if face.getlength(candidate) > width or len(words[0]) > 100:
                if not line:
                    line = _fit(word, face, width, "")
                    words[0] = words[0][len(line) :]
                break
            line = candidate
            words.pop(0)
        more = bool(words) and index == count - 1
        suffix = " Show more" if more else ""
        if more:
            room = width - face.getlength(suffix) - 8
            while " " in line and face.getlength(line + "…") > room:
                line = line.rsplit(" ", 1)[0]
            boundary = max(line.rfind(mark) for mark in ("? ", ". ", "! "))
            if boundary >= 0:
                line = line[: boundary + 1]
            elif not line.endswith((".", "?", "!", "…")):
                line = _fit(line + "…", face, room)
        cursor = x
        for token in re.split(r"(@[A-Za-z0-9_]{1,15})", line):
            draw.text((cursor, y), token, font=face, fill=BLUE if token.startswith("@") else INK, anchor="lm")
            cursor += face.getlength(token)
        if more:
            draw.text((cursor, y), suffix, font=face, fill=BLUE, anchor="lm")
        if not words:
            break
        y += step


def render_x_card(name, handle, text, status_id):
    tweet = _details(status_id, handle)
    quote = tweet.get("quote")
    source = quote.get("author") if isinstance(quote, dict) else None
    quoted = (
        isinstance(source, dict)
        and isinstance(source.get("screen_name"), str)
        and re.fullmatch(r"[A-Za-z0-9_]{1,15}", source["screen_name"])
        and isinstance(source.get("name"), str)
        and isinstance(quote.get("text"), str)
        and bool(quote["text"].strip())
    )
    canvas = Image.new("RGB", (1200, 630), "white")
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((12, 12, 1188, 618), radius=30, outline=EDGE, width=2)
    _author(canvas, draw, tweet.get("author", {}), name, handle)
    draw.polygon([(1084, 48), (1103, 48), (1150, 107), (1131, 107)], fill=INK)
    draw.polygon([(1092, 52), (1100, 52), (1142, 103), (1134, 103)], fill="white")
    draw.polygon([(1140, 48), (1149, 48), (1095, 107), (1086, 107)], fill=INK)
    _body(draw, text, has_quote=quoted)
    if quoted:
        draw.rounded_rectangle((51, 391, 1149, 543), radius=23, outline=EDGE, width=2)
        _author(canvas, draw, source, source["name"], source["screen_name"], quoted=True)
        _body(draw, quote["text"], quoted=True)
    draw.text((54, 578), "Shared on PoliticsGram", font=_font(24, True), fill=GREY, anchor="lm")
    draw.text((1146, 578), "Original post on X", font=_font(24), fill=GREY, anchor="rm")
    output = BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()
