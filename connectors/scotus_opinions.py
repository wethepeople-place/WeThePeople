"""Official U.S. Supreme Court slip-opinion connector."""

from __future__ import annotations

from datetime import datetime
import hashlib
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


SCOTUS_ROOT = "https://www.supremecourt.gov"
USER_AGENT = {"User-Agent": "WeThePeople/1.0 (wethepeopleforus@gmail.com)"}


def _parse_date(value: str):
    cleaned = " ".join(str(value or "").split())
    for fmt in ("%m/%d/%y", "%m/%d/%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def parse_slip_opinions(html: str, *, term: int) -> list[dict[str, Any]]:
    """Parse the Court's official slip-opinion table.

    The table has changed CSS classes over time, so parsing is deliberately
    anchored on official PDF links and their containing row instead of style.
    """

    soup = BeautifulSoup(html, "lxml")
    opinions: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    term_fragment = f"/opinions/{int(term):02d}pdf/"
    for link in soup.find_all("a", href=True):
        href = str(link.get("href") or "").strip()
        lower = href.lower()
        if not lower.endswith(".pdf") or term_fragment not in lower:
            continue
        document_url = urljoin(SCOTUS_ROOT, href)
        if document_url in seen_urls:
            continue
        row = link.find_parent("tr")
        if row is None:
            continue
        cells = [" ".join(cell.get_text(" ", strip=True).split()) for cell in row.find_all(["td", "th"])]
        if len(cells) < 3:
            continue
        decision_date = next((_parse_date(cell) for cell in cells if _parse_date(cell)), None)
        if decision_date is None:
            continue
        docket = cells[1].strip() if len(cells) > 1 else ""
        case_name = cells[2].strip() if len(cells) > 2 else ""
        if not docket or not case_name:
            continue
        identity = hashlib.sha256(f"{term}|{docket}|{document_url}".encode("utf-8")).hexdigest()
        opinions.append({
            "identity": identity,
            "term": int(term),
            "docket_number": docket,
            "case_name": case_name,
            "decision_date": decision_date,
            "document_url": document_url,
        })
        seen_urls.add(document_url)
    return opinions


def fetch_slip_opinions(term: int, *, timeout: int = 30) -> list[dict[str, Any]]:
    url = f"{SCOTUS_ROOT}/opinions/slipopinion/{int(term):02d}"
    response = requests.get(url, headers=USER_AGENT, timeout=timeout)
    response.raise_for_status()
    return parse_slip_opinions(response.text, term=term)

