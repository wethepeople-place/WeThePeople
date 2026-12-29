#!/usr/bin/env python3
"""Normalize and compare PoliticsGram launch-gate k6 evidence."""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

TREND_METRICS = (
    "http_req_duration",
    "launch_health",
    "launch_database",
    "launch_feed",
    "launch_dashboard",
    "launch_people",
    "launch_search",
)
REQUIRED_RUNS = 3
MAX_DATABASE_P95_MS = 50.0
MIN_FEED_P95_IMPROVEMENT_PERCENT = 20.0
FULL_COMMIT = re.compile(r'[0-9a-f]{40}')
HEALTH_VERSION = re.compile(r'[0-9a-f]{7,40}')


def _load_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def _metric_values(summary: dict[str, Any], name: str) -> dict[str, Any]:
    metric = summary.get("metrics", {}).get(name, {})
    values = metric.get("values", {})
    return values if isinstance(values, dict) else {}


def _float(values: dict[str, Any], key: str) -> float | None:
    value = values.get(key)
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    return None


def _trend(summary: dict[str, Any], name: str) -> dict[str, float | None]:
    values = _metric_values(summary, name)
    return {
        "p50_ms": _float(values, "med"),
        "p95_ms": _float(values, "p(95)"),
        "p99_ms": _float(values, "p(99)"),
    }


def _rate(summary: dict[str, Any], name: str) -> float | None:
    return _float(_metric_values(summary, name), "rate")


def normalize_run(
    summary: dict[str, Any],
    *,
    run_number: int,
    exit_code: int,
) -> dict[str, Any]:
    """Convert one k6 summary into the stable evidence contract."""
    trends = {name: _trend(summary, name) for name in TREND_METRICS}
    required_values_present = all(
        all(value is not None for value in trends[name].values())
        for name in TREND_METRICS
    )
    failure_rates = [
        rate
        for rate in (_rate(summary, "http_req_failed"), _rate(summary, "launch_failures"))
        if rate is not None
    ]
    failure_rate = max(failure_rates) if failure_rates else None
    request_values = _metric_values(summary, "http_reqs")
    return {
        "run": run_number,
        "passed": exit_code == 0 and required_values_present and failure_rate is not None,
        "exit_code": exit_code,
        "metrics": trends,
        "failure_rate": failure_rate,
        "throughput_rps": _float(request_values, "rate"),
        "request_count": _float(request_values, "count"),
    }


