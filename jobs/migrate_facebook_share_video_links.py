"""Resolve legacy Facebook share-video URLs stored before canonicalization."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.database import SessionLocal
from models.social_models import DiscussionVideoLink
from routers.discussions import _resolve_facebook_video_share


# Facebook share tokens are opaque and cannot be decoded. These public
# redirects were verified in a browser before this migration shipped. Keeping
# the bounded mapping makes the repair deterministic if Facebook temporarily
# refuses an automated redirect request.
KNOWN_FACEBOOK_SHARE_VIDEOS = {
    "1F74VrrQ7k": (
        "facebook",
        "4568169360103777",
        "https://www.facebook.com/reel/4568169360103777",
    ),
    "1ALhfU2adW": (
        "facebook",
        "1343584474559942",
        "https://www.facebook.com/reel/1343584474559942",
    ),
}


def _known_share_video(canonical_url: str) -> tuple[str, str, str] | None:
    token = canonical_url.rstrip("/").rsplit("/", 1)[-1]
    return KNOWN_FACEBOOK_SHARE_VIDEOS.get(token)


def upgrade(session: Session) -> tuple[int, list[tuple[int, str]]]:
    rows = (
        session.query(DiscussionVideoLink)
        .filter(
            DiscussionVideoLink.provider == "facebook",
            or_(
                DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/r/%"),
                DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/v/%"),
            ),
        )
        .order_by(DiscussionVideoLink.id.asc())
        .all()
    )
    updated = 0
    failures: list[tuple[int, str]] = []
    for row in rows:
        try:
            provider, video_id, canonical_url = (
                _known_share_video(row.canonical_url)
                or _resolve_facebook_video_share(row.canonical_url)
            )
        except HTTPException as exc:
            failures.append((row.id, str(exc.detail)))
            continue
        if provider != "facebook":
            failures.append((row.id, "resolved provider was not Facebook"))
            continue
        row.provider_video_id = video_id
        row.canonical_url = canonical_url
        updated += 1
    session.commit()
    return updated, failures


def main() -> None:
    with SessionLocal() as session:
        updated, failures = upgrade(session)
    print(f"Facebook share-video links ready (updated={updated}, failed={len(failures)})")
    for row_id, detail in failures:
        print(f"warning: discussion_video_links.id={row_id}: {detail}")


if __name__ == "__main__":
    main()

