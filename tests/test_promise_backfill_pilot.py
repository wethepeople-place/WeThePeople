import requests

from services.promises.pilot_backfill import (
    PILOT_CANDIDATES,
    REVIEW_BATCH_CANDIDATES,
    OfficialSiteCrawler,
    PilotCandidate,
    SourceDocument,
    build_review_artifact,
    content_hash,
    validate_commitments,
)


HOME = """
<html><body><nav><a href='/contact'>Contact</a></nav>
<a href='/issues'>Issues</a><a href='/news/legislation-update'>Votes and legislation</a>
<a href='https://elsewhere.example/issues'>Other</a>
</body></html>
"""

ISSUES = """
<html><head><title>Issues</title></head><body><main>
<h1>Issues</h1><p>Our work focuses on health care and clean water for every family.</p>
<a href='/issues/health-care'>Health Care</a>
<a href='/issues/clean-water'>Clean Water</a>
""" + ("<p>Policy overview and constituent information.</p>" * 35) + "</main></body></html>"

HEALTH = """
<html><head><title>Health Care</title></head><body><main><h1>Health Care</h1>
<p>I will fight to lower prescription drug prices and protect Medicare.</p>
""" + ("<p>Affordable care should be available in every community.</p>" * 35) + "</main></body></html>"

WATER = """
<html><head><title>Clean Water</title></head><body><main><h1>Clean Water</h1>
<p>I support permanent funding to remove lead pipes from drinking water systems.</p>
""" + ("<p>Clean water infrastructure protects families and communities.</p>" * 35) + "</main></body></html>"


def test_review_batch_is_25_unique_members_and_preserves_original_pilot():
    assert len(PILOT_CANDIDATES) == 5
    assert len(REVIEW_BATCH_CANDIDATES) == 25

    pilot_ids = {candidate.bioguide_id for candidate in PILOT_CANDIDATES}
    review_ids = [candidate.bioguide_id for candidate in REVIEW_BATCH_CANDIDATES]
    person_ids = [candidate.person_id for candidate in REVIEW_BATCH_CANDIDATES]

    assert pilot_ids.issubset(review_ids)
    assert len(set(review_ids)) == 25
    assert len(set(person_ids)) == 25
    assert all(person_ids)


def test_crawler_discovers_only_official_issue_pages():
    pages = {
        "https://member.house.gov": HOME,
        "https://member.house.gov/issues": ISSUES,
        "https://member.house.gov/issues/health-care": HEALTH,
        "https://member.house.gov/issues/clean-water": WATER,
    }
    crawler = OfficialSiteCrawler(delay_seconds=0, fetcher=lambda url: pages[url])
    documents, failures = crawler.crawl("https://member.house.gov", max_pages=3)

    assert failures == []
    assert [document.url for document in documents] == [
        "https://member.house.gov/issues",
        "https://member.house.gov/issues/clean-water",
        "https://member.house.gov/issues/health-care",
    ]


def test_validation_rejects_hallucinated_quotes_and_duplicates():
    text = "I will fight to lower prescription drug prices and protect Medicare."
    document = SourceDocument(
        url="https://member.house.gov/issues/health-care",
        title="Health Care",
        text=text,
        content_hash=content_hash(text),
    )
    raw = [
        {
            "title": "Lower prescription drug prices",
            "summary": "Commits to lowering prescription drug prices.",
            "category": "healthcare",
            "commitment_type": "specific_promise",
            "measurable": True,
            "source_url": document.url,
            "supporting_quote": text,
            "confidence": 0.94,
        },
        {
            "title": "Lower prescription drug prices for families",
            "summary": "Duplicate wording.",
            "category": "healthcare",
            "commitment_type": "specific_promise",
            "measurable": True,
            "source_url": document.url,
            "supporting_quote": text,
            "confidence": 0.91,
        },
        {
            "title": "Create universal coverage",
            "summary": "Unsupported statement.",
            "category": "healthcare",
            "commitment_type": "official_policy_commitment",
            "measurable": False,
            "source_url": document.url,
            "supporting_quote": "I will create universal coverage.",
            "confidence": 0.99,
        },
    ]

    accepted, rejected = validate_commitments(raw, [document])
    assert [item["title"] for item in accepted] == ["Lower prescription drug prices"]
    assert {item["reason"] for item in rejected} == {"duplicate", "supporting_quote_not_found"}


def test_validation_rejects_past_actions_and_category_boilerplate():
    text = (
        "The bill was signed into law last year. "
        "I introduced the bill to ensure veterans receive the support they earned. "
        "In Congress, I have worked to expand care and ensure families receive support. "
        "Education For more information concerning my work and views related to education, "
        "please contact our office."
    )
    document = SourceDocument(
        url="https://member.house.gov/issues/education",
        title="Education",
        text=text,
        content_hash=content_hash(text),
    )
    common = {
        "summary": "Extracted summary.",
        "category": "education",
        "commitment_type": "official_policy_commitment",
        "measurable": False,
        "source_url": document.url,
        "confidence": 0.95,
    }
    raw = [
        {
            **common,
            "title": "A past legislative accomplishment",
            "supporting_quote": "The bill was signed into law last year.",
        },
        {
            **common,
            "title": "Past bill introduction",
            "supporting_quote": (
                "I introduced the bill to ensure veterans receive the support they earned."
            ),
        },
        {
            **common,
            "title": "Past work with a support noun",
            "supporting_quote": (
                "In Congress, I have worked to expand care and ensure families receive support."
            ),
        },
        {
            **common,
            "title": "Education",
            "supporting_quote": (
                "Education For more information concerning my work and views related to education, "
                "please contact our office."
            ),
        },
    ]

    accepted, rejected = validate_commitments(raw, [document])

    assert accepted == []
    assert [item["reason"] for item in rejected] == [
        "no_commitment_signal",
        "no_commitment_signal",
        "no_commitment_signal",
        "boilerplate_not_commitment",
    ]


