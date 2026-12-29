"""PoliticsGram 4:5 portraits. All copy comes from the public share payload."""

from datetime import date
from functools import lru_cache
from io import BytesIO
from math import ceil
from typing import Any

from PIL import Image, ImageDraw, ImageFont

INK = "#171F2C"
SLATE = "#485465"
GOLD = "#EDC65D"
RULE = "#E3DED1"
TEAL = "#09675E"
SANS = "DejaVuSans"
BOLD = "DejaVuSans-Bold"
SERIF = "DejaVuSerif"


@lru_cache(maxsize=128)
def _font(face, size):
    try:
        return ImageFont.truetype(face + ".ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def _wrap(text, font, width, limit):
    """Fit by rendered width, including long unbroken record identifiers."""
    lines = []
    for word in text.split():
        if lines and font.getlength(lines[-1] + " " + word) <= width:
            lines[-1] += " " + word
        else:
            if len(lines) == limit or font.getlength(word) > width:
                return None
            lines.append(word)
    return lines


def _block(draw, value, box, size, *, face=SANS, color=INK, lines=1, align="left", minimum=27):
    x, y, w, h = box
    text = " ".join(str(value if value is not None else "").split())[:2000]
    if not text:
        return
    for pt in range(size, minimum - 1, -2):
        font = _font(face, pt)
        pitch = round(pt * 1.22)
        rows = _wrap(text, font, w, min(lines, max(1, h // pitch)))
        if rows:
            break
    if not rows:
        # Truncate at the last fitting word, or character for a single long token.
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if _wrap(text[:mid] + "…", font, w, min(lines, max(1, h // pitch))):
                low = mid
            else:
                high = mid - 1
        short = text[:low].rsplit(" ", 1)[0].rstrip(" .,;") + "…"
        rows = _wrap(short, font, w, lines)
    y += (h - pitch * len(rows)) / 2
    for row in rows:
        left, top, right, bottom = font.getbbox(row)
        offset = (w - (right - left)) * {"left": 0, "center": .5, "right": 1}[align]
        draw.text((x + offset - left, y + (pitch - top - bottom) / 2), row, font=font, fill=color)
        y += pitch


def _facts(card):
    if "first_label" in card:
        return [(card["amount"], card["first_label"]), (card["second"], card["second_label"])]
    if "award" in card:
        return [(card["amount"], "Contract value"), (card["dates"], card["date_label"])]
    if "counts" in card:
        return [(card["amount"], card["counts"]), (card["price"], "Amount per trade")]
    if "status" in card:
        if card["amount"] == "See record":
            return [(card["status"], "Status"), (card["agency"], "Agency")]
        if card["beneficiary"] == card["agency"]:
            return [(card["amount"], card["label"]), (card["status"], "Status")]
        return [(card["amount"], card["status"]), (card["beneficiary"], card["label"])]
    return [(card["amount"], card["label"]), (card["dates"], "Reporting period")]


def _vote_chart(draw, counts):
    width = 892 / len(counts)
    total = sum(n for _, n, _ in counts)
    columns = 20 if total <= 100 else 44 if total <= 440 else 54
    rows = ceil(total / columns)
    step = min(854 / columns, 162 / rows)
    index = 0
    for i, (label, n, color) in enumerate(counts):
        x = 100 + i * width
        _block(draw, str(n), (x, 492, width, 111), 96, face=BOLD, color=color, align="center")
        _block(draw, label, (x, 608, width, 48), 36, align="center")
        for _ in range(n):
            cx = 546 + (index % columns - (columns - 1) / 2) * step
            cy = 754 + (index // columns - (rows - 1) / 2) * step
            r = step * .36
            draw.ellipse((cx-r, cy-r, cx+r, cy+r), outline=color, width=2,
                         fill=None if label == "Not voting" else color)
            index += 1


def render_portrait(card: dict[str, Any], payload: dict[str, Any]) -> bytes:
    image = Image.new("RGB", (1080, 1350), "#F9F6EF")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1079, 14), fill="#DFB33F")
    draw.rectangle((78, 46, 162, 114), fill=GOLD)
    _block(draw, "PG", (78, 46, 84, 68), 40, face=SERIF, align="center")
    _block(draw, "PoliticsGram", (180, 39, 400, 76), 43, face=BOLD)
    try:
        day = date.fromisoformat(str(payload.get("occurred_at"))[:10])
        stamp = f"{day:%b} {day.day}, {day.year}"
    except ValueError:
        stamp = ""
    _block(draw, stamp, (585, 39, 417, 76), 36, color=SLATE, align="right")
    draw.line((78, 140, 1002, 140), fill=RULE, width=3)
    period = card.get("period")
    show_period = period and period not in {stamp, str(payload.get("occurred_at"))[:10]}
    tag = card["issue"].upper()
    tag_width = min(572 if show_period else 924, int(_font(BOLD, 32).getlength(tag)) + 42)
    draw.rectangle((78, 166, 78 + tag_width, 229), fill="#EEE9DC")
    _block(draw, tag, (96, 166, tag_width-36, 63), 32, face=BOLD, color=SLATE)
    if show_period:
        _block(draw, period, (98 + tag_width, 166, 904-tag_width, 63), 32, face=BOLD, color=SLATE)
    _block(draw, card["title"], (78, 240, 924, 224), 94, face=SERIF, lines=3, minimum=44)
    draw.rectangle((78, 480, 1002, 858), fill="#F6E8B8")
    draw.rectangle((78, 480, 88, 858), fill="#DDB03A")
    if "chamber" in card:
        _vote_chart(draw, card["counts"])
    else:
        draw.line((545, 519, 545, 819), fill="#D7BC69", width=3)
        for i, (value, label) in enumerate(_facts(card)):
            x = 109 + 456 * i
            _block(draw, value, (x, 519, 416, 157), 88, face=BOLD, lines=2,
                   color=TEAL if not i else INK, align="center")
            _block(draw, label, (x, 687, 416, 134), 38, lines=3, align="center")
    heading = card.get("heading") or "What the contract covers"
    _block(draw, heading, (78, 874, 924, 66), 46, face=BOLD)
    _block(draw, card.get("detail") or card.get("purpose"), (78, 945, 924, 182), 42, lines=5)
    draw.line((78, 1145, 1002, 1145), fill=RULE, width=3)
    source = card.get("agency") or payload.get("source_label") or "Public record"
    reference = card.get("filing") or card.get("award") or card.get("trade_date")
    _block(draw, f"{source} · {reference}" if reference else source,
           (78, 1149, 924, 64), 32, color=SLATE, lines=2, minimum=26)
    draw.rectangle((0, 1216, 1079, 1349), fill=INK)
    _block(draw, card.get("footer") or ("View the contract" if "award" in card else "View the disclosure"), (78, 1234, 514, 96),
           35, color="white", lines=2)
    _block(draw, "politicsgram.com", (608, 1234, 394, 96), 39, face=BOLD, color=GOLD, align="right")
    output = BytesIO()
    image.save(output, "JPEG", quality=94, subsampling=0)
    return output.getvalue()
