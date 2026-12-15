"""Publish approved creator videos when their scheduled time arrives."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal
from services.creator_video_publication import publish_due_creator_videos


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    with SessionLocal() as db:
        count = publish_due_creator_videos(db, limit=args.limit)
    print(f"Published {count} scheduled creator video(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
