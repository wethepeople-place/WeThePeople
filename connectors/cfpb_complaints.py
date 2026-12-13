"""CFPB Consumer Complaint Database connector."""

from __future__ import annotations

from datetime import date
import time
from typing import Any, Dict

import requests

from utils.logging import get_logger


logger = get_logger(__name__)
CFPB_BASE = "https://www.consumerfinance.gov/data-research/consumer-complaints/search/api/v1/"
POLITE_DELAY = 1.0


def _date_param(value: date | str | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, date) else str(value)[:10]


def fetch_complaints(
    company_name: str,
    size: int = 10000,
    *,
    date_received_min: date | str | None = None,
    date_received_max: date | str | None = None,
) -> Dict[str, Any]:
    """Fetch a bounded set of complaints for one exact CFPB company name."""

    params = {
        "company": company_name,
        "size": size,
        "sort": "created_date_desc",
        "no_aggs": "true",
    }
    if date_received_min is not None:
        params["date_received_min"] = _date_param(date_received_min)
    if date_received_max is not None:
        params["date_received_max"] = _date_param(date_received_max)

    try:
        time.sleep(POLITE_DELAY)
        response = requests.get(CFPB_BASE, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        logger.error("CFPB complaints fetch failed for '%s': %s", company_name, exc)
        return {"complaints": [], "total": 0}

    hits = data.get("hits", {})
    total = hits.get("total", {})
    total_count = total.get("value", 0) if isinstance(total, dict) else total
    complaints = []
    for hit in hits.get("hits", []):
        source = hit.get("_source", {})
        complaint_id = source.get("complaint_id")
        if not complaint_id:
            continue
        complaints.append({
            "complaint_id": str(complaint_id),
            "date_received": source.get("date_received"),
            "product": source.get("product"),
            "sub_product": source.get("sub_product"),
            "issue": source.get("issue"),
            "sub_issue": source.get("sub_issue"),
            "company_response": source.get("company_response"),
            "timely_response": source.get("timely"),
            "consumer_disputed": source.get("consumer_disputed"),
            "complaint_narrative": source.get("complaint_what_happened"),
            "state": source.get("state"),
        })
    logger.info("CFPB complaints '%s': %d fetched of %d total", company_name, len(complaints), total_count)
    return {"complaints": complaints, "total": total_count}

