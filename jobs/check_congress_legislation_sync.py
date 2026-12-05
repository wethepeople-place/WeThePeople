"""Fail when the production Congress legislation sync is stale or unhealthy.

Designed for a scheduled external monitor.  The report contains run counts and
timestamps but never database credentials or API keys.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal  # noqa: E402
from services.congress_sync_health import (  # noqa: E402
    DEFAULT_MAX_AGE_HOURS,
    congress_sync_health,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-age-hours", type=float, default=DEFAULT_MAX_AGE_HOURS)
    args = parser.parse_args()
    if args.max_age_hours <= 0:
        parser.error("--max-age-hours must be positive")

    with SessionLocal() as db:
        report = congress_sync_health(db, max_age_hours=args.max_age_hours)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["healthy"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
