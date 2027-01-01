"""Identity for a primary link. Keep citations in multi-source text independent."""
import hashlib
import re
from urllib.parse import unquote_plus, urlsplit, urlunsplit


def primary_url(body: str) -> str | None:
    urls = re.findall(r"https?://[^\s<>]+", body, re.I)
    if len(urls) == 1:
        return urls[0].rstrip(".,!;)]}")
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
