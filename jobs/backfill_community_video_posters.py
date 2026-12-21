"""Warm persistent poster derivatives for existing community videos."""

import argparse
from concurrent.futures import ThreadPoolExecutor

from models.database import SessionLocal
from models.social_models import DiscussionVideoLink
from routers.videos import cache_community_video_poster


def backfill(limit: int = 100, workers: int = 4) -> tuple[int, int]:
    with SessionLocal() as db:
        post_ids = [
            post_id
            for post_id, in (
                db.query(DiscussionVideoLink.post_id)
                .filter(
                    DiscussionVideoLink.provider.in_(("youtube", "tiktok", "facebook")),
                    DiscussionVideoLink.poster_data.is_(None),
                )
                .order_by(DiscussionVideoLink.created_at.desc(), DiscussionVideoLink.id.desc())
                .limit(limit)
                .all()
            )
        ]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(cache_community_video_poster, post_ids))
    cached = sum(bool(result) for result in results)
    failed = len(results) - cached
    return cached, failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    cached, failed = backfill(max(1, args.limit), max(1, min(8, args.workers)))
    print(f"community poster cache: cached={cached} failed={failed}")


if __name__ == "__main__":
    main()