def _median(values: Iterable[float | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    return round(statistics.median(present), 6) if present else None


def _valid_commit(value: object) -> bool:
    return isinstance(value, str) and FULL_COMMIT.fullmatch(value) is not None


def observed_release(health: object, expected_commit: str) -> str:
    """Extract only a health version that matches the deployment record."""
    version = health.get("version") if isinstance(health, dict) else None
    if (
        not _valid_commit(expected_commit)
        or not isinstance(version, str)
        or not HEALTH_VERSION.fullmatch(version)
        or not expected_commit.startswith(version)
    ):
        raise ValueError("health version is missing or does not match the expected deployed commit")
    return version


def build_report(
    summaries: list[dict[str, Any]],
    *,
    exit_codes: list[int],
    label: str,
    kind: str,
    base_url: str,
    commit_sha: str,
    benchmark_commit_sha: str,
    release_observations: list[str],
    monthly_cost_usd: float,
    deployment_notes: str,
    rollback_notes: str,
    generated_at: str,
) -> dict[str, Any]:
    if len(summaries) != REQUIRED_RUNS:
        raise ValueError(f"exactly {REQUIRED_RUNS} summaries are required")
    if len(exit_codes) != REQUIRED_RUNS:
        raise ValueError(f"exactly {REQUIRED_RUNS} exit codes are required")
    if kind not in {"control", "candidate"}:
        raise ValueError("kind must be control or candidate")

    runs = [
        normalize_run(summary, run_number=index + 1, exit_code=exit_codes[index])
        for index, summary in enumerate(summaries)
    ]
    median_metrics = {
        name: {
            percentile: _median(run["metrics"][name][percentile] for run in runs)
            for percentile in ("p50_ms", "p95_ms", "p99_ms")
        }
        for name in TREND_METRICS
    }
    return {
        "schema_version": 2,
        "metadata": {
            "label": label,
            "kind": kind,
            "base_url": base_url.rstrip("/"),
            "commit_sha": commit_sha,
            "benchmark_commit_sha": benchmark_commit_sha,
            "release_observations": release_observations,
            "generated_at": generated_at,
            "monthly_cost_usd": monthly_cost_usd,
            "deployment_notes": deployment_notes,
            "rollback_notes": rollback_notes,
        },
        "protocol": {
            "runs_required": REQUIRED_RUNS,
            "max_virtual_users": 20,
            "read_only": True,
            "same_runner_required_for_comparison": True,
        },
        "runs": runs,
        "aggregate": {
            "all_runs_passed": len(runs) == REQUIRED_RUNS and all(run["passed"] for run in runs),
            "median_metrics": median_metrics,
            "median_failure_rate": _median(run["failure_rate"] for run in runs),
            "median_throughput_rps": _median(run["throughput_rps"] for run in runs),
        },
    }


def validate_report(report: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    runs = report.get("runs", [])
    if len(runs) != REQUIRED_RUNS:
        errors.append(f"expected {REQUIRED_RUNS} runs")
    if not report.get("aggregate", {}).get("all_runs_passed"):
        errors.append("all three k6 runs must pass")
    db_p95 = (
        report.get("aggregate", {})
        .get("median_metrics", {})
        .get("launch_database", {})
        .get("p95_ms")
    )
    if not isinstance(db_p95, (int, float)) or db_p95 > MAX_DATABASE_P95_MS:
        errors.append(f"median database p95 must be <= {MAX_DATABASE_P95_MS:.0f} ms")
    metadata = report.get("metadata", {})
    for field in ("label", "kind", "base_url", "commit_sha", "deployment_notes", "rollback_notes"):
        if not metadata.get(field):
            errors.append(f"metadata.{field} is required")
    cost = metadata.get("monthly_cost_usd")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        errors.append("metadata.monthly_cost_usd must be finite and nonnegative")
    commit = metadata.get("commit_sha")
    versions = metadata.get("release_observations")
    if report.get("schema_version") != 2 or not _valid_commit(commit):
        errors.append("a verified full deployed commit is required")
    if not _valid_commit(metadata.get("benchmark_commit_sha")):
        errors.append("a full benchmark commit is required")
    if not isinstance(versions, list) or len(versions) != REQUIRED_RUNS * 2:
        errors.append("a health version before and after each run is required")
    else:
        try:
            for version in versions:
                observed_release({"version": version}, commit)
        except ValueError as exc:
            errors.append(str(exc))
    return errors


def compare_reports(control: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Apply the documented candidate decision rule to two normalized reports."""

    def aggregate_value(report: dict[str, Any], metric: str, percentile: str) -> float:
        value = report["aggregate"]["median_metrics"][metric][percentile]
        if not isinstance(value, (int, float)):
            raise ValueError(f"missing {metric}.{percentile}")
        return float(value)

    control_p95 = aggregate_value(control, "launch_feed", "p95_ms")
    candidate_p95 = aggregate_value(candidate, "launch_feed", "p95_ms")
    control_p99 = aggregate_value(control, "launch_feed", "p99_ms")
    candidate_p99 = aggregate_value(candidate, "launch_feed", "p99_ms")
    candidate_db_p95 = aggregate_value(candidate, "launch_database", "p95_ms")
    control_failure = control["aggregate"].get("median_failure_rate")
    candidate_failure = candidate["aggregate"].get("median_failure_rate")
    if not isinstance(control_failure, (int, float)) or not isinstance(candidate_failure, (int, float)):
        raise ValueError("missing failure-rate evidence")

    control_metadata = control.get("metadata", {})
    candidate_metadata = candidate.get("metadata", {})
    improvement = 0.0 if control_p95 <= 0 else ((control_p95 - candidate_p95) / control_p95) * 100
    checks = {
        "control_all_runs_passed": bool(control["aggregate"].get("all_runs_passed")),
        "candidate_all_runs_passed": bool(candidate["aggregate"].get("all_runs_passed")),
        "feed_p95_improved_at_least_20_percent": improvement >= MIN_FEED_P95_IMPROVEMENT_PERCENT,
        "feed_p99_not_worse": candidate_p99 <= control_p99,
        "error_rate_not_worse": float(candidate_failure) <= float(control_failure),
        "database_p95_within_50_ms": candidate_db_p95 <= MAX_DATABASE_P95_MS,
        "same_commit": control_metadata.get("commit_sha") == candidate_metadata.get("commit_sha"),
        "same_benchmark_commit": control_metadata.get("benchmark_commit_sha")
        == candidate_metadata.get("benchmark_commit_sha"),
        "control_evidence_valid": not validate_report(control),
        "candidate_evidence_valid": not validate_report(candidate),
        "correct_target_roles": control_metadata.get("kind") == "control"
        and candidate_metadata.get("kind") == "candidate",
    }
    return {
        "schema_version": 1,
        "control_label": control.get("metadata", {}).get("label"),
        "candidate_label": candidate.get("metadata", {}).get("label"),
        "decision": "pass" if all(checks.values()) else "fail",
        "checks": checks,
        "measurements": {
            "feed_p95_improvement_percent": round(improvement, 3),
            "control_feed_p95_ms": control_p95,
            "candidate_feed_p95_ms": candidate_p95,
            "control_feed_p99_ms": control_p99,
            "candidate_feed_p99_ms": candidate_p99,
            "control_failure_rate": float(control_failure),
            "candidate_failure_rate": float(candidate_failure),
            "candidate_database_p95_ms": candidate_db_p95,
        },
    }


def _write_json(path: str | Path, payload: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    aggregate = subparsers.add_parser("aggregate")
    aggregate.add_argument("summaries", nargs=REQUIRED_RUNS)
    aggregate.add_argument("--exit-codes", required=True)
    aggregate.add_argument("--label", required=True)
    aggregate.add_argument("--kind", choices=("control", "candidate"), required=True)
    aggregate.add_argument("--base-url", required=True)
    aggregate.add_argument("--commit-sha", required=True)
    aggregate.add_argument("--benchmark-commit-sha", required=True)
    aggregate.add_argument("--release-observations", nargs=REQUIRED_RUNS * 2, required=True)
    aggregate.add_argument("--monthly-cost-usd", required=True, type=float)
    aggregate.add_argument("--deployment-notes", required=True)
    aggregate.add_argument("--rollback-notes", required=True)
    aggregate.add_argument("--generated-at")
    aggregate.add_argument("--output", required=True)

    release = subparsers.add_parser("record-release")
    release.add_argument("--expected-commit-sha", required=True)
    release.add_argument("--output", required=True)

    validate = subparsers.add_parser("validate")
    validate.add_argument("report")

    compare = subparsers.add_parser("compare")
    compare.add_argument("control")
    compare.add_argument("candidate")
    compare.add_argument("--output", required=True)
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.command == "record-release":
        try:
            version = observed_release(json.load(sys.stdin), args.expected_commit_sha)
        except ValueError:
            print("FAIL: health response does not verify the deployed commit", file=sys.stderr)
            return 1
        _write_json(args.output, {"version": version})
        return 0
    if args.command == "aggregate":
        exit_codes_payload = _load_json(args.exit_codes)
        exit_codes = exit_codes_payload.get("exit_codes", exit_codes_payload)
        generated_at = args.generated_at or datetime.now(timezone.utc).isoformat()
        report = build_report(
            [_load_json(path) for path in args.summaries],
            exit_codes=[int(code) for code in exit_codes],
            label=args.label,
            kind=args.kind,
            base_url=args.base_url,
            commit_sha=args.commit_sha,
            benchmark_commit_sha=args.benchmark_commit_sha,
            release_observations=[_load_json(path)["version"] for path in args.release_observations],
            monthly_cost_usd=args.monthly_cost_usd,
            deployment_notes=args.deployment_notes,
            rollback_notes=args.rollback_notes,
            generated_at=generated_at,
        )
        _write_json(args.output, report)
        return 0
    if args.command == "validate":
        errors = validate_report(_load_json(args.report))
        if errors:
            for error in errors:
                print(f"FAIL: {error}")
            return 1
        print("PASS: launch-gate report is complete and within thresholds")
        return 0

    comparison = compare_reports(_load_json(args.control), _load_json(args.candidate))
    _write_json(args.output, comparison)
    print(f"PoliticsGram hosting decision: {comparison['decision']}")
    return 0 if comparison["decision"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
