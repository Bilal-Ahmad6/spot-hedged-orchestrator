"""Tests for the read-only dashboard server (ui/serve.py)."""

from __future__ import annotations

import json
from http import HTTPStatus
from pathlib import Path

import pytest

from ui.serve import DashboardConfig, dispatch_get, dispatch_post


def _write_fixture_log(path: Path) -> None:
    records = [
        {
            "schemaVersion": "1.1",
            "decisionId": "2026-12-01T00:00:00Z",
            "tick": 1,
            "inputs": {
                "demandVcpu": 40.0,
                "forecastP90Vcpu": 42.0,
                "capacityByPool": {"on-demand": 14.8, "spot-a": 22.2, "spot-b": 22.2},
                "reclaimDeficitVcpu": 0.0,
                "drainingNodes": [],
            },
            "constraints": {
                "status": "SATISFIED",
                "headroomH": 0.15,
                "lossFractionQ": 0.1667,
                "spotDiscount": 0.65,
                "breakEvenDiscount": 0.1667,
                "survivalLhs": 51.799,
                "survivalRhs": 48.3,
                "survivalSlack": 3.499,
            },
            "plan": {
                "nodes": {
                    "on-demand/c6i.xlarge": 4,
                    "spot-a/c6i.xlarge": 6,
                    "spot-b/c6i.xlarge": 6,
                },
                "nodeMix": {"onDemandVcpu": 14.8, "spotVcpu": 44.4, "spotShare": 0.75},
                "predictedCostPerHour": 1.214,
                "solverStatus": "OPTIMAL",
            },
            "reason": "COST_MIN_SUBJECT_TO_SURVIVAL",
            "solver": {"name": "closed-form"},
            "action": {"launched": [], "drained": []},
        },
        {
            "schemaVersion": "1.1",
            "decisionId": "2026-12-01T00:01:00Z",
            "tick": 2,
            "inputs": {
                "demandVcpu": 45.0,
                "forecastP90Vcpu": 45.0,
                "capacityByPool": {"on-demand": 51.8, "spot-a": 0.0, "spot-b": 0.0},
                "reclaimDeficitVcpu": 0.0,
                "drainingNodes": [],
            },
            "constraints": {
                "status": "SATISFIED",
                "headroomH": 0.15,
                "lossFractionQ": 0.1667,
                "spotDiscount": 0.10,
                "breakEvenDiscount": 0.1667,
                "survivalLhs": 51.8,
                "survivalRhs": 51.75,
                "survivalSlack": 0.05,
            },
            "plan": {
                "nodes": {"on-demand/c6i.xlarge": 14},
                "nodeMix": {"onDemandVcpu": 51.8, "spotVcpu": 0.0, "spotShare": 0.0},
                "predictedCostPerHour": 2.24,
                "solverStatus": "OPTIMAL",
            },
            "reason": "SPOT_BELOW_BREAK_EVEN",
            "solver": {"name": "closed-form"},
            "action": {"launched": ["on-demand-c6i-xlarge-1"], "drained": []},
        },
    ]
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


@pytest.fixture()
def ui_cfg(tmp_path: Path) -> DashboardConfig:
    runs_dir = tmp_path / "runs"
    results_dir = tmp_path / "results"
    report_dir = tmp_path / "report"
    runs_dir.mkdir()
    results_dir.mkdir()
    report_dir.mkdir()

    _write_fixture_log(runs_dir / "decisions.jsonl")
    (results_dir / "g2_comparison.json").write_text(
        json.dumps(
            {
                "aggregate": {
                    "p1": {
                        "cost_usd": {"mean": 2630.47},
                        "availability": {"mean": 0.99745},
                        "violation_seconds": {"mean": 73440.0},
                    },
                    "p3": {
                        "cost_usd": {"mean": 1942.69},
                        "availability": {"mean": 0.99978},
                        "violation_seconds": {"mean": 3588.0},
                        "node_launches": {"mean": 11498},
                    },
                },
                "paired": {"cost_reduction": {"mean": 0.2615, "ci95": 0.0001}},
            }
        ),
        encoding="utf-8",
    )

    return DashboardConfig(
        runs_path=runs_dir,
        results_dir=results_dir,
        report_dir=report_dir,
        ui_dir=Path("ui").resolve(),
        repo_root=Path(".").resolve(),
        allow_actions=False,
    )


