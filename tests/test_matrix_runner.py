"""Matrix runner: resume bookkeeping and result rows."""

import json

import numpy as np

from spothedge.config import parse_config
from spothedge.simulate.matrix import completed_ids, run_cell, summarise_result
from spothedge.simulate.matrix_spec import parse_matrix_spec


def test_completed_ids_skips_a_torn_last_line(tmp_path):
    path = tmp_path / "results.jsonl"
    path.write_text(
        json.dumps({"cell_id": "a"}) + "\n" + json.dumps({"cell_id": "b"}) + "\n" + '{"cell_',
        encoding="utf-8",
    )
    assert completed_ids(path) == {"a", "b"}
    assert completed_ids(tmp_path / "missing.jsonl") == set()


def test_summary_converts_to_monthly_and_minutes():
    metrics = summarise_result(
        {"cost_usd": 720.0, "violation_seconds": 120.0, "recovery_seconds": [10.0, 30.0]},
        horizon_hours=720.0,
    )
    assert metrics["monthly_cost_usd"] == 730.0
    assert metrics["violation_minutes"] == 2.0
    assert metrics["recovery_count"] == 2 and metrics["recovery_mean_s"] == 20.0
    assert "recovery_seconds" not in metrics


def test_run_cell_row_is_self_describing_and_deterministic():
    spec = parse_matrix_spec(
        {
            "defaults": {"discount": 0.65, "q": 0.5},
            "interruptionModels": {
                "correlated": {"model": "correlated", "correlatedProbPerHour": 2.0}
            },
            "slices": {
                "s": {"policies": ["p3"], "seeds": 1, "fixed": {"interruption": "correlated"}}
            },
        }
    )
    base = parse_config({"experiment": {"horizonDays": 1}})
    demand = np.full(720, 80.0)
    (cell,) = spec.cells()
    first, _ = run_cell(spec, base, demand, "sha", cell)
    second, _ = run_cell(spec, base, demand, "sha", cell)
    assert first["cell_id"] == "s/p3/interruption=correlated/seed=1"
    assert first["interruptions"]["correlated_q"] == 0.5
    assert first["metrics"]["interruption_count"] > 0
    first.pop("wall_seconds"), second.pop("wall_seconds")
    assert first == second
