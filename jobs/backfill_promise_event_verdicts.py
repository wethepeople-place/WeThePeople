"""Refresh verdict snapshots on existing durable promise feed events."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.forecast_promise_system_events import audit_promise_event_verdicts


REVISION = "2026-12-16-promise-event-verdicts-v1"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Required safety acknowledgement")
    args = parser.parse_args()
    if not args.apply:
        raise SystemExit("Refusing to write without --apply")

    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        result = audit_promise_event_verdicts(db)
        db.commit()
        print(json.dumps({"revision": REVISION, **result}, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

