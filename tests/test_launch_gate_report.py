"""Contract tests for normalized PoliticsGram hosting evidence."""

from scripts.performance.launch_gate_report import (
    TREND_METRICS,
    build_report,
    compare_reports,
    observed_release,
    validate_report,
)


def _summary(*, feed_p95=400.0, feed_p99=900.0, database_p95=20.0, failure_rate=0.0):
    metrics = {}
    for name in TREND_METRICS:
        p95 = feed_p95 if name == "launch_feed" else 100.0
        p99 = feed_p99 if name == "launch_feed" else 150.0
        if name == "launch_database":
            p95 = database_p95
            p99 = database_p95 + 10.0
        metrics[name] = {
            "values": {
                "med": p95 / 2,
                "p(95)": p95,
                "p(99)": p99,
            }
        }
    metrics["http_req_failed"] = {"values": {"rate": failure_rate}}
    metrics["launch_failures"] = {"values": {"rate": failure_rate}}
    metrics["http_reqs"] = {"values": {"count": 1000.0, "rate": 25.0}}
    return {"metrics": metrics}


DEPLOYED = "a" * 40
BENCHMARK = "b" * 40


def _report(kind, summary, *, commit_sha=DEPLOYED, benchmark_sha=BENCHMARK):
    return build_report(
        [summary, summary, summary],
        exit_codes=[0, 0, 0],
        label=f"{kind}-origin",
        kind=kind,
        base_url=f"https://{kind}.example.com",
        commit_sha=commit_sha,
        benchmark_commit_sha=benchmark_sha,
        release_observations=[commit_sha[:7]] * 6,
        monthly_cost_usd=40.0,
        deployment_notes="Immutable image deployed through the release workflow.",
        rollback_notes="Previous image and database snapshot remain available.",
        generated_at="2026-12-19T00:00:00+00:00",
    )


def test_report_requires_three_passing_runs_and_records_db_latency():
    report = _report("control", _summary(database_p95=18.5))

    assert validate_report(report) == []
    assert report["aggregate"]["all_runs_passed"] is True
    assert report["aggregate"]["median_metrics"]["launch_database"]["p95_ms"] == 18.5
    assert len(report["runs"]) == 3


def test_failed_k6_run_fails_validation():
    summary = _summary()
    report = build_report(
        [summary, summary, summary],
        exit_codes=[0, 1, 0],
        label="candidate",
        kind="candidate",
        base_url="https://candidate.example.com",
        commit_sha=DEPLOYED,
        benchmark_commit_sha=BENCHMARK,
        release_observations=[DEPLOYED[:7]] * 6,
        monthly_cost_usd=50.0,
        deployment_notes="Deployment rehearsal recorded.",
        rollback_notes="Rollback rehearsal recorded.",
        generated_at="2026-12-19T00:00:00+00:00",
    )

    assert "all three k6 runs must pass" in validate_report(report)


def test_candidate_passes_only_with_documented_improvement_and_same_commit():
    control = _report("control", _summary(feed_p95=400.0, feed_p99=900.0))
    candidate = _report(
        "candidate",
        _summary(feed_p95=300.0, feed_p99=850.0, database_p95=25.0),
    )

    comparison = compare_reports(control, candidate)

    assert comparison["decision"] == "pass"
    assert comparison["measurements"]["feed_p95_improvement_percent"] == 25.0
    assert all(comparison["checks"].values())


def test_candidate_fails_when_commit_differs_or_p99_regresses():
    control = _report("control", _summary(feed_p95=400.0, feed_p99=900.0))
    candidate = _report(
        "candidate",
        _summary(feed_p95=300.0, feed_p99=950.0),
        commit_sha="c" * 40,
    )

    comparison = compare_reports(control, candidate)

    assert comparison["decision"] == "fail"
    assert comparison["checks"]["same_commit"] is False
    assert comparison["checks"]["feed_p99_not_worse"] is False


def test_release_probe_accepts_current_short_health_version():
    assert observed_release({"version": DEPLOYED[:7], "unrelated": "ignored"}, DEPLOYED) == DEPLOYED[:7]


def test_comparison_rejects_unverified_or_changed_api_release():
    control = _report("control", _summary())
    for versions in ([], [DEPLOYED[:7]] * 5 + ["unknown"], [DEPLOYED[:7]] * 5 + ["ccccccc"]):
        candidate = _report("candidate", _summary(feed_p95=300.0, feed_p99=850.0))
        candidate["metadata"]["release_observations"] = versions
        comparison = compare_reports(control, candidate)
        assert comparison["decision"] == "fail"
        assert comparison["checks"]["same_commit"] is True
        assert comparison["checks"]["candidate_evidence_valid"] is False


def test_comparison_rejects_different_benchmark_checkout():
    control = _report("control", _summary())
    candidate = _report(
        "candidate", _summary(feed_p95=300.0, feed_p99=850.0), benchmark_sha="d" * 40
    )
    comparison = compare_reports(control, candidate)
    assert comparison["decision"] == "fail"
    assert comparison["checks"]["same_benchmark_commit"] is False


def test_comparison_rejects_legacy_reports_and_invalid_cost():
    control = _report("control", _summary())
    candidate = _report("candidate", _summary(feed_p95=300.0, feed_p99=850.0))
    control["schema_version"] = 1
    candidate["metadata"]["monthly_cost_usd"] = float("nan")
    comparison = compare_reports(control, candidate)
    assert comparison["decision"] == "fail"
    assert comparison["checks"]["control_evidence_valid"] is False
    assert comparison["checks"]["candidate_evidence_valid"] is False
