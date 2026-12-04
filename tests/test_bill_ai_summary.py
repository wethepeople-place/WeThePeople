from types import SimpleNamespace

from sqlalchemy.orm import attributes

from services import bill_ai_summary


class FakeResponse:
    def __init__(self, *, text="", payload=None, status_code=200):
        self.text = text
        self._payload = payload or {}
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_openrouter_summary_uses_official_text_and_caches_compact_points(monkeypatch):
    bill = SimpleNamespace(
        bill_id="hr11153-119",
        congress=119,
        bill_type="hr",
        bill_number=11153,
        title="Preparedness and Response Authorities Act",
        policy_area="Health",
        latest_action_text="Referred to the House Committee on Energy and Commerce.",
        subjects_json=["Public health", "Emergency preparedness"],
        full_text_url="https://example.test/official-bill-text",
        summary_text=None,
        metadata_json={},
    )
    session = FakeSession()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(attributes, "flag_modified", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        bill_ai_summary.requests,
        "get",
        lambda *_args, **_kwargs: FakeResponse(
            text="<html><body><main>The Secretary shall extend emergency preparedness authorities and report to Congress annually.</main></body></html>"
        ),
    )
    monkeypatch.setattr(
        bill_ai_summary.requests,
        "post",
        lambda *_args, **_kwargs: FakeResponse(payload={
            "choices": [{
                "message": {
                    "content": '{"points":["Extends specified federal emergency preparedness authorities.","Requires HHS to administer the renewed authorities.","Directs HHS to report implementation details to Congress."]}'
                }
            }]
        }),
    )

    summary = bill_ai_summary.generate_and_cache_summary(bill, session)

    assert summary is not None
    points = summary.splitlines()
    assert 3 <= len(points) <= 5
    assert all(len(point) <= 110 for point in points)
    assert bill.metadata_json["ai_summary_points"] == points
    assert bill.metadata_json["ai_summary_basis"] == "official_text"
    assert session.commits == 1


def test_cached_legacy_summary_is_compacted():
    bill = SimpleNamespace(metadata_json={
        "ai_summary": (
            "First concise point.\n"
            "Second concise point.\n"
            "Third point with extra words " + ("that make it long " * 12)
        )
    })

    points = bill_ai_summary.cached_ai_points(bill)

    assert len(points) == 3
    assert all(len(point) <= 110 for point in points)
