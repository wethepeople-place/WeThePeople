"""Import published PoliticsGram photo cards only. Buffer access is query-only."""
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image

API = "https://api.buffer.com"
FEED = "https://api.politicsgram.com/feed/government/"
QUERY = """query Gallery($org: OrganizationId!, $channel: ChannelId!) {
  posts(first: 50, input: {organizationId: $org, sort: [{field: dueAt, direction: desc}], filter: {channelIds: [$channel], status: [sent]}}) {
    edges { node { id channelId channelService status sentAt externalLink assets { source mimeType } } }
    pageInfo { hasNextPage endCursor }
  }
}"""
PILOT = "7724608606842260767"
# These cards were uploaded before the renderer embedded public IDs.
LEGACY = {
    "7494d70e8057ba22be75128f242f9ecfccb3641a111fe387361e0fc6570bb478":
        "bill-action:1349183a9053ccc333d35752c6fa24dca021dd482bd8a481fbfd57136d16b7ac",
    "92175ced95881f34e128d1654706b2f3f9a1007a1a239c68662ef8fcdfd7f54d":
        "contract:7a5509e7b5da5cac4e2ebe11e6bad096552465f94f2bf9b211f6d875030a2a87",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def sent(key, org, channel):
    body = json.dumps({"query": QUERY, "variables": {"org": org, "channel": channel}})
    req = Request(API, body.encode(), {"Authorization": "Bearer " + key,
                  "Content-Type": "application/json", "User-Agent": "PoliticsGram-Gallery/1"})
    with build_opener(NoRedirect).open(req, timeout=20) as res:
        result = json.load(res)
    if result.get("errors"):
        raise ValueError("Buffer query failed")
    return [e["node"] for e in result["data"]["posts"]["edges"]]


def fetch(url):
    with build_opener(NoRedirect).open(url, timeout=18) as res:
        data = res.read(5_000_001)
    if len(data) > 5_000_000:
        raise ValueError("Oversized image")
    return data


def match_card(source):
    # Do not send the Buffer credential to media hosts or follow redirects.
    if source.startswith(FEED) and source.endswith("/tiktok.jpg"):
        event = unquote(source[len(FEED):-len("/tiktok.jpg")])
        if ":" not in event or len(event) > 512 or source != FEED + quote(event, safe="") + "/tiktok.jpg":
            raise ValueError("Invalid image path")
    elif source.startswith("https://buffer-media-uploads.s3.amazonaws.com/"):
        event = None
    else:
        raise ValueError("Unrecognized image source")
    data = fetch(source)
    with Image.open(BytesIO(data)) as image:
        if image.format != "JPEG" or image.size != (1080, 1920):
            raise ValueError("Wrong attachment")
        comment = image.info.get("comment", b"")
        image.load()
    legacy = LEGACY.get(hashlib.sha256(data).hexdigest())
    if legacy:
        return legacy, data
    if not event and comment.startswith(b"politicsgram:"):
        event = comment[len(b"politicsgram:"):].decode()
    if not event or len(event) > 512 or ":" not in event:
        raise ValueError("Missing event")
    canonical = FEED + quote(event, safe="") + "/tiktok.jpg"
    if source != canonical and data != fetch(canonical):
        raise ValueError("Cannot verify photo against public record")
    return event, data


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def collect(folder, channel, posts):
    path = folder / "confirmed.json"
    rows = json.loads(path.read_bytes()) if path.exists() else {}
    failures = 0
    for p in posts:
        if (p.get("channelId") != channel or p.get("channelService") != "tiktok"
                or p.get("status") != "sent" or not p.get("sentAt")):
            continue
        url = (p.get("externalLink") or "").split("?")[0]
        match = re.fullmatch(r"https://(?:www\.)?tiktok\.com/@politicsgram/(?:photo|video)/([0-9]{10,25})/?", url)
        if not match or match[1] == PILOT or match[1] in rows:
            continue
        assets = p.get("assets") or []
        if len(assets) != 1 or assets[0].get("mimeType") != "image/jpeg":
            continue
        try:
            date = datetime.fromisoformat(p["sentAt"])
            if date.tzinfo is None or date > datetime.now(timezone.utc):
                continue
            event, data = match_card(assets[0]["source"])
            if event == "roll-call:119:2:senate:317":
                continue
            save(folder / (match[1] + ".jpg"), data)
            rows[match[1]] = {"event": event, "url": url, "date": date.astimezone(timezone.utc).isoformat()}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print("Deferred photo", match[1], type(exc).__name__)
            failures += 1
    save(path, json.dumps(rows).encode())
    print("Buffer sent", len(posts), "mapped", len(rows), "deferred", failures)
    return failures


if __name__ == "__main__":
    key = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "buffer").read_text().strip()
    channel = os.environ["BUFFER_TIKTOK"]
    posts = sent(key, os.environ["BUFFER_ORG"], channel)
    if collect(Path(os.environ["STATE_DIRECTORY"]), channel, posts):
        raise SystemExit(1)
