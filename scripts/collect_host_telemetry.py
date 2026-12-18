"""Emit bounded, sanitized Linux host telemetry as JSON Lines.

This collector intentionally does not inspect process environments, command
lines, network connections, database contents, or Docker configuration. It is
safe to run beside a slow-feed window and an importer for comparison.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def read_cpu_detail() -> dict[str, int] | None:
    for line in _read_lines(Path("/proc/stat")):
        if not line.startswith("cpu "):
            continue
        values = [int(value) for value in line.split()[1:]]
        return {
            "total": sum(values),
            "idle": (values[3] if len(values) > 3 else 0) + (values[4] if len(values) > 4 else 0),
            "iowait": values[4] if len(values) > 4 else 0,
        }
    return None


def cpu_detail_percent(previous: dict[str, int] | None, current: dict[str, int] | None) -> dict[str, float | None]:
    if not previous or not current:
        return {"busy_pct": None, "iowait_pct": None}
    total = current["total"] - previous["total"]
    if total <= 0:
        return {"busy_pct": None, "iowait_pct": None}
    idle = max(0, current["idle"] - previous["idle"])
    iowait = max(0, current["iowait"] - previous["iowait"])
    return {
        "busy_pct": round(max(0.0, 100 - idle * 100 / total), 2),
        "iowait_pct": round(iowait * 100 / total, 2),
    }


def parse_meminfo(lines: list[str]) -> dict[str, int | float | None]:
    values: dict[str, int] = {}
    for line in lines:
        if ":" not in line:
            continue
        key, raw = line.split(":", 1)
        fields = raw.split()
        if fields and fields[0].isdigit():
            values[key] = int(fields[0]) * 1024
    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", values.get("MemFree", 0))
    swap_total = values.get("SwapTotal", 0)
    swap_free = values.get("SwapFree", 0)
    return {
        "total_bytes": total or None,
        "available_bytes": available or None,
        "used_pct": round((total - available) * 100 / total, 2) if total else None,
        "swap_total_bytes": swap_total,
        "swap_used_bytes": max(0, swap_total - swap_free),
    }


def read_diskstats() -> dict[str, tuple[int, int, int]]:
    result: dict[str, tuple[int, int, int]] = {}
    for line in _read_lines(Path("/proc/diskstats")):
        fields = line.split()
        if len(fields) < 14:
            continue
        name = fields[2]
        if name.startswith(("loop", "ram", "fd")):
            continue
        try:
            result[name] = (int(fields[5]), int(fields[9]), int(fields[12]))
        except ValueError:
            continue
    return result


def disk_activity(
    previous: dict[str, tuple[int, int, int]],
    current: dict[str, tuple[int, int, int]],
    seconds: float,
) -> list[dict[str, Any]]:
    if seconds <= 0:
        return []
    samples = []
    for name, (read_sectors, written_sectors, io_ms) in current.items():
        if name not in previous:
            continue
        old_read, old_written, old_io_ms = previous[name]
        read_delta = max(0, read_sectors - old_read)
        write_delta = max(0, written_sectors - old_written)
        io_delta = max(0, io_ms - old_io_ms)
        if not (read_delta or write_delta or io_delta):
            continue
        samples.append({
            "device": name,
            "read_bytes_per_second": round(read_delta * 512 / seconds),
            "write_bytes_per_second": round(write_delta * 512 / seconds),
            "busy_pct": round(min(100.0, io_delta * 100 / (seconds * 1000)), 2),
        })
    return sorted(samples, key=lambda item: item["busy_pct"], reverse=True)[:16]


def docker_stats() -> list[dict[str, str]]:
    try:
        completed = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.ID}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.PIDs}}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if completed.returncode != 0:
        return []
    rows = []
    for line in completed.stdout.splitlines()[:32]:
        fields = line.split("\t")
        if len(fields) == 4:
            rows.append({"container_id": fields[0][:12], "cpu": fields[1], "memory": fields[2], "pids": fields[3]})
    return rows


def database_files(database: Path | None) -> dict[str, int] | None:
    if database is None:
        return None
    result = {}
    files = (
        ("database_bytes", database),
        ("wal_bytes", Path(f"{database}-wal")),
        ("shm_bytes", Path(f"{database}-shm")),
    )
    for label, path in files:
        try:
            result[label] = path.stat().st_size
        except OSError:
            result[label] = 0
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect sanitized host telemetry as JSON Lines")
    parser.add_argument("--interval", type=float, default=15, help="Seconds between samples (1-300)")
    parser.add_argument("--duration", type=float, default=900, help="Total run time in seconds (1-3600)")
    parser.add_argument("--disk-path", type=Path, default=Path("/"), help="Filesystem whose capacity should be sampled")
    parser.add_argument("--database", type=Path, help="Optional SQLite file; only DB/WAL/SHM byte sizes are emitted")
    parser.add_argument("--docker", action="store_true", help="Include sanitized docker CPU/memory stats")
    args = parser.parse_args()
    if not 1 <= args.interval <= 300:
        parser.error("--interval must be between 1 and 300 seconds")
    if not 1 <= args.duration <= 3600:
        parser.error("--duration must be between 1 and 3600 seconds")
    if args.duration / args.interval > 1000:
        parser.error("sample count must not exceed 1000")
    return args


def main() -> int:
    args = parse_args()
    started = time.monotonic()
    previous_at = started
    previous_cpu = read_cpu_detail()
    previous_disks = read_diskstats()
    while True:
        elapsed = time.monotonic() - started
        if elapsed >= args.duration:
            break
        time.sleep(min(args.interval, args.duration - elapsed))
        sampled_at = time.monotonic()
        current_cpu = read_cpu_detail()
        current_disks = read_diskstats()
        usage = shutil.disk_usage(args.disk_path)
        load = os.getloadavg() if hasattr(os, "getloadavg") else (None, None, None)
        sample: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(sampled_at - started, 2),
            "load": {"one": load[0], "five": load[1], "fifteen": load[2]},
            "cpu": cpu_detail_percent(previous_cpu, current_cpu),
            "memory": parse_meminfo(_read_lines(Path("/proc/meminfo"))),
            "filesystem": {
                "total_bytes": usage.total,
                "used_bytes": usage.used,
                "free_bytes": usage.free,
                "used_pct": round(usage.used * 100 / usage.total, 2) if usage.total else None,
            },
            "block_devices": disk_activity(previous_disks, current_disks, sampled_at - previous_at),
        }
        db_files = database_files(args.database)
        if db_files is not None:
            sample["sqlite"] = db_files
        if args.docker:
            sample["containers"] = docker_stats()
        print(json.dumps(sample, separators=(",", ":")), flush=True)
        previous_at, previous_cpu, previous_disks = sampled_at, current_cpu, current_disks
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
