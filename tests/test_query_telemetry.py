from middleware.tracing import _db_stats_var, _fingerprint_summary, record_db_query_telemetry
from utils.query_telemetry import sanitized_sql_fingerprint


def test_sql_fingerprint_ignores_literal_values():
    first = sanitized_sql_fingerprint("SELECT * FROM users WHERE email = 'alice@example.test' AND id = 42")
    second = sanitized_sql_fingerprint("SELECT * FROM users WHERE email = 'bob@example.test' AND id = 999")
    assert first == second
    assert "alice" not in first
    assert len(first) == 16


def test_request_query_telemetry_accumulates_only_fingerprints():
    stats = {"query_count": 0, "db_time_ms": 0.0, "fingerprints": __import__("collections").defaultdict(list)}
    token = _db_stats_var.set(stats)
    try:
        record_db_query_telemetry(12.25, "abc123")
        record_db_query_telemetry(3.75, "abc123")
    finally:
        _db_stats_var.reset(token)
    assert stats == {
        "query_count": 2,
        "db_time_ms": 16.0,
        "fingerprints": {"abc123": [12.25, 3.75]},
    }
    assert _fingerprint_summary(stats["fingerprints"]) == [{
        "fingerprint": "abc123",
        "count": 2,
        "total_ms": 16.0,
        "p95_ms": 12.2,
        "max_ms": 12.2,
    }]
