from scripts.collect_host_telemetry import cpu_detail_percent, disk_activity, parse_meminfo


def test_host_telemetry_parses_memory_without_exposing_source_text():
    result = parse_meminfo([
        "MemTotal:       1000 kB",
        "MemAvailable:    250 kB",
        "SwapTotal:       100 kB",
        "SwapFree:         40 kB",
    ])

    assert result == {
        "total_bytes": 1_024_000,
        "available_bytes": 256_000,
        "used_pct": 75.0,
        "swap_total_bytes": 102_400,
        "swap_used_bytes": 61_440,
    }


def test_host_telemetry_calculates_cpu_and_bounded_disk_activity():
    assert cpu_detail_percent(
        {"total": 100, "idle": 40, "iowait": 5},
        {"total": 200, "idle": 65, "iowait": 10},
    ) == {"busy_pct": 75.0, "iowait_pct": 5.0}

    result = disk_activity({"sda": (10, 20, 30)}, {"sda": (14, 26, 80)}, 2)
    assert result == [{
        "device": "sda",
        "read_bytes_per_second": 1024,
        "write_bytes_per_second": 1536,
        "busy_pct": 2.5,
    }]
