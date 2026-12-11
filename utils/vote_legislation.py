"""Helpers for recovering legislation references from roll-call records."""

from __future__ import annotations

import re
from typing import Any


def vote_bill_reference(vote: Any) -> tuple[int, str, int] | None:
    """Return (congress, bill_type, number) for current and legacy votes."""
    congress = getattr(vote, "related_bill_congress", None)
    bill_type = getattr(vote, "related_bill_type", None)
    bill_number = getattr(vote, "related_bill_number", None)
    metadata_value = getattr(vote, "metadata_json", None)
    metadata = metadata_value if isinstance(metadata_value, dict) else {}

    congress = congress or metadata.get("congress") or getattr(vote, "congress", None)
    bill_type = bill_type or metadata.get("legislationType")
    bill_number = bill_number or metadata.get("legislationNumber")

    if not (bill_type and bill_number):
        legislation_url = str(metadata.get("legislationUrl") or "")
        api_match = re.search(
            r"/bill/(\d+)/(hr|s|hjres|sjres|hconres|sconres|hres|sres)/(\d+)",
            legislation_url,
            re.I,
        )
        page_match = re.search(
            r"/(\d+)(?:st|nd|rd|th)-congress/(house|senate)-(bill|joint-resolution|concurrent-resolution|resolution)/(\d+)",
            legislation_url,
            re.I,
        )
        if api_match:
            congress, bill_type, bill_number = api_match.groups()
        elif page_match:
            congress_text, chamber, measure, number = page_match.groups()
            prefixes = {
                ("house", "bill"): "hr",
                ("senate", "bill"): "s",
                ("house", "joint-resolution"): "hjres",
                ("senate", "joint-resolution"): "sjres",
                ("house", "concurrent-resolution"): "hconres",
                ("senate", "concurrent-resolution"): "sconres",
                ("house", "resolution"): "hres",
                ("senate", "resolution"): "sres",
            }
            congress = congress_text
            bill_type = prefixes[(chamber.lower(), measure.lower())]
            bill_number = number

    try:
        return int(congress), str(bill_type).upper(), int(bill_number)
    except (TypeError, ValueError):
        return None
