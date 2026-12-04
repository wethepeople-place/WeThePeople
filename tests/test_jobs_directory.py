from types import SimpleNamespace

from routers import issues


def test_jobs_directory_loads_up_to_one_hundred_current_public_jobs(monkeypatch):
    calls = []

    def searcher(slug, title, *, limit):
        calls.append((slug, title, limit))
        return {"total": 10000, "jobs": [{"position_title": "Analyst"}], "selection": "all-current-public"}

    monkeypatch.setattr(issues, "search_issue_jobs", searcher)
    result = issues.get_federal_jobs_directory(topic=None, limit=100, db=None)

    assert calls == [("jobs-unemployment", "Jobs & unemployment", 100)]
    assert result["topic"] is None
    assert result["total"] == 10000
    assert result["jobs"] == [{"position_title": "Analyst"}]


def test_jobs_directory_uses_the_selected_agenda_topic(monkeypatch):
    class FakeDb:
        @staticmethod
        def get(_model, slug):
            return SimpleNamespace(slug=slug, title="Immigration")

    calls = []

    def searcher(slug, title, *, limit):
        calls.append((slug, title, limit))
        return {"total": 8, "jobs": [], "selection": "topic-relevance"}

    monkeypatch.setattr(issues, "search_issue_jobs", searcher)
    result = issues.get_federal_jobs_directory(topic="immigration", limit=40, db=FakeDb())

    assert calls == [("immigration", "Immigration", 40)]
    assert result["topic"] == {"slug": "immigration", "title": "Immigration"}
    assert result["selection"] == "topic-relevance"