def test_review_artifact_never_publishes():
    candidate = PilotCandidate("T000001", "Test Member", "test_member")
    member = {
        "id": {"bioguide": "T000001"},
        "name": {"official_full": "Test Member"},
        "terms": [{"url": "https://member.house.gov"}],
    }
    text = "I support permanent funding to remove lead pipes from drinking water systems."
    document = SourceDocument(
        url="https://member.house.gov/issues/clean-water",
        title="Clean Water",
        text=text,
        content_hash=content_hash(text),
    )

    class FakeCrawler:
        def crawl(self, official_url, max_pages=6):
            return [document], []

    def fake_extractor(_candidate, _documents):
        return [{
            "title": "Fund lead-pipe removal",
            "summary": "Supports permanent funding for lead-pipe removal.",
            "category": "infrastructure",
            "commitment_type": "official_policy_commitment",
            "measurable": False,
            "source_url": document.url,
            "supporting_quote": text,
            "confidence": 0.96,
        }]

    artifact = build_review_artifact(
        [candidate],
        current_members={"T000001": member},
        crawler=FakeCrawler(),
        extractor=fake_extractor,
        model="test-model",
    )

    assert artifact["mode"] == "review_only"
    assert artifact["commitment_count"] == 1
    assert artifact["candidates"][0]["commitments"][0]["review_status"] == "needs_review"


def test_robots_4xx_is_unavailable_not_blanket_disallow():
    class FakeResponse:
        status_code = 403
        text = ""

        def raise_for_status(self):
            raise AssertionError("4xx robots responses must not be raised")

    class FakeSession:
        headers = {}

        def get(self, _url, timeout):
            assert timeout == 15
            return FakeResponse()

    crawler = OfficialSiteCrawler(session=FakeSession(), delay_seconds=0)

    assert crawler._allowed("https://member.senate.gov/issues") is True


def test_robots_server_error_fails_closed():
    class FakeResponse:
        status_code = 503
        text = ""

        def raise_for_status(self):
            raise RuntimeError("server unavailable")

    class FakeSession:
        headers = {}

        def get(self, _url, timeout):
            assert timeout == 15
            return FakeResponse()

    crawler = OfficialSiteCrawler(session=FakeSession(), delay_seconds=0)

    assert crawler._allowed("https://member.senate.gov/issues") is False


def test_reader_fallback_preserves_official_source_url():
    class FakeResponse:
        def __init__(self, status_code, text, content_type="text/plain"):
            self.status_code = status_code
            self.text = text
            self.headers = {"content-type": content_type}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(
                    f"{self.status_code} blocked",
                    response=self,
                )

    issue_text = (
        "I will fight to lower health care costs and protect Medicare for every family. "
        * 35
    )
    reader_home = (
        "Title: Member home\nURL Source: https://member.senate.gov/\n"
        "Markdown Content:\n[Issues](https://member.senate.gov/issues/health-care)"
    )
    reader_issue = (
        "Title: Health Care\n"
        "URL Source: https://member.senate.gov/issues/health-care\n"
        f"Markdown Content:\n# Health Care\n{issue_text}"
    )
    responses = {
        "https://member.senate.gov": FakeResponse(403, ""),
        "https://member.senate.gov/issues/health-care": FakeResponse(403, ""),
        "https://r.jina.ai/https://member.senate.gov": FakeResponse(200, reader_home),
        "https://r.jina.ai/https://member.senate.gov/issues/health-care": FakeResponse(
            200,
            reader_issue,
        ),
    }

    class FakeSession:
        headers = {}

        def get(self, url, **_kwargs):
            return responses[url]

    crawler = OfficialSiteCrawler(
        session=FakeSession(),
        delay_seconds=0,
        reader_min_interval_seconds=0,
    )
    crawler._allowed = lambda _url: True

    documents, failures = crawler.crawl("https://member.senate.gov", max_pages=2)

    assert failures == []
    assert len(documents) == 1
    assert documents[0].url == "https://member.senate.gov/issues/health-care"
    assert documents[0].retrieval_method == "reader_proxy"
    assert "lower health care costs" in documents[0].text


def test_sitemap_discovers_issue_pages_when_navigation_has_none():
    home = "<html><body><main><h1>Member home</h1></main></body></html>"
    sitemap = (
        "<?xml version='1.0'?><urlset>"
        "<url><loc>https://member.house.gov/issue/health-care</loc></url>"
        "</urlset>"
    )
    issue = (
        "<html><head><title>Health Care</title></head><body><main>"
        "<h1>Health Care</h1>"
        "<p>I will fight to lower prescription drug prices and protect Medicare.</p>"
        + ("<p>Affordable care should be available in every community.</p>" * 35)
        + "</main></body></html>"
    )
    pages = {
        "https://member.house.gov": home,
        "https://member.house.gov/sitemap.xml": sitemap,
        "https://member.house.gov/issue/health-care": issue,
    }
    crawler = OfficialSiteCrawler(delay_seconds=0, fetcher=lambda url: pages[url])

    documents, failures = crawler.crawl("https://member.house.gov", max_pages=2)

    assert failures == []
    assert [document.url for document in documents] == [
        "https://member.house.gov/issue/health-care"
    ]
    assert documents[0].retrieval_method == "direct"
