"""The committed M5 matrix expands to the pre-registered cells, and resolves correctly."""

from pathlib import Path

import pytest

from spothedge.config import load_config
from spothedge.simulate.matrix_spec import load_matrix_spec, parse_matrix_spec

ROOT = Path(__file__).parents[1]
PRIMARY = ROOT / "experiments" / "configs" / "primary.yaml"


@pytest.fixture(scope="module")
def spec():
    return load_matrix_spec(PRIMARY)


def test_primary_matrix_has_the_preregistered_size(spec):
    cells = spec.cells()
    counts = {}
    for cell in cells:
        counts[cell.slice] = counts.get(cell.slice, 0) + 1
    assert counts == {
        "primary": 1200,
        "headroom": 900,
        "sensitivity": 360,
        "volatile": 120,
        "ablation": 240,
    }
    assert len(cells) == 2820
    assert len({cell.cell_id for cell in cells}) == len(cells), "cell ids must be unique"


def test_reference_workload_matches_the_proposal(spec):
    workload = spec.reference_workload
    assert (workload["minVcpu"], workload["meanVcpu"], workload["peakVcpu"]) == (40, 70, 160)
    assert workload["days"] == 30
    assert spec.defaults["discount"] == 0.65


def test_every_policy_in_a_group_sees_identical_parameters(spec):
    """Fairness: within one (slice, parameters, seed), only the policy differs."""

    by_key = {}
    for cell in spec.cells(only={"primary"}):
        key = (tuple(sorted(cell.varied.items())), cell.seed)
        by_key.setdefault(key, set()).add(tuple(sorted(cell.params.items())))
    assert all(len(params) == 1 for params in by_key.values())


def test_cell_resolution_reaches_config_interruptions_and_policy(spec):
    base = load_config(ROOT / spec.base_config)
    cell = next(
        c
        for c in spec.cells(only={"sensitivity"})
        if c.varied
        == {"interruption": "correlated", "q": 1.0, "leadTimeSeconds": 180, "noticeSeconds": 0}
    )
    config, interruptions, options = spec.cell_inputs(base, cell)
    assert interruptions.model == "correlated"
    assert interruptions.correlated_q == 1.0  # realised loss
    assert config.policy.loss_fraction_q == pytest.approx(0.1667)  # assumed loss unchanged
    assert config.policy.lead_time_seconds == 180
    assert interruptions.notice_seconds == 0 and config.policy.notice_seconds == 0
    assert options == {}


def test_peak_scenario_uses_the_trace_p90(spec):
    base = load_config(ROOT / spec.base_config)
    cell = next(c for c in spec.cells(only={"primary"}) if c.params["interruption"] == "peak")
    _, interruptions, _ = spec.cell_inputs(base, cell)
    assert interruptions.model == "peak"
    assert interruptions.peak_threshold_vcpu == 127.5


def test_ablation_variants_resolve(spec):
    base = load_config(ROOT / spec.base_config)
    resolved = {}
    for cell in spec.cells(only={"ablation"}):
        if cell.seed == 1 and cell.params["discount"] == 0.65:
            resolved[cell.params["variant"]] = spec.cell_inputs(base, cell)
    assert resolved["no-drain-headroom"][0].policy.drain_headroom_vcpu == 0
    assert resolved["no-floor"][0].policy.on_demand_floor_vcpu == 0
    assert resolved["no-floor"][0].policy.on_demand_floor_fraction == 0
    assert resolved["no-lead-shift"][2] == {"use_lead_forecast": False}
    assert resolved["no-diversity"][2] == {"spread_pools": False}


def test_volatile_slice_turns_on_volatile_billing(spec):
    base = load_config(ROOT / spec.base_config)
    cell = spec.cells(only={"volatile"})[0]
    config, _, _ = spec.cell_inputs(base, cell)
    assert config.price.volatile is True


def test_unknown_parameter_is_rejected():
    with pytest.raises(ValueError, match="unknown parameters"):
        parse_matrix_spec(
            {"slices": {"x": {"policies": ["p1"], "seeds": 1, "grid": {"discont": [0.5]}}}}
        )


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError, match="unknown interruption scenario"):
        parse_matrix_spec(
            {
                "interruptionModels": {"independent": {"model": "independent"}},
                "slices": {
                    "x": {"policies": ["p1"], "seeds": 1, "fixed": {"interruption": "correlatd"}}
                },
            }
        )
