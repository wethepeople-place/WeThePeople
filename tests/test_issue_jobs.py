from services.issue_jobs import search_issue_jobs


def test_jobs_topic_keeps_the_complete_current_public_search():
    calls = []

    def searcher(**kwargs):
        calls.append(kwargs)
        return {"total": 9759, "jobs": [{"url": "https://www.usajobs.gov/job/all"}]}

    result = search_issue_jobs(
        "jobs-unemployment",
        "Jobs & Unemployment",
        searcher=searcher,
    )

    assert calls == [{"limit": 12}]
    assert result["total"] == 9759
    assert result["selection"] == "all-current-public"


def test_feed_topic_combines_deduplicates_and_ranks_related_jobs():
    calls = []

    def searcher(**kwargs):
        calls.append(kwargs)
        if kwargs["keyword"] == "immigration":
            return {
                "total": 2,
                "jobs": [
                    {
                        "position_title": "Program Analyst",
                        "organization_name": "Department of Homeland Security",
                        "department_name": "Department of Homeland Security",
                        "location": "Washington, DC",
                        "url": "https://www.usajobs.gov/job/program",
                    },
                    {
                        "position_title": "Immigration Services Officer",
                        "organization_name": "U.S. Citizenship and Immigration Services",
                        "department_name": "Department of Homeland Security",
                        "location": "Multiple locations",
                        "url": "https://www.usajobs.gov/job/immigration",
                    },
                ],
            }
        return {
            "total": 2,
            "jobs": [
                {
                    "position_title": "Immigration Services Officer",
                    "organization_name": "U.S. Citizenship and Immigration Services",
                    "department_name": "Department of Homeland Security",
                    "location": "Multiple locations",
                    "url": "https://www.usajobs.gov/job/immigration",
                },
                {
                    "position_title": "Border Patrol Agent",
                    "organization_name": "Customs and Border Protection",
                    "department_name": "Department of Homeland Security",
                    "location": "Multiple locations",
                    "url": "https://www.usajobs.gov/job/border",
                },
            ],
        }

    result = search_issue_jobs("immigration", "Immigration", searcher=searcher)

    assert calls == [
        {"keyword": "immigration", "limit": 24},
        {"keyword": "border patrol", "limit": 24},
    ]
    assert [job["position_title"] for job in result["jobs"]] == [
        "Immigration Services Officer",
        "Border Patrol Agent",
        "Program Analyst",
    ]
    assert result["total"] == 3
    assert result["selection"] == "topic-relevance"


def test_hemp_cannabis_topic_uses_specific_public_job_searches():
    calls = []

    def searcher(**kwargs):
        calls.append(kwargs)
        return {"total": 0, "jobs": []}

    result = search_issue_jobs("hemp-cannabis", "Hemp & Cannabis", searcher=searcher)

    assert calls == [
        {"keyword": "hemp", "limit": 24},
        {"keyword": "cannabis policy", "limit": 24},
    ]
    assert result["selection"] == "topic-relevance"


