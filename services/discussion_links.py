"""Identity for a primary link. Keep citations in multi-source text independent."""
import hashlib
import re
from urllib.parse import unquote_plus, urlsplit, urlunsplit


def primary_url(body: str) -> str | None:
    urls = re.findall(r"https?://[^\s<>]+", body, re.I)
    if len(urls) == 1:
        return urls[0].rstrip(".,!;)]}")
    return None


def reddit_post(url: str) -> tuple[str, str, str] | None:
    """Keep opaque share tokens case-sensitive and usable without a redirect lookup."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme != "https":
        return None
    host = parsed.netloc.lower()
    if host in {"redd.it", "www.redd.it"}:
        post = re.fullmatch(r"/([a-zA-Z0-9]{3,16})/?", parsed.path)
    elif host in {"reddit.com", "www.reddit.com", "old.reddit.com", "m.reddit.com"}:
        share = re.fullmatch(r"/r/([a-zA-Z0-9_]{1,32})/s/([a-zA-Z0-9]{5,64})/?", parsed.path)
        if share:
            return "reddit", "share:" + share[2], f"https://www.reddit.com/r/{share[1]}/s/{share[2]}"
        post = re.fullmatch(r"/(?:r/[a-zA-Z0-9_]{1,32}/)?comments/([a-zA-Z0-9]{3,16})(?:/[^/\s]+)?/?", parsed.path)
    else:
        return None
    if post:
        post_id = post[1].lower()
        if re.fullmatch(r"/r/\w+/comments/[a-zA-Z0-9]+/[a-zA-Z0-9_-]+/?", parsed.path):
            return "reddit", post_id, "https://www.reddit.com" + parsed.path.rstrip("/") + "/"
        return "reddit", post_id, f"https://www.reddit.com/comments/{post_id}/"
    return None


def url_key(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().removeprefix("www.")
    except ValueError:
        return None
    if not host or host in {"politicsgram.com", "wethepeople.place"}:
        return None
    reddit = reddit_post(url)
    if reddit:
        return "reddit:" + reddit[1]
    if host in {"x.com", "twitter.com", "mobile.twitter.com"}:
        match = re.fullmatch(r"/[^/]+/status/([0-9]{5,30})/?", parsed.path)
        if match:
            return "x:" + match[1]
    # Keep resource-specific parameters, including article IDs, in order.
    query = "&".join(part for part in parsed.query.split("&")
                     if not unquote_plus(part.partition("=")[0]).lower().startswith("utm_")
                     and unquote_plus(part.partition("=")[0]).lower() not in {"fbclid", "gclid", "msclkid"})
    canonical = urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path or "/", query, parsed.fragment))
    return "url:" + hashlib.sha256(canonical.encode()).hexdigest()
