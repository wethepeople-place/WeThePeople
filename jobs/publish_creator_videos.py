"""Publish approved creator videos when their scheduled time arrives."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal
from services.creator_video_ai_moderation import (
    process_pending_creator_video_reviews,
    recover_stale_creator_video_reviews,
)
from services.creator_video_publication import publish_due_creator_videos


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    recovered = recover_stale_creator_video_reviews()
    reviewed = process_pending_creator_video_reviews(limit=min(max(args.limit, 1), 10))
    with SessionLocal() as db:
        count = publish_due_creator_videos(db, limit=args.limit)
    print(
        f"Recovered {recovered} stale creator review(s); "
        f"processed {reviewed} pending transcript review(s); "
        f"published {count} scheduled creator video(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
