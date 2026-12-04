"""
USAJobs Connector — Federal Job Listings

Search federal job listings from data.usajobs.gov.

API docs: https://developer.usajobs.gov/API-Reference
Auth: Email + Authorization-Key header (free registration at developer.usajobs.gov)
"""

import html
import re
from typing import Any, Dict, Optional

import requests

from utils.logging import get_logger
from utils.secrets import get_secret

logger = get_logger(__name__)

USAJOBS_BASE = "https://data.usajobs.gov/api/Search"
USAJOBS_HISTORIC_BASE = "https://data.usajobs.gov/api/HistoricJoa"
USAJOBS_ANNOUNCEMENT_TEXT_BASE = "https://data.usajobs.gov/api/HistoricJoa/AnnouncementText"
TIMEOUT = 15

_BREAK_TAG = re.compile(r"</?(?:br|p|div|li|ul|ol|h[1-6])\b[^>]*>", re.IGNORECASE)
_HTML_TAG = re.compile(r"<[^>]+>")


def _plain_text(value: object) -> str:
    """Normalize USAJOBS' HTML-ish long text without rendering provider markup."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(item) for item in value if item)
    text = _BREAK_TAG.sub("\n", str(value))
    text = _HTML_TAG.sub("", text)
    text = html.unescape(text).replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip(" \t\n-•") for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def _yes_no(value: object) -> Optional[bool]:
    normalized = str(value or "").strip().lower()
    if normalized in {"y", "yes", "true", "1"}:
        return True
    if normalized in {"n", "no", "false", "0"}:
        return False
    return None


def _public_enrichment(control_numbers: list[str], headers: Dict[str, str]) -> tuple[dict, dict]:
    """Fetch bulk structured and long-text details for the selected announcements."""
    if not control_numbers:
        return {}, {}
    params = {"USAJOBSControlNumbers": ",".join(control_numbers)}
    try:
        historic_response = requests.get(
            USAJOBS_HISTORIC_BASE, params=params, headers=headers, timeout=TIMEOUT
        )
        historic_response.raise_for_status()
        text_response = requests.get(
            USAJOBS_ANNOUNCEMENT_TEXT_BASE, params=params, headers=headers, timeout=TIMEOUT
        )
        text_response.raise_for_status()
        historic_rows = historic_response.json().get("data", [])
        text_rows = text_response.json().get("data", [])
    except Exception as exc:
        # Search results remain useful if a secondary public endpoint is down.
        logger.warning("USAJobs detail enrichment unavailable: %s", exc)
        return {}, {}
    return (
        {str(row.get("usajobsControlNumber")): row for row in historic_rows},
        {str(row.get("usajobsControlNumber")): row for row in text_rows},
    )


def search_jobs(
    keyword: str = "",
    agency: Optional[str] = None,
    min_salary: Optional[int] = None,
    location: Optional[str] = None,
    limit: int = 25,
) -> Dict[str, Any]:
    """
    Search USAJobs for federal job listings.

    Args:
        keyword: Job title or keyword search
        agency: Agency subelement code
        min_salary: Minimum salary filter
        location: City or state
        limit: Max results (1-100)

    Returns:
        Dict with 'total' and 'jobs' list

    Raises:
        ValueError: If USAJobs API key is not configured
    """
    email = get_secret("USAJOBS_EMAIL")
    api_key = get_secret("USAJOBS_API_KEY")

    if not email or not api_key:
        raise ValueError("USAJobs email and API key are not configured. Register free at developer.usajobs.gov")

    # The public Jobs destination must never surface announcements that are
    # limited to current federal employees or another closed hiring path.
    # USAJOBS' Search API returns only active announcements; WhoMayApply keeps
    # that active set bounded to openings available to the general public.
    params: Dict[str, Any] = {
        "ResultsPerPage": min(limit, 100),
        "WhoMayApply": "public",
        "Fields": "Full",
    }
    if keyword.strip():
        params["Keyword"] = keyword.strip()
    if agency:
        params["Organization"] = agency
    if min_salary:
        params["RemunerationMinimumAmount"] = min_salary
    if location:
        params["LocationName"] = location.strip()

    headers = {
        "User-Agent": email,
        "Authorization-Key": api_key,
        "Host": "data.usajobs.gov",
    }

    try:
        resp = requests.get(USAJOBS_BASE, params=params, headers=headers, timeout=TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return {"total": 0, "jobs": []}
        logger.warning("USAJobs error: %s", e)
        return {"total": 0, "jobs": [], "error": str(e)}
    except Exception as e:
        logger.warning("USAJobs request error: %s", e)
        return {"total": 0, "jobs": [], "error": str(e)}

    search_result = data.get("SearchResult", {})
    total = int(search_result.get("SearchResultCountAll", 0))
    items = search_result.get("SearchResultItems", [])

    jobs = []
    for item in items:
        matched = item.get("MatchedObjectDescriptor", {})
        details = matched.get("UserArea", {}).get("Details", {}) or {}
        pos_loc = matched.get("PositionLocation", [{}])
        locations = [row.get("LocationName", "") for row in pos_loc if row.get("LocationName")]
        loc_name = matched.get("PositionLocationDisplay", "") or (locations[0] if locations else "")

        remun = matched.get("PositionRemuneration", [{}])
        salary_min = ""
        salary_max = ""
        if remun:
            salary_min = remun[0].get("MinimumRange", "")
            salary_max = remun[0].get("MaximumRange", "")
        salary_frequency = remun[0].get("Description", "") if remun else ""

        schedule = matched.get("PositionSchedule", [{}])
        schedule_type = schedule[0].get("Name", "") if schedule else ""
        appointment = matched.get("PositionOfferingType", [{}])
        appointment_type = appointment[0].get("Name", "") if appointment else ""
        who_may_apply = details.get("WhoMayApply", {}) or {}
        apply_uris = matched.get("ApplyURI", []) or []
        categories = matched.get("JobCategory", []) or []
        key_requirements = details.get("KeyRequirements", []) or []

        jobs.append({
            "control_number": str(item.get("MatchedObjectId", "")),
            "announcement_number": matched.get("PositionID", ""),
            "position_title": matched.get("PositionTitle", ""),
            "organization_name": matched.get("OrganizationName", ""),
            "department_name": matched.get("DepartmentName", ""),
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_frequency": salary_frequency,
            "location": loc_name,
            "locations": locations,
            "remote": "remote job" in loc_name.lower(),
            "pay_plan": matched.get("JobGrade", [{}])[0].get("Code", "") if matched.get("JobGrade") else "",
            "grade_low": details.get("LowGrade", ""),
            "grade_high": details.get("HighGrade", ""),
            "schedule_type": schedule_type,
            "appointment_type": appointment_type,
            "start_date": matched.get("PublicationStartDate", ""),
            "end_date": matched.get("ApplicationCloseDate", ""),
            "who_may_apply": who_may_apply.get("Name", ""),
            "job_categories": [
                {"name": row.get("Name", ""), "code": row.get("Code", "")}
                for row in categories
            ],
            "job_summary": _plain_text(details.get("JobSummary")),
            "major_duties": _plain_text(details.get("MajorDuties")),
            "qualifications": _plain_text(matched.get("QualificationSummary")),
            "education": _plain_text(details.get("Education")),
            "requirements": _plain_text(details.get("Requirements")),
            "key_requirements": [
                _plain_text(row.get("Name") if isinstance(row, dict) else row)
                for row in key_requirements
                if _plain_text(row.get("Name") if isinstance(row, dict) else row)
            ],
            "evaluations": _plain_text(details.get("Evaluations")),
            "required_documents": _plain_text(details.get("RequiredDocuments")),
            "benefits": _plain_text(details.get("Benefits")),
            "benefits_url": details.get("BenefitsUrl", ""),
            "how_to_apply": _plain_text(details.get("HowToApply")),
            "what_to_expect_next": _plain_text(details.get("WhatToExpectNext")),
            "other_information": _plain_text(details.get("OtherInformation")),
            "apply_url": apply_uris[0] if apply_uris else matched.get("PositionURI", ""),
            "url": matched.get("PositionURI", ""),
        })

    historic_by_id, text_by_id = _public_enrichment(
        [job["control_number"] for job in jobs if job["control_number"]], headers
    )
    for job in jobs:
        historic = historic_by_id.get(job["control_number"], {})
        announcement = text_by_id.get(job["control_number"], {})
        if historic:
            job.update({
                "announcement_number": historic.get("announcementNumber") or job["announcement_number"],
                "appointment_type": historic.get("appointmentType") or job["appointment_type"],
                "schedule_type": historic.get("workSchedule") or job["schedule_type"],
                "pay_plan": historic.get("payScale") or job["pay_plan"],
                "salary_frequency": historic.get("salaryType") or job["salary_frequency"],
                "travel_required": historic.get("travelRequirement") or "",
                "telework_eligible": _yes_no(historic.get("teleworkEligible")),
                "service_type": historic.get("serviceType") or "",
                "security_clearance": historic.get("securityClearance") or "",
                "who_may_apply": historic.get("whoMayApply") or job["who_may_apply"],
                "closing_type": historic.get("announcementClosingTypeDescription") or "",
                "grade_low": historic.get("minimumGrade") or job["grade_low"],
                "grade_high": historic.get("maximumGrade") or job["grade_high"],
                "promotion_potential": historic.get("promotionPotential") or "",
                "supervisory": _yes_no(historic.get("supervisoryStatus")),
                "drug_test_required": _yes_no(historic.get("drugTestRequired")),
                "relocation_reimbursed": _yes_no(historic.get("relocationExpensesReimbursed")),
                "openings": historic.get("totalOpenings") or "",
                "position_status": historic.get("positionOpeningStatus") or "",
                "hiring_paths": [
                    row.get("hiringPath", "") for row in historic.get("hiringPaths", [])
                    if row.get("hiringPath")
                ],
                "job_series": [
                    row.get("series", "") for row in historic.get("jobCategories", [])
                    if row.get("series")
                ],
            })
        else:
            job.update({
                "travel_required": "", "telework_eligible": None, "service_type": "",
                "security_clearance": "", "closing_type": "", "promotion_potential": "",
                "supervisory": None, "drug_test_required": None,
                "relocation_reimbursed": None, "openings": "", "position_status": "",
                "hiring_paths": [], "job_series": [],
            })
        if announcement:
            job.update({
                "job_summary": _plain_text(announcement.get("summary")) or job["job_summary"],
                "major_duties": _plain_text(
                    announcement.get("duties") or announcement.get("majorDutiesList")
                ) or job["major_duties"],
                "requirements": _plain_text(
                    announcement.get("requirementsConditionsOfEmployment")
                    or announcement.get("requirements")
                ) or job["requirements"],
                "qualifications": _plain_text(announcement.get("requirementsQualifications")) or job["qualifications"],
                "education": _plain_text(announcement.get("requirementsEducation")) or job["education"],
                "required_documents": _plain_text(announcement.get("requiredDocuments")) or job["required_documents"],
                "how_to_apply": _plain_text(announcement.get("howToApply")) or job["how_to_apply"],
                "what_to_expect_next": _plain_text(announcement.get("howToApplyNextSteps")) or job["what_to_expect_next"],
                "evaluations": _plain_text(announcement.get("evaluations")) or job["evaluations"],
                "benefits": _plain_text(announcement.get("benefits")) or job["benefits"],
                "benefits_url": announcement.get("benefitsURL") or job["benefits_url"],
                "other_information": _plain_text(announcement.get("otherInformation")) or job["other_information"],
                "video_url": announcement.get("videoURL") or "",
            })
        else:
            job["video_url"] = ""

    return {"total": total, "jobs": jobs}


