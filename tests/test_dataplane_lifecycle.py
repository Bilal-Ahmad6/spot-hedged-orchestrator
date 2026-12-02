"""Abrupt-loss accounting, spend report and the OpenCost cross-check script."""

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from spothedge.dataplane import RequestFailure, littles_law_in_flight, split_abrupt_loss
from spothedge.lifecycle import (
    modelled_cluster_spend,
    parse_kubectl_nodes,
    render_spend_markdown,
    simulated_spend,
    spend_report,
)
from spothedge.model.types import PriceTable

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
KILL = 1000.0


# ---------------------------------------------------------------- abrupt loss


def test_failures_split_into_in_flight_stale_and_unrelated():
    failures = [
        RequestFailure("10.0.0.5", KILL - 0.15, KILL + 0.01, "ConnectionResetError"),  # in flight
        RequestFailure("10.0.0.5", KILL - 0.05, KILL + 0.02, "RemoteDisconnected"),  # in flight
        {"target": "10.0.0.5", "started": KILL + 0.4, "ended": KILL + 0.41, "kind": "URLError"},
        RequestFailure("10.0.0.6", KILL - 0.1, KILL + 0.1, "timeout"),  # other pod
        RequestFailure("10.0.0.5", KILL - 30, KILL - 29.9, "HTTP 500"),  # before the kill
    ]
    result = split_abrupt_loss(
        failures, KILL, ["10.0.0.5"], rate_per_victim=10.0, mean_latency_seconds=0.15
    )
    assert result.in_flight_lost == 2
    assert result.stale_endpoint_errors == 1
    assert result.other_failures == 2
    assert result.predicted_in_flight == pytest.approx(1.5)
    assert result.prediction_error == pytest.approx(2 / 1.5 - 1)


def test_littles_law():
    assert littles_law_in_flight(50.0, 0.2) == pytest.approx(10.0)
    with pytest.raises(ValueError):
        littles_law_in_flight(-1.0, 0.2)


# --------------------------------------------------------------- spend report


def nodes():
    return parse_kubectl_nodes((FIXTURES / "kubectl_nodes.json").read_text(encoding="utf-8"))


def test_kubectl_nodes_parse_pool_cpu_and_age():
    parsed = {node.name: node for node in nodes()}
    assert parsed["dataplane-control-plane"].vcpu == 2.0  # "2000m"
    assert parsed["dataplane-control-plane"].pool == "control-plane"
    assert parsed["dataplane-worker2"].pool == "spot-a"


def test_modelled_spend_discounts_spot_and_shows_the_control_plane():
    now = datetime(2026, 11, 14, tzinfo=UTC)  # exactly 24 h after creation
    spend = modelled_cluster_spend(nodes(), now, PriceTable(0.04, 0.65))
    assert spend["by_pool"]["on-demand"]["usd"] == pytest.approx(7.68)
    assert spend["by_pool"]["spot-a"]["usd"] == pytest.approx(2.688)
    assert spend["by_pool"]["control-plane"]["usd"] == pytest.approx(1.92)
    assert spend["total_usd"] == pytest.approx(7.68 + 2 * 2.688 + 1.92)


def test_spend_report_separates_paid_from_modelled_money():
    simulated = simulated_spend(ROOT / "experiments" / "results")
    policies = {row["policy"] for row in simulated}
    assert {"P1-ondemand-hpa", "P3-hedged"} <= policies
    report = spend_report(None, simulated, cloud_spend_usd=0.0)
    assert report["actual_spend_usd"]["total"] == 0.0
    markdown = render_spend_markdown(report)
    assert "Actual spend (money paid)" in markdown
    assert "P3-hedged" in markdown


# --------------------------------------------------- OpenCost cross-check (CLI)


def test_opencost_crosscheck_script_offline(tmp_path):
    out = tmp_path / "check.json"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "opencost_crosscheck.py"),
            "--assets-file",
            str(FIXTURES / "opencost_assets.json"),
            "--nodes-file",
            str(FIXTURES / "kubectl_nodes.json"),
            "--window",
            "1d",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode in (0, 1), result.stderr
    check = json.loads(out.read_text(encoding="utf-8"))
    # Workers match the fixture prices exactly; the control plane has no OpenCost
    # asset row, which the check must surface rather than hide.
    errors = check["relative_error"]
    assert errors["on-demand"] == pytest.approx(0.0, abs=1e-6)
    assert errors["spot-a"] == pytest.approx(0.0, abs=1e-6)
    assert errors["spot-b"] == pytest.approx(0.0, abs=1e-6)
    assert errors["control-plane"] == pytest.approx(-1.0)
    assert check["ok"] is False


def test_death_time_comes_from_the_failures_not_the_kill_command():
    """Regression from the kind runs of 2026-11-14 (timings relative to the command).

    docker kill returned 4.05 s after it was issued, but the node died 0.95 s in:
    all ten pinned workers broke together. Classifying against the command's
    midpoint called every one of them "other"; the inferred death gets 10.
    """

    from spothedge.dataplane import infer_death_time

    issued = 5000.0
    node_kill = [
        RequestFailure("10.244.2.5", issued + s, issued + e, "RemoteDisconnected")
        for s, e in [
            (0.44, 0.963),
            (0.45, 0.969),
            (0.50, 0.966),
            (0.52, 0.965),
            (0.53, 0.944),
            (0.62, 0.966),
            (0.64, 0.971),
            (0.64, 0.973),
            (0.68, 0.947),
            (0.44, 0.972),
        ]
    ]
    death = infer_death_time(node_kill, ["10.244.2.5"], not_before=issued)
    assert death == pytest.approx(issued + 0.944)
    result = split_abrupt_loss(node_kill, death, ["10.244.2.5"])
    assert (result.in_flight_lost, result.stale_endpoint_errors, result.other_failures) == (
        10,
        0,
        0,
    )

    # Forced pod delete: SIGTERM, one request reset, then refused connections.
    pod_delete = [
        RequestFailure("10.244.2.4", issued + 0.796, issued + 1.116, "ConnectionResetError")
    ]
    pod_delete += [
        RequestFailure("10.244.2.4", issued + s, issued + s + 0.01, "URLError")
        for s in (1.127, 1.142, 1.148, 1.152, 1.159, 1.180, 1.196, 1.294, 1.362)
    ]
    death = infer_death_time(pod_delete, ["10.244.2.4"], not_before=issued)
    result = split_abrupt_loss(pod_delete, death, ["10.244.2.4"])
    assert (result.in_flight_lost, result.stale_endpoint_errors) == (1, 9)


def test_no_victim_failure_means_no_inferred_death():
    from spothedge.dataplane import infer_death_time

    assert infer_death_time([RequestFailure("x", 1.0, 2.0, "e")], ["victim"], 0.0) is None
