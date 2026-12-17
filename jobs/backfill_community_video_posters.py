"""Warm persistent poster derivatives for existing community videos."""

import argparse

import requests

from models.database import SessionLocal
from models.social_models import DiscussionVideoLink
from routers.videos import _cached_community_poster


def backfill(limit: int = 100) -> tuple[int, int]:
    cached = 0
    failed = 0
    with SessionLocal() as db:
        rows = (
            db.query(DiscussionVideoLink)
            .filter(
                DiscussionVideoLink.provider.in_(("youtube", "tiktok", "facebook")),
                DiscussionVideoLink.poster_data.is_(None),
            )
            .order_by(DiscussionVideoLink.created_at.desc(), DiscussionVideoLink.id.desc())
            .limit(limit)
            .all()
        )
        for row in rows:
            try:
                _cached_community_poster(db, row)
                cached += 1
            except (requests.RequestException, ValueError):
                db.rollback()
                failed += 1
    return cached, failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    cached, failed = backfill(max(1, args.limit))
    print(f"community poster cache: cached={cached} failed={failed}")


if __name__ == "__main__":
    main()
