from fastapi import FastAPI
from fastapi.testclient import TestClient

from middleware.security import SecurityHeadersMiddleware
from routers import lookup as lookup_router


def test_representative_lookups_are_never_publicly_cached():
    app = FastAPI()

    @app.get("/lookup/{zip_code}")
    def lookup(zip_code: str):
        return {"zip_code": zip_code}

    @app.get("/v1/lookup/{zip_code}")
    def versioned_lookup(zip_code: str):
        return {"zip_code": zip_code}

    app.add_middleware(SecurityHeadersMiddleware)
    client = TestClient(app)

    for path in ("/lookup/21136", "/v1/lookup/21136"):
        response = client.get(path)
        assert response.headers["cache-control"] == "no-store, no-cache, must-revalidate, max-age=0"
        assert response.headers["pragma"] == "no-cache"

def test_complete_lookup_payload_is_cached_on_the_server(monkeypatch):
    monkeypatch.setattr(lookup_router, "_current_congress_number", lambda: 119)
    class EmptyQuery:
        def filter(self, *args):
            return self

        def order_by(self, *args):
            return self

        def all(self):
            return []

    class CountingDB:
        def __init__(self):
            self.query_count = 0

        def query(self, *args):
            self.query_count += 1
            return EmptyQuery()

    class UnexpectedDB:
        def query(self, *args):
            raise AssertionError("warm server cache should bypass database assembly")

    lookup_router._lookup_response_cache.clear()
    monkeypatch.setattr(lookup_router, "_zip_to_state", lambda zip_code: "MD")
    monkeypatch.setattr(
        lookup_router,
        "_resolve_house_districts",
        lambda zip_code, state: ([], {"publisher": "test", "url": "https://example.test"}),
    )
    monkeypatch.setattr(lookup_router, "_live_congress_members", lambda state, districts: [])

    database = CountingDB()
    first = lookup_router.zip_lookup("21136", db=database)
    second = lookup_router.zip_lookup("21136", db=UnexpectedDB())

    assert database.query_count == 1
    assert second == first
    assert second is not first

    second["state"] = "changed locally"
    third = lookup_router.zip_lookup("21136", db=UnexpectedDB())
    assert third["state"] == "MD"
    lookup_router._lookup_response_cache.clear()


def test_launch_zip_21136_uses_verified_lightweight_override():
    override = lookup_router._zip_overrides["21136"]

    assert override == {
        "state": "MD",
        "district": 2,
        "house_person_id": "johnny_olszewski_jr",
        "lightweight": True,
    }
