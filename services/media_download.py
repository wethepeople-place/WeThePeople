"""Bounded HTTPS downloads for media providers with caller-supplied allowlists."""

import time
from collections.abc import Callable
from urllib.parse import urljoin

import requests


class _MediaSession(requests.Session):
    def resolve_redirects(self, *args, **kwargs):
        # Requests otherwise prepares the next request even with
        # allow_redirects=False, which can read the redirect response body.
        return iter(())


def download_media(
    url: str,
    *,
    validate_url: Callable[[str], str],
    max_bytes: int,
    content_types: frozenset[str],
    headers: dict[str, str],
    params: dict[str, str] | None = None,
    proxies: dict[str, str] | None = None,
    max_redirects: int = 3,
) -> tuple[bytes, str]:
    deadline = time.monotonic() + 12
    with _MediaSession() as session:
        session.trust_env = False
        for hop in range(max_redirects + 1):
            url = validate_url(url)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError("Media download timed out")
            with session.get(
                url,
                params=params if hop == 0 else None,
                headers=headers,
                proxies=proxies,
                allow_redirects=False,
                stream=True,
                timeout=(min(2, remaining), min(8, remaining)),
            ) as response:
                if response.is_redirect:
                    if hop == max_redirects:
                        raise ValueError("Media redirect limit exceeded")
                    url = urljoin(response.url, response.headers["Location"])
                    continue

                response.raise_for_status()
                media_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if response.status_code != 200 or media_type not in content_types:
                    raise ValueError("Unexpected media response")
                length = response.headers.get("Content-Length")
                if length is not None and not 0 <= int(length) <= max_bytes:
                    raise ValueError("Media response exceeds its size limit")
                content = bytearray()
                for chunk in response.iter_content(chunk_size=16_384):
                    if time.monotonic() >= deadline:
                        raise ValueError("Media download timed out")
                    if len(content) + len(chunk) > max_bytes:
                        raise ValueError("Media response exceeds its size limit")
                    content.extend(chunk)
                return bytes(content), media_type

    raise ValueError("Media download did not complete")
