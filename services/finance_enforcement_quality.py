"""Public status for finance enforcement data.

The legacy finance importer searched broad Federal Register text and could
mistake reports, rule notices, and unrelated settlements for actions against
the tracked institution.  Keep the old table out of every public response
until direct regulator feeds are ingested and subject-verified.
"""

FINANCE_ENFORCEMENT_DATA_STATUS = "source_review"
FINANCE_ENFORCEMENT_SOURCE_NOTE = (
    "Finance enforcement records are temporarily unavailable while legacy "
    "Federal Register matches are replaced with subject-verified records "
    "from SEC, CFPB, OCC, Federal Reserve, FDIC, and DOJ sources."
)


def finance_enforcement_quarantine_payload(*, limit: int, offset: int = 0) -> dict:
    """Return a stable empty response without leaking unverified rows."""
    return {
        "total": 0,
        "total_penalties": 0,
        "limit": limit,
        "offset": offset,
        "actions": [],
        "data_status": FINANCE_ENFORCEMENT_DATA_STATUS,
        "source_note": FINANCE_ENFORCEMENT_SOURCE_NOTE,
    }

