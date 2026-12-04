from unittest.mock import Mock, patch

from connectors.usajobs import (
    USAJOBS_ANNOUNCEMENT_TEXT_BASE,
    USAJOBS_BASE,
    USAJOBS_HISTORIC_BASE,
    search_jobs,
)


def test_search_jobs_requests_only_current_public_announcements():
    search_response = Mock()
    search_response.raise_for_status.return_value = None
    search_response.json.return_value = {
        "SearchResult": {
            "SearchResultCountAll": 1,
            "SearchResultItems": [
                {
                    "MatchedObjectId": "123",
                    "MatchedObjectDescriptor": {
                        "PositionID": "DOL-2026-123",
                        "PositionTitle": "Program Analyst",
                        "OrganizationName": "Department of Labor",
                        "DepartmentName": "Department of Labor",
                        "PositionLocation": [{"LocationName": "Washington, DC"}],
                        "PositionRemuneration": [
                            {"MinimumRange": "80000", "MaximumRange": "110000", "Description": "Per Year"}
                        ],
                        "PositionSchedule": [{"Name": "Full-time"}],
                        "PositionOfferingType": [{"Name": "Permanent"}],
                        "JobGrade": [{"Code": "GS"}],
                        "ApplyURI": ["https://www.usajobs.gov/apply/123"],
                        "QualificationSummary": "One year of specialized experience.",
                        "UserArea": {"Details": {
                            "JobSummary": "Support <strong>public programs</strong>.",
                            "MajorDuties": "<ul><li>Analyze programs</li><li>Write reports</li></ul>",
                            "WhoMayApply": {"Name": "The public"},
                            "LowGrade": "12",
                            "HighGrade": "13",
                        }},
                        "PublicationStartDate": "2026-12-01",
                        "ApplicationCloseDate": "2026-12-15",
                        "PositionURI": "https://www.usajobs.gov/job/123",
                    }
                }
            ],
        }
    }
    historic_response = Mock()
    historic_response.raise_for_status.return_value = None
    historic_response.json.return_value = {"data": [{
        "usajobsControlNumber": 123,
        "payScale": "GS",
        "travelRequirement": "Occasional travel",
        "teleworkEligible": "Y",
        "securityClearance": "Secret",
        "promotionPotential": "14",
        "drugTestRequired": "Y",
        "relocationExpensesReimbursed": "N",
        "totalOpenings": "2",
        "hiringPaths": [{"hiringPath": "The public"}],
        "jobCategories": [{"series": "0343"}],
    }]}
    text_response = Mock()
    text_response.raise_for_status.return_value = None
    text_response.json.return_value = {"data": [{
        "usajobsControlNumber": 123,
        "duties": "<p>Analyze programs.</p><p>Brief leadership.</p>",
        "requirementsConditionsOfEmployment": "Must be a U.S. citizen.",
        "requirementsQualifications": "One year of specialized experience.",
        "requirementsEducation": "Education may not be substituted.",
        "requiredDocuments": "Resume and transcripts.",
        "howToApply": "Apply through USAJOBS.",
        "howToApplyNextSteps": "The agency will review applications.",
        "benefitsURL": "https://www.usajobs.gov/Help/working-in-government/benefits/",
    }]}

    with (
        patch("connectors.usajobs.get_secret", side_effect=["owner@example.com", "secret"]),
        patch(
            "connectors.usajobs.requests.get",
            side_effect=[search_response, historic_response, text_response],
        ) as request,
    ):
        result = search_jobs(limit=500)

    assert request.call_count == 3
    request.assert_any_call(
        USAJOBS_BASE,
        params={"ResultsPerPage": 100, "WhoMayApply": "public", "Fields": "Full"},
        headers={
            "User-Agent": "owner@example.com",
            "Authorization-Key": "secret",
            "Host": "data.usajobs.gov",
        },
        timeout=15,
    )
    request.assert_any_call(
        USAJOBS_HISTORIC_BASE,
        params={"USAJOBSControlNumbers": "123"},
        headers={
            "User-Agent": "owner@example.com",
            "Authorization-Key": "secret",
            "Host": "data.usajobs.gov",
        },
        timeout=15,
    )
    request.assert_any_call(
        USAJOBS_ANNOUNCEMENT_TEXT_BASE,
        params={"USAJOBSControlNumbers": "123"},
        headers={
            "User-Agent": "owner@example.com",
            "Authorization-Key": "secret",
            "Host": "data.usajobs.gov",
        },
        timeout=15,
    )
    assert result["total"] == 1
    job = result["jobs"][0]
    assert job["url"] == "https://www.usajobs.gov/job/123"
    assert job["apply_url"] == "https://www.usajobs.gov/apply/123"
    assert job["salary_min"] == "80000"
    assert job["salary_frequency"] == "Per Year"
    assert job["major_duties"] == "Analyze programs.\nBrief leadership."
    assert job["telework_eligible"] is True
    assert job["security_clearance"] == "Secret"
    assert job["promotion_potential"] == "14"
    assert job["drug_test_required"] is True
    assert job["relocation_reimbursed"] is False
    assert job["openings"] == "2"
    assert job["job_series"] == ["0343"]
    assert job["required_documents"] == "Resume and transcripts."
    assert job["what_to_expect_next"] == "The agency will review applications."


