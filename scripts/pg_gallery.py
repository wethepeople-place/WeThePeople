"""Read only confirmed Postiz and Buffer publications and atomically extend public galleries."""
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image

POSTS = "https://postiz-nzad.srv1883446.hstgr.cloud/api/public/v1/posts"
FEED = "https://api.politicsgram.com/feed/government/"
PATTERNS = {
    "instagram": r"https://(?:www\.)?instagram\.com/(?:politicsgramapp/)?p/([\w-]+)/?",
    "tiktok": r"https://(?:www\.)?tiktok\.com/@politicsgram/(photo|video)/([0-9]{10,25})/?",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url, key=None):
    headers = {"User-Agent": "PoliticsGram-Gallery/1"}
    if key:
        if not url.startswith(POSTS + "?"):
            raise ValueError("Unexpected destination")
        headers["Authorization"] = key
    with build_opener(NoRedirect).open(Request(url, headers=headers), timeout=20) as res:
        return res.read()


def ledger(path):
    if not path.is_file():
        return None, {}
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        targets = db.execute("SELECT id FROM pinned").fetchall()
        if len(targets) != 1:
            return None, {}
        rows = db.execute("SELECT post,event FROM mirrors WHERE post IS NOT NULL").fetchall()
        if len(dict(rows)) != len(rows):
            raise ValueError("Ambiguous post mapping")
        return targets[0][0], dict(rows)
    finally:
        db.close()


def confirmed(platform, binding, posts):
    target, events = binding
    for post in posts:
        if not target or post.get("state") != "PUBLISHED" or post.get("error"):
            continue
        if (post.get("integration") or {}).get("id") != target:
            continue
        event = events.get(post["id"])
        url = (post.get("releaseURL") or "").split("?")[0]
        match = re.fullmatch(PATTERNS[platform], url, re.ASCII)
        if event and match:
            yield event, match.groups()[-1], url, post["publishDate"]


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def preview(folder, platform, event, code, photo=None):
    base = FEED + quote(event, safe="")
    row = json.loads(get(base))
    if row["id"] != event:
        raise ValueError("Wrong event")
    title = row.get("card_title") or row["headline"]
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Missing title")
    ig = platform == "instagram"
    if ig:
        source = BytesIO(get(base + "/instagram.jpg"))
    else:
        source = photo or folder.parent / "pg-tiktok" / "cards" / (quote(event, safe="") + ".jpg")
    height = 1350 if ig else 1920
    with Image.open(source) as image:
        if image.format != "JPEG" or image.size != (1080, height):
            raise ValueError("Wrong portrait")
        for width in ([400, 600, 800] if ig else [360, 540, 720]):
            data = BytesIO()
            image.resize((width, width * height // 1080), Image.Resampling.LANCZOS).save(data, "WEBP", quality=85)
            save(folder / f"{platform}-{code}-{width}.webp", data.getvalue())
    return title[:250]


def sync(folder, platform, binding, posts):
    path = folder / (platform + ".json")
    rows = json.loads(path.read_bytes()) if path.exists() else []
    known = {r["code"] for r in rows}
    failures = 0
    incoming = [(e, c, u, d, None) for e, c, u, d in confirmed(platform, binding, posts)]
    if platform == "tiktok":
        receipts = folder.parent / "pg-buffer-gallery" / "confirmed.json"
        if receipts.is_file():
            for code, row in json.loads(receipts.read_bytes()).items():
                match = re.fullmatch(PATTERNS["tiktok"], row["url"], re.ASCII)
                if match and match[2] == code:
                    incoming.append((row["event"], code, row["url"], row["date"], receipts.parent / (code + ".jpg")))
    for event, code, url, date, photo in incoming:
        if code in known:
            continue
        try:
            title = preview(folder, platform, event, code, photo)
        except (OSError, ValueError, KeyError) as exc:
            print(platform, "preview deferred", type(exc).__name__)
            failures += 1
            continue
        rows.append(dict(code=code, event=event, title=title, url=url, date=date))
        known.add(code)
    rows.sort(key=lambda r: r["date"], reverse=True)
    save(path, json.dumps(rows).encode())
    print(platform, len(rows), "confirmed", failures, "deferred")
    return failures


def main():
    root = Path("/var/lib")
    folder = root / "pg-gallery"
    bindings = {p: ledger(root / ("pg-" + p) / (p + ".sqlite")) for p in PATTERNS}
    posts = []
    if any(events for _, events in bindings.values()):
        key = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "postiz").read_text().strip()
        now = datetime.now(timezone.utc)
        query = urlencode({"startDate": (now - timedelta(days=30)).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "endDate": now.isoformat(timespec="milliseconds").replace("+00:00", "Z")})
        try:
            posts = json.loads(get(POSTS + "?" + query, key))["posts"]
        except (OSError, ValueError, KeyError):
            # Buffer receipts can still reach the gallery during a Postiz outage.
            sync(folder, "tiktok", bindings["tiktok"], [])
            raise
    if sum(sync(folder, p, bindings[p], posts) for p in PATTERNS):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
