"""Unit tests for scripts/measure_assumptions.py (offline, mocked subprocess/HTTP)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from scripts.measure_assumptions import (
    build_comparison_rows,
    format_markdown_table,
    load_assumed_values,
    measure_image_size,
    measure_pod_memory,
    parse_k8s_memory_mib,
    parse_kubectl_top_pods,
)


def test_parse_k8s_memory_mib():
    assert parse_k8s_memory_mib("64Mi") == 64.0
    assert parse_k8s_memory_mib("1Gi") == 1024.0
    assert parse_k8s_memory_mib("512Ki") == 0.5


def test_parse_kubectl_top_pods_and_image_size():
    sample = "svc-od-abc 12m 48Mi\nsvc-spot-def 15m 52Mi\n"
    pods = parse_kubectl_top_pods(sample)
    assert len(pods) == 2
    assert pods[0]["memory_mib"] == 48.0
    assert pods[1]["memory_mib"] == 52.0

    def fake_top(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=sample, stderr="")

    mem = measure_pod_memory(runner=fake_top)
    assert mem["mean_mib"] == 50.0
    assert mem["max_mib"] == 52.0

    def fake_docker(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=str(150 * 1024 * 1024), stderr="")

    img = measure_image_size("spothedge-app:dev", runner=fake_docker)
    assert img["mib"] == 150.0


def test_build_comparison_rows_and_markdown():
    assumed = load_assumed_values(
        Path("configs/base.yaml"), Path("experiments/configs/a2_economics.yaml")
    )
    assert assumed["lead_time_seconds"] == 90

    measured = {
        "pod_memory": {"mean_mib": 50.0, "max_mib": 52.0},
        "http_sizes": {
            "requests": 100,
            "request_bytes_mean": 72.0,
            "response_wire_bytes_mean": 115.0,
            "response_body_bytes_mean": 2.0,
        },
        "image_size": {"image": "spothedge-app:dev", "mib": 150.0, "mb": 157.29},
        "startup_delay": {"startup_seconds": 6.4},
    }
    rows = build_comparison_rows(measured, assumed)
    md = format_markdown_table(rows)
    assert "Memory per pod" in md
    assert "50.0 (max 52.0)" in md
    assert "90" in md
    assert "6.4" in md
