"""The verifier must fail loudly on the problems it exists to catch."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from spothedge.verify import check_fairness, check_trace, diff_metrics


def write_trace(tmp_path, values, recorded_sha=None):
    path = tmp_path / "demand.csv"
    pd.DataFrame({"minute": range(len(values)), "demand_vcpu": values}).to_csv(path, index=False)
    from spothedge.simulate.runner import sha256_file

    meta = {"sha256": recorded_sha or sha256_file(path)}
    (tmp_path / "demand.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return path


REAL_TRACE = Path(__file__).parents[1] / "experiments" / "traces" / "demand_30d.csv"


def reference_shape():
    """The committed reference trace: the only fixture whose envelope is known-good."""

    return pd.read_csv(REAL_TRACE)["demand_vcpu"].to_numpy()


def test_reference_envelope_passes(tmp_path):
    path = write_trace(tmp_path, reference_shape())
    result = check_trace(path)
    assert result.detail["rows"] == 43_200
    assert result.ok, result.detail["problems"]


def test_tampered_trace_fails_the_hash_check(tmp_path):
    path = write_trace(tmp_path, reference_shape(), recorded_sha="0" * 64)
    result = check_trace(path)
    assert not result.ok
    assert any("hash" in problem for problem in result.detail["problems"])


def test_wrong_envelope_is_reported(tmp_path):
    path = write_trace(tmp_path, np.full(1440, 70.0))
    problems = check_trace(path).detail["problems"]
    assert any("rows" in p for p in problems)
    assert any("min" in p for p in problems)
    assert any("ramp" in p for p in problems)


def test_fairness_flags_a_policy_that_saw_different_inputs():
    shared = {"demand_sha256": "abc", "seed": 1, "price": {"spot_discount": 0.65}}
    runs = {
        "p1": {"inputs": dict(shared)},
        "p3": {"inputs": {**shared, "seed": 2}},
    }
    result = check_fairness(runs)
    assert not result.ok
    assert result.detail["mismatches"] == {"p3": ["seed"]}


def test_diff_metrics_tolerates_last_bit_noise_only():
    assert diff_metrics({"cost_usd": 100.0}, {"cost_usd": 100.0 + 1e-9}) == {}
    assert "cost_usd" in diff_metrics({"cost_usd": 100.0}, {"cost_usd": 100.01})
    assert "node_launches" in diff_metrics({"node_launches": 5}, {"node_launches": 6})
