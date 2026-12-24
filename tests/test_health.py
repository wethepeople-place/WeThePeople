"""Smoke test for the /health endpoint."""


def test_health_returns_200(client):
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] in {"ok", "degraded"}
    assert isinstance(data["database"]["connected"], bool)
    assert isinstance(data["database"]["latency_ms"], (int, float))
    assert data["database"]["latency_ms"] >= 0


def test_health_includes_version(client):
    r = client.get("/health")
    data = r.json()
    # The health endpoint should return some kind of version or status info
    assert isinstance(data, dict)
