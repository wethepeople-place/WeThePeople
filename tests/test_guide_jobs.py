"""Regression coverage for Civic Guide access to current federal jobs."""

from routers import guide
from services import guide_tools


def _jobs():
    return [
        {
            "control_number": "102",
            "position_title": "Public Health Analyst",
            "organization_name": "Centers for Disease Control and Prevention",
            "department_name": "Department of Health and Human Services",
            "location": "Rockville, Maryland",
            "start_date": "2026-12-03T00:00:00.0000",
            "end_date": "2026-12-08",
            "qualifications": "Public health program experience.",
            "url": "https://www.usajobs.gov/job/102",
        },
        {
            "control_number": "101",
            "position_title": "Registered Nurse",
            "organization_name": "Veterans Health Administration",
            "department_name": "Department of Veterans Affairs",
            "location": "Baltimore, Maryland",
            "start_date": "2026-12-04",
            "end_date": "2026-12-06",
            "qualifications": "Active nursing license.",
            "url": "https://www.usajobs.gov/job/101",
        },
        {
            "control_number": "103",
            "position_title": "Economist",
            "organization_name": "Bureau of Labor Statistics",
            "department_name": "Department of Labor",
            "location": "Washington, District of Columbia",
            "start_date": "2026-12-04",
            "end_date": "2026-12-12",
            "qualifications": "Economics coursework.",
            "url": "https://www.usajobs.gov/job/103",
        },
    ]


def test_jobs_tool_is_available_to_civic_guide():
    schema_names = {
        item["function"]["name"] for item in guide_tools.GUIDE_TOOL_SCHEMAS
    }

    assert "search_federal_jobs" in schema_names
    assert guide_tools._TOOL_HANDLERS["search_federal_jobs"] is guide_tools.search_federal_jobs


def test_jobs_tool_reuses_topic_service_and_returns_official_links(monkeypatch):
    calls = []

    def fake_search(issue_slug, issue_title, *, limit, searcher):
        calls.append((issue_slug, issue_title, limit, searcher))
        return {
            "total": 3,
            "jobs": _jobs(),
            "selection": "topic-relevance",
        }

    monkeypatch.setattr(guide_tools, "search_issue_jobs", fake_search)

    result = guide_tools.search_federal_jobs(
        query="",
        topic="health",
        location="Maryland",
        sort="closing",
        limit=2,
    )

    assert calls[0][0] == "health-care-reform"
    assert result["jobs_path"] == "/jobs?topic=health-care-reform"
    assert [job["control_number"] for job in result["jobs"]] == ["101", "102"]
    assert result["jobs"][0]["source_url"] == "https://www.usajobs.gov/job/101"
    assert result["sources"][0]["url"].startswith("https://www.usajobs.gov/job/")


def test_jobs_tool_filters_a_role_within_a_topic(monkeypatch):
    monkeypatch.setattr(
        guide_tools,
        "search_issue_jobs",
        lambda *args, **kwargs: {
            "total": 3,
            "jobs": _jobs(),
            "selection": "topic-relevance",
        },
    )

    result = guide_tools.search_federal_jobs(
        query="nurse",
        topic="health",
        location="",
        sort="newest",
        limit=5,
    )

    assert [job["position_title"] for job in result["jobs"]] == ["Registered Nurse"]


def test_jobs_results_create_safe_site_link_and_short_bullet_answer():
    result = {
        "jobs": _jobs()[:2],
        "jobs_path": "/jobs?topic=health-care-reform",
    }

    links = guide._evidence_links("Show me health jobs", [result])
    formatted = guide._format_verified_tool_result(
        [result],
        {
            "https://www.usajobs.gov/job/102": "USAJOBS — Public Health Analyst",
            "https://www.usajobs.gov/job/101": "USAJOBS — Registered Nurse",
        },
    )

    assert links[0] == {
        "path": "/jobs?topic=health-care-reform",
        "label": "Browse matching federal jobs",
    }
    assert guide._normalise_action({
        "type": "navigate",
        "path": "/jobs?topic=health-care-reform",
        "label": "Browse jobs",
    })
    assert formatted["action"]["path"] == "/jobs?topic=health-care-reform"
    assert formatted["answer"].startswith("- Found 2 current public federal jobs.")
    assert "- Public Health Analyst" in formatted["answer"]
    assert "Posted 2026-12-03 · Closes 2026-12-08" in formatted["answer"]
    assert "T00:00:00" not in formatted["answer"]
    assert len(formatted["sources"]) == 2
