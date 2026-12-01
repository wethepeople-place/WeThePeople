from unittest.mock import Mock, patch

from connectors.usajobs import USAJOBS_BASE, search_jobs


def test_search_jobs_requests_only_current_public_announcements():
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "SearchResult": {
            "SearchResultCountAll": 1,
            "SearchResultItems": [
                {
                    "MatchedObjectDescriptor": {
                        "PositionTitle": "Program Analyst",
                        "OrganizationName": "Department of Labor",
                        "DepartmentName": "Department of Labor",
                        "PositionLocation": [{"LocationName": "Washington, DC"}],
                        "PositionRemuneration": [
                            {"MinimumRange": "80000", "MaximumRange": "110000"}
                        ],
                        "PositionSchedule": [{"Name": "Full-time"}],
                        "JobGrade": [{"Code": "13"}],
                        "PublicationStartDate": "2026-12-01",
                        "ApplicationCloseDate": "2026-12-15",
                        "PositionURI": "https://www.usajobs.gov/job/123",
                    }
                }
            ],
        }
    }

    with (
        patch("connectors.usajobs.get_secret", side_effect=["owner@example.com", "secret"]),
        patch("connectors.usajobs.requests.get", return_value=response) as request,
    ):
        result = search_jobs(limit=500)

    request.assert_called_once_with(
        USAJOBS_BASE,
        params={"ResultsPerPage": 100, "WhoMayApply": "public"},
        headers={
            "User-Agent": "owner@example.com",
            "Authorization-Key": "secret",
            "Host": "data.usajobs.gov",
        },
        timeout=15,
    )
    assert result["total"] == 1
    assert result["jobs"][0]["url"] == "https://www.usajobs.gov/job/123"
