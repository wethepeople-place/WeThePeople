"""Native PoliticsGram X attachments. Link crawlers still use the existing OG image."""
from datetime import date
from io import BytesIO
from math import cos, pi, sin, sqrt

from PIL import Image, ImageDraw

from services.instagram_cards import BOLD, GOLD, INK, RULE, SERIF, SLATE, TEAL, _block, _facts

PAPER = "#FAF7EE"


def _seats(total):
    """Distribute the exact count over concentric semicircles by arc length."""
    rows = max(1, round(sqrt(total) * .42))
    radii = [325 - 168 * i / max(rows - 1, 1) for i in range(rows)]
    cumulative = used = 0
    points = []
    for radius in radii:
        cumulative += radius
        count = round(total * cumulative / sum(radii)) - used
        used += count
        for j in range(count):
            angle = pi * (j + .5) / count
            points.append((angle, 1190 - radius * cos(angle), 537 - radius * sin(angle)))
    return sorted(points)


def _vote(draw, counts):
    total = sum(n for _, n, _ in counts)
    points = iter(_seats(total))
    radius = min(13, 128 / sqrt(total))
    width = 714 / len(counts)
    for i, (label, number, color) in enumerate(counts):
        for _ in range(number):
            _, x, y = next(points)
            draw.ellipse((x-radius, y-radius, x+radius, y+radius),
                         fill=None if label == "Not voting" else color,
                         outline=color, width=max(2, round(radius / 3)))
        x = 833 + width * i
        if i:
            draw.line((x, 574, x, 710), fill=RULE, width=3)
        _block(draw, number, (x+6, 548, width-12, 105), 86, face=BOLD, color=color, align="center")
        _block(draw, label, (x+3, 655, width-6, 64), 37, align="center", minimum=24)


def _horizon(draw):
    # Keep the artwork below the source line.
    draw.ellipse((1115, 759, 1305, 949), fill=GOLD)
    for y, phase, color in [(831, 1, "#D7B469"), (848, 4, "#84905D"),
                            (863, 2, "#41675B"), (889, 5, "#23473F")]:
        points = [(x, y + 26*sin(x/225 + phase)) for x in range(0, 1601, 4)]
        draw.polygon([(0, 900), *points, (1600, 900)], fill=color)
    for x, y in [(175, 801), (225, 790), (267, 805), (1342, 814), (1394, 804)]:
        draw.rectangle((x-4, y, x+4, 858), fill="#23473F")
        draw.ellipse((x-27, y-27, x+27, y+27), fill="#23473F")
    draw.polygon([(0, 814), (320, 858), (695, 870), (1210, 838), (1600, 868),
                  (1600, 900), (0, 900)], fill=INK)


def _copy(card, kind):
    title = card["title"]
    detail = card.get("detail") or card.get("purpose")
    # Keep qualifications complete even when an upstream description is long.
    if kind == "health_safety_alert" and card.get("agency") == "openFDA adverse event reports":
        detail = "Reports may be incomplete or duplicated. A report alone cannot establish what caused an adverse event."
    if kind == "major_insider_trade" and card.get("agency") == "SEC Form 4 filing":
        detail = "A Form 4 disclosure is required reporting and does not by itself indicate improper trading."
    if kind == "enforcement_action" and card.get("status") == "Agency record":
        title = f"{card['agency']} publishes an order" if str(detail).lower().startswith("order ") else "Agency record published"
    if kind == "product_recall" and card.get("heading") == "Reason for recall":
        title = title.split(", Manufactured by:")[0]
        if detail:
            detail = "Reason for recall: " + detail
    return title, detail


def render_landscape(card, payload):
    image = Image.new("RGB", (1600, 900), PAPER)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1599, 14), fill="#EBBB45")
    draw.rectangle((70, 54, 148, 121), fill=GOLD)
    _block(draw, "PG", (70, 54, 78, 67), 38, face=SERIF, align="center")
    _block(draw, "PoliticsGram", (169, 52, 460, 71), 46, face=BOLD)
    _block(draw, "politicsgram.com", (955, 52, 575, 71), 41, face=BOLD, color=TEAL, align="right")
    draw.line((70, 155, 1530, 155), fill=RULE, width=3)
    vote = "chamber" in card
    width = 735 if vote else 832
    tag = card["issue"]
    if vote and card.get("bill"):
        tag = f"{card['agency']}  /  {card['bill']}"
    _block(draw, tag.upper(), (70, 184, width, 64), 39, face=BOLD, color=TEAL)
    title, detail = _copy(card, payload["event_type"])
    _block(draw, title, (68, 258, width, 243), 91, face=SERIF, lines=4, minimum=42)
    if detail and detail != title:
        _block(draw, detail, (70, 514, width, 156), 39, lines=4, minimum=31, color=SLATE)
    source = card.get("agency") or payload.get("source_label") or "Public record"
    try:
        day = date.fromisoformat(str(payload.get("occurred_at"))[:10])
        stamp = f"{day:%b} {day.day}, {day.year}"
    except ValueError:
        stamp = ""
    period = stamp if vote else card.get("period") or stamp
    ref = card.get("filing") if vote else source
    credit = "   \u00b7   ".join(dict.fromkeys(str(v) for v in (period, ref) if v))
    _block(draw, credit, (70, 680, width, 72), 31, face=BOLD, color=SLATE, lines=2)
    if vote:
        _vote(draw, card["counts"])
    else:
        draw.rounded_rectangle((945, 205, 1530, 736), radius=25, fill="#F6E8B8")
        draw.line((985, 470, 1490, 470), fill="#D7BC69", width=3)
        for i, (value, label) in enumerate(_facts(card)):
            y = 222 + i * 261
            _block(draw, value, (968, y, 539, 135), 88, face=BOLD, minimum=31,
                   color=TEAL if not i else INK, align="center", lines=3)
            _block(draw, label, (968, y+137, 539, 96), 37, lines=3, align="center", minimum=25)
    _horizon(draw)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