def _get_json(cfg: DashboardConfig, path: str) -> dict:
    status, content_type, body = dispatch_get(cfg, path)
    assert status == HTTPStatus.OK
    assert content_type.startswith("application/json")
    return json.loads(body.decode("utf-8"))


def test_index_serves_offline_html(ui_cfg: DashboardConfig):
    status, content_type, body = dispatch_get(ui_cfg, "/")
    assert status == HTTPStatus.OK
    assert content_type.startswith("text/html")
    html = body.decode("utf-8")
    assert "Spot-Hedged Elastic Orchestrator" in html
    assert "https://" not in html
    assert "<script src=" not in html
    assert "<link rel=" not in html


def test_ticks_endpoint_reads_fixture_and_incremental(ui_cfg: DashboardConfig):
    data = _get_json(ui_cfg, "/api/ticks")
    assert data["available"] is True
    assert data["total"] == 2
    assert len(data["ticks"]) == 2
    assert data["ticks"][0]["derived"]["onDemandVcpu"] == 14.8
    assert data["ticks"][0]["derived"]["spotVcpu"] == 44.4
    assert data["ticks"][1]["reason"] == "SPOT_BELOW_BREAK_EVEN"
    assert "break-even" in data["ticks"][1]["reasonExplanation"].lower()

    inc = _get_json(ui_cfg, "/api/ticks?after=1")
    assert inc["total"] == 2
    assert len(inc["ticks"]) == 1
    assert inc["ticks"][0]["tick"] == 2

    # Ensure endpoint read-only behaviour preserves fixture log.
    assert (ui_cfg.runs_path / "decisions.jsonl").exists()


def test_summary_regimes_sweep_endpoints(ui_cfg: DashboardConfig):
    summary = _get_json(ui_cfg, "/api/summary")
    assert summary["allowActions"] is False
    assert summary["official"]["available"] is True
    assert summary["official"]["costSavingVsP1Pct"] == 26.15
    assert summary["official"]["p3"]["availabilityPct"] == 99.978
    assert summary["exploratory"]["available"] is False

    regimes = _get_json(ui_cfg, "/api/regimes")
    assert regimes["available"] is False

    sweep = _get_json(ui_cfg, "/api/sweep")
    assert sweep["available"] is False
    assert sweep["markers"]["allInBreakEvenPct"] == 52.1
    assert sweep["markers"]["target30ComputeDiscountPct"] == 68.4

    # When a2_regimes.json is provided, /api/regimes serves it cleanly.
    (ui_cfg.results_dir / "a2_regimes.json").write_text(
        json.dumps(
            {
                "regimes": {
                    "low": {
                        "share_pct": 43.7,
                        "p1_capacity_vcpu": 56.7,
                        "p3_on_demand_vcpu": 19.9,
                        "p3_spot_vcpu": 68.2,
                        "p3_capacity_vcpu": 88.1,
                        "p1_cost_per_hour": 2.34,
                        "p3_cost_per_hour": 1.90,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    regimes_loaded = _get_json(ui_cfg, "/api/regimes")
    assert regimes_loaded["available"] is True
    assert regimes_loaded["regimes"][0]["name"] == "low"
    assert regimes_loaded["regimes"][0]["sharePct"] == 43.7


def test_reclaim_action_blocked_by_default(ui_cfg: DashboardConfig):
    status, _, body = dispatch_post(ui_cfg, "/api/actions/reclaim")
    assert status == HTTPStatus.FORBIDDEN
    payload = json.loads(body.decode("utf-8"))
    assert payload["ok"] is False
