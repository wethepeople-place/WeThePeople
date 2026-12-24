"""Resolve legacy Facebook share-video URLs stored before canonicalization."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import inspect, or_, text
from sqlalchemy.orm import Session

from models.database import SessionLocal
from models.social_models import DiscussionVideoLink
from routers.discussions import _resolve_facebook_video_share

# These IDs were originally submitted through Facebook's /share/v/ route,
# but older resolver versions stored the redirected /reel/ URL. Keep the
# list bounded to verified standard-video shares so true Reels stay portrait.
KNOWN_STANDARD_FACEBOOK_VIDEO_IDS = {"4568169360103777"}
KNOWN_PORTRAIT_FACEBOOK_VIDEO_IDS = {
    "1197674469801264",
    "1829019772558547",
    "941678788305608",
}


def _ensure_frame_aspect(session: Session) -> int:
    """Upgrade the legacy SQLite schema before the ORM selects this model."""
    connection = session.connection()
    columns = {
        str(column["name"])
        for column in inspect(connection).get_columns(DiscussionVideoLink.__tablename__)
    }
    if "frame_aspect" not in columns:
        connection.execute(text(
            "ALTER TABLE discussion_video_links "
            "ADD COLUMN frame_aspect VARCHAR(10) NOT NULL DEFAULT 'landscape'"
        ))

    if "frame_ratio" not in columns:
        connection.execute(text("ALTER TABLE discussion_video_links ADD COLUMN frame_ratio FLOAT"))

    # Verified from Facebook's public player metadata, before any playback.
    connection.execute(text(
        "UPDATE discussion_video_links SET frame_ratio = 1280.0 / 720.0 "
        "WHERE provider = 'facebook' AND provider_video_id = '1114315878292327' AND frame_ratio IS NULL"
    ))

    parameters = {
        f"video_id_{index}": video_id
        for index, video_id in enumerate(sorted(KNOWN_PORTRAIT_FACEBOOK_VIDEO_IDS))
    }
    placeholders = ", ".join(f":{name}" for name in parameters)
    result = connection.execute(
        text(
            "UPDATE discussion_video_links SET frame_aspect = 'portrait' "
            "WHERE provider = 'facebook' AND frame_aspect != 'portrait' "
            f"AND provider_video_id IN ({placeholders})"
        ),
        parameters,
    )
    return max(int(result.rowcount or 0), 0)


def upgrade(session: Session) -> tuple[int, list[tuple[int, str]]]:
    updated = _ensure_frame_aspect(session)
    rows = (
        session.query(DiscussionVideoLink)
        .filter(
            DiscussionVideoLink.provider == "facebook",
            or_(
                DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/r/%"),
                DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/v/%"),
                DiscussionVideoLink.provider_video_id.in_(KNOWN_STANDARD_FACEBOOK_VIDEO_IDS),
            ),
        )
        .order_by(DiscussionVideoLink.id.asc())
        .all()
    )
    failures: list[tuple[int, str]] = []
    for row in rows:
        if row.provider_video_id in KNOWN_STANDARD_FACEBOOK_VIDEO_IDS:
            canonical_url = f"https://www.facebook.com/watch/?v={row.provider_video_id}"
            if row.canonical_url != canonical_url:
                row.canonical_url = canonical_url
                updated += 1
            continue
        try:
            provider, video_id, canonical_url = _resolve_facebook_video_share(row.canonical_url)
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

