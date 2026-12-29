"""Native PoliticsGram photo posts with space for TikTok's top, right and bottom UI."""
from datetime import date
from io import BytesIO
from math import ceil, sin

from PIL import Image, ImageDraw

from services.instagram_cards import BOLD, GOLD, INK, RULE, SERIF, SLATE, TEAL, _block, _facts
from services.x_cards import _copy

# Keep all text inside x=68..888 and y=190..1480.
LEFT, WIDTH = 68, 820


def _votes(draw, counts):
    total = sum(n for _, n, _ in counts)
    width = 800 / len(counts)
    columns = 20 if total <= 100 else 44 if total <= 440 else 54
    rows = ceil(total / columns)
    step_x, step_y = 764 / columns, 154 / rows
    radius = min(step_x, step_y) * .37
    index = 0
    for i, (label, n, color) in enumerate(counts):
        x = 83 + i * width
        if i:
            draw.line((x, 722, x, 849), fill="#D7BC69", width=2)
        _block(draw, n, (x+6, 704, width-12, 110), 90, face=BOLD, color=color, align="center")
        _block(draw, label, (x+3, 814, width-6, 50), 35, align="center", minimum=25)
        for _ in range(n):
            cx = 483 + (index % columns - (columns-1)/2) * step_x
            cy = 954 + (index // columns - (rows-1)/2) * step_y
            draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius),
                         fill=None if label == "Not voting" else color, outline=color, width=2)
            index += 1


def _landscape(draw):
    draw.ellipse((708, 1514, 960, 1766), fill="#EFC255")
    for y, slope, phase, color in [(1608, -.024, 2.8, "#DAB66B"), (1596, .06, 4.7, "#8A925D")]:
        points = [(x, y + slope*x + 36*sin(x/240+phase)) for x in range(0, 1081, 4)]
        draw.polygon([*points, (1080, 1920), (0, 1920)], fill=color)
    for x, y in [(440, 1582), (482, 1564), (531, 1588), (957, 1578), (1004, 1554), (1044, 1566)]:
        draw.rectangle((x-5, y, x+5, 1680), fill="#344D46")
        draw.ellipse((x-28, y-28, x+28, y+28), fill="#344D46")
    for y, slope, phase, color in [(1650, -.04, 1.1, "#42665B"), (1608, .12, 5, "#23473F"),
                                    (1740, -.06, 4, INK)]:
        points = [(x, y + slope*x + 34*sin(x/240+phase)) for x in range(0, 1081, 4)]
        draw.polygon([*points, (1080, 1920), (0, 1920)], fill=color)


def render_tiktok(card, payload):
    image = Image.new("RGB", (1080, 1920), "#FAF7EE")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1079, 21), fill="#EBBB45")
    draw.rectangle((68, 192, 150, 261), fill=GOLD)
    _block(draw, "PG", (68, 192, 82, 69), 40, face=SERIF, align="center")
    _block(draw, "PoliticsGram", (168, 190, 303, 72), 44, face=BOLD)
    _block(draw, "politicsgram.com/tiktok", (483, 190, 405, 72), 34, face=BOLD, color=TEAL, align="right")
    draw.line((68, 294, 888, 294), fill=RULE, width=3)
    vote = "chamber" in card
    try:
        day = date.fromisoformat(str(payload.get("occurred_at"))[:10])
        stamp = f"{day:%b} {day.day}, {day.year}"
    except ValueError:
        stamp = ""
    period = stamp if vote else card.get("period") or stamp
    tag = card["issue"]
    if vote and card.get("bill"):
        tag = f"{card['agency']}  /  {card['bill']}"
    _block(draw, tag.upper(), (LEFT, 307, 516 if period else WIDTH, 84), 35, face=BOLD, color=TEAL, lines=1 if vote else 2, minimum=25)
    _block(draw, period, (598, 307, 290, 84), 33, color=SLATE, align="right", lines=2, minimum=24)
    title, detail = _copy(card, payload["event_type"])
    _block(draw, title, (LEFT, 396, WIDTH, 276), 106, face=SERIF, lines=4, minimum=42)
    draw.rectangle((68, 693, 888, 1049), fill="#F6E7B4")
    draw.rectangle((68, 693, 78, 1049), fill="#EBBB45")
    if vote:
        _votes(draw, card["counts"])
    else:
        draw.line((483, 720, 483, 1022), fill="#D7BC69", width=3)
        for i, (value, label) in enumerate(_facts(card)):
            x = 95 + 405*i
            _block(draw, value, (x, 712, 371, 159), 82, face=BOLD, color=TEAL if not i else INK,
                   lines=3, align="center", minimum=29)
            _block(draw, label, (x, 875, 371, 153), 37, lines=4, align="center", minimum=26)
    heading = card.get("heading") or "What the contract covers"
    if isinstance(detail, str) and detail.startswith(heading + ": "):
        detail = detail[len(heading)+2:]
    _block(draw, heading, (LEFT, 1066, WIDTH, 98), 45, face=BOLD, lines=2, minimum=31)
    _block(draw, detail, (LEFT, 1170, WIDTH, 207), 44, lines=5, minimum=31)
    draw.line((68, 1395, 888, 1395), fill=RULE, width=3)
    source = card.get("agency") or payload.get("source_label") or "Public record"
    ref = card.get("filing") or card.get("award") or card.get("trade_date")
    _block(draw, f"{source}  \u00b7  {ref}" if ref else source, (LEFT, 1403, WIDTH, 76),
           33, color=SLATE, lines=2, minimum=25)
    _landscape(draw)
    output = BytesIO()
    # Buffer stores uploads on its CDN. Carry the public record ID with the
    # image so the gallery can verify its bytes even when the URL changes.
    marker = ("politicsgram:" + payload["id"]).encode() if payload.get("id") else b""
    image.save(output, "JPEG", quality=94, subsampling=0, comment=marker)
    return output.getvalue()
