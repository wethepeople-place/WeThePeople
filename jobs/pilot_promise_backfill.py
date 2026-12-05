"""Run a review-only official-site promise sourcing batch.

Examples:
    python jobs/pilot_promise_backfill.py --batch pilot5
    python jobs/pilot_promise_backfill.py --batch review25 --max-pages 6
    python jobs/pilot_promise_backfill.py --batch review25 --bioguide S000033

The command requires ``OPENROUTER_API_KEY`` and never writes to the promises
table.  Its only output is a JSON review artifact.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests  # noqa: E402

from services.promises.pilot_backfill import (  # noqa: E402
    PILOT_CANDIDATES,
    REVIEW_BATCH_CANDIDATES,
    OfficialSiteCrawler,
    build_review_artifact,
    extract_with_openrouter,
    load_current_members,
    write_review_artifact,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--batch",
        choices=("pilot5", "review25"),
        default="pilot5",
        help="Use the original five-member pilot or the balanced 25-member review batch",
    )
    parser.add_argument("--bioguide", action="append", default=[], help="Limit the selected batch to one or more Bioguide IDs")
    parser.add_argument("--max-pages", type=int, default=6, choices=range(1, 11))
    parser.add_argument("--model", default=os.getenv("PROMISE_BACKFILL_MODEL", "openai/gpt-4.1-mini"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("OPENROUTER_API_KEY is required", file=sys.stderr)
        return 2

    batch_candidates = PILOT_CANDIDATES if args.batch == "pilot5" else REVIEW_BATCH_CANDIDATES
    selected = list(batch_candidates)
    if args.bioguide:
        wanted = {value.upper() for value in args.bioguide}
        selected = [candidate for candidate in selected if candidate.bioguide_id in wanted]
        missing = wanted - {candidate.bioguide_id for candidate in selected}
        if missing:
            print(f"Unknown {args.batch} Bioguide IDs: {', '.join(sorted(missing))}", file=sys.stderr)
            return 2

    session = requests.Session()
    session.headers.update({"User-Agent": "WeThePeople Promise Research/1.0 (+https://wethepeople.place)"})
    members = load_current_members(session)
    crawler = OfficialSiteCrawler(session, delay_seconds=args.delay_seconds)

    def extractor(candidate, documents):
        return extract_with_openrouter(
            candidate,
            documents,
            api_key=api_key,
            model=args.model,
            session=session,
        )

    artifact = build_review_artifact(
        selected,
        current_members=members,
        crawler=crawler,
        extractor=extractor,
        model=args.model,
        max_pages=args.max_pages,
    )
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path("runtime_data") / "promise_backfill" / f"{args.batch}-{stamp}.json"
    write_review_artifact(artifact, output)

    print(f"Wrote {artifact['candidate_count']} candidates and {artifact['commitment_count']} commitments to {output}")
    for candidate in artifact["candidates"]:
        print(
            f"- {candidate['display_name']}: {len(candidate['commitments'])} accepted, "
            f"{len(candidate['rejected'])} rejected, {len(candidate['pages'])} pages"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


