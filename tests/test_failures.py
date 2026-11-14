"""Violation causes are attributed correctly, and runs are classified consistently.

Each engine test builds a situation with exactly one plausible cause and checks
the tracker names it - the classifier is only useful if its labels can be
trusted when the report quotes them.
"""

import numpy as np
import pytest

from spothedge.analysis.failures import classify_run, error_budget_minutes, failure_table
from spothedge.config import parse_config
from spothedge.simulate.interruptions import InterruptionConfig
from spothedge.simulate.runner import simulate


def config(**policy):
    return parse_config(
        {
            "policy": {"headroomH": 0.15, "lossFractionQ": 0.1667, **policy},
            "price": {"spotDiscount": 0.65},
            "workload": {"seed": 5},
        }
    )


def dominant(result) -> str:
    causes = result.violation_causes
    return max(causes, key=causes.get)


def test_causes_sum_to_violation_seconds():
    demand = np.r_[np.full(300, 40.0), np.full(300, 130.0)]
    result, _ = simulate(config(), demand, "p1", InterruptionConfig(model="none"), seed=1)
    assert result.violation_seconds > 0
    assert sum(result.violation_causes.values()) == pytest.approx(result.violation_seconds)
    assert result.violation_episodes >= 1
    assert 0 < result.longest_violation_seconds <= result.violation_seconds


def test_reactive_scale_up_is_a_startup_delay():
    """P1 orders nodes when demand jumps; they take leadTime to boot."""

    demand = np.r_[np.full(300, 40.0), np.full(300, 130.0)]
    result, _ = simulate(
        config(leadTimeSeconds=180), demand, "p1", InterruptionConfig(model="none"), seed=1
    )
    assert dominant(result) == "startup_delay"


def test_total_spot_loss_exhausts_the_floor():
    """q = 1 with no notice: everything that is left is on-demand, and it is too small."""

    demand = np.full(720, 80.0)
    abrupt_total = InterruptionConfig(
        model="correlated", correlated_prob_per_hour=1.0, correlated_q=1.0, notice_seconds=0
    )
    result, _ = simulate(config(), demand, "p2", abrupt_total, seed=2)
    assert result.interruption_count > 0
    assert dominant(result) == "floor_exhausted"


def test_steady_load_without_shocks_has_no_causes():
    result, _ = simulate(
        config(), np.full(600, 60.0), "p3", InterruptionConfig(model="none"), seed=1
    )
    assert result.violation_causes == {}


def test_timeseries_slack_follows_equation_one():
    _, sim = simulate(
        config(),
        np.full(240, 80.0),
        "p3",
        InterruptionConfig(model="none"),
        seed=1,
        timeseries=True,
    )
    frame = sim.timeseries_frame()
    assert len(frame) == 240
    row = frame.iloc[-1]
    expected = (
        row.capacity_on_demand_vcpu + (1 - 0.1667) * row.capacity_spot_vcpu - row.demand_vcpu * 1.15
    )
    assert row.survival_slack_vcpu == pytest.approx(expected)
    # The hedge provisions for its assumed q, so steady-state slack is non-negative.
    assert (frame.survival_slack_vcpu.iloc[10:] >= 0).all()


# ---------------------------------------------------------------- run verdicts


def test_budget_is_43_minutes_for_30_days():
    assert error_budget_minutes(720.0) == pytest.approx(43.2)


def test_verdict_passes_inside_budget_and_names_the_dominant_cause_otherwise():
    ok = classify_run(
        {"availability": 0.9999, "violation_seconds": 600, "violation_causes": {}}, 720.0
    )
    assert ok.status == "pass" and ok.dominant_cause is None

    bad = classify_run(
        {
            "availability": 0.9985,
            "violation_seconds": 6000,
            "violation_causes": {"startup_delay": 1200, "reclaim_loss": 4800},
        },
        720.0,
    )
    assert bad.failed
    assert bad.dominant_cause == "reclaim_loss"
    assert len(bad.reasons) == 2


def test_failure_table_groups_and_counts():
    rows = [
        {
            "slice": "primary",
            "policy": "p1",
            "params": {"interruption": "peak"},
            "horizon_hours": 720.0,
            "metrics": {
                "availability": 0.997,
                "violation_seconds": 70000,
                "violation_causes": {"startup_delay": 70000},
            },
        },
        {
            "slice": "primary",
            "policy": "p1",
            "params": {"interruption": "peak"},
            "horizon_hours": 720.0,
            "metrics": {"availability": 1.0, "violation_seconds": 0, "violation_causes": {}},
        },
    ]
    (group,) = failure_table(rows)
    assert group["interruption"] == "peak"
    assert group["runs"] == 2 and group["failed"] == 1
    assert group["dominant_cause_counts"] == {"startup_delay": 1}
