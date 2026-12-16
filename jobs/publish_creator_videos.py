"""Publish approved creator videos when their scheduled time arrives."""

from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal
from services.creator_video_ai_moderation import (
    moderate_creator_video,
    pending_creator_video_review_ids,
    recover_stale_creator_video_reviews,
    restore_creator_video_review,
)
from services.creator_video_publication import publish_due_creator_videos


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _spawn_context():
    return multiprocessing.get_context("spawn")


def _run_review_with_deadline(upload_id: str, *, timeout_seconds: int) -> bool:
    """Run one provider review in a killable process with a wall-clock deadline."""
    process = _spawn_context().Process(target=moderate_creator_video, args=(upload_id,))
    process.start()
    process.join(timeout_seconds)
    timed_out = process.is_alive()
    if timed_out:
        process.terminate()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join(5)
    if timed_out or process.exitcode != 0:
        reason = (
            "Automated safety review timed out; waiting for human review or retry."
            if timed_out
            else "Automated safety review unavailable; waiting for human review or retry."
        )
        restore_creator_video_review(upload_id, reason)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    recovered = recover_stale_creator_video_reviews()
    review_ids = pending_creator_video_review_ids(limit=1)
    reviewed = 0
    timeout_seconds = _positive_int("WTP_CREATOR_VIDEO_REVIEW_TIMEOUT_SECONDS", 180)
    for upload_id in review_ids:
        _run_review_with_deadline(upload_id, timeout_seconds=timeout_seconds)
        reviewed += 1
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
