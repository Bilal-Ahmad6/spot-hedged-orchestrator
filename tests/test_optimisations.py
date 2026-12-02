"""Unit tests for the P3+ mechanisms (docs/07-optimisations.md).

Each mechanism is a switch on ``HedgedPolicy`` whose default reproduces P3; the
end-to-end proof that P3 is unchanged is ``spothedge verify`` (regression cells).
"""

from collections import Counter
from dataclasses import replace

import numpy as np
import pytest

from spothedge.config import parse_config
from spothedge.model.types import Forecast, ForecastPoint, Pool
from spothedge.policy.base import DecisionContext
from spothedge.policy.hedged import P3_PLUS_OPTIONS, HedgedPolicy, build_hedged_plus
from spothedge.simulate.interruptions import InterruptionConfig
from spothedge.simulate.matrix_spec import parse_matrix_spec
from spothedge.simulate.runner import simulate
from spothedge.trace import day_block_bootstrap

CONFIG = parse_config({"policy": {"lossFractionQ": 1 / 6, "headroomH": 0.15}})


def ctx(
    demand=80.0,
    p90=None,
    node_counts=None,
    capacity=None,
    now=0.0,
    multiplier=1.0,
    deficit=0.0,
    config=CONFIG,
):
    p90 = demand if p90 is None else p90
    forecast = Forecast(points=tuple(ForecastPoint(s, demand, p90) for s in range(0, 1801, 60)))
    return DecisionContext(
        now_seconds=now,
        demand_vcpu=demand,
        forecast=forecast,
        capacity_by_pool=capacity or dict.fromkeys(Pool, 0.0),
        node_counts=node_counts or {},
        config=config,
        catalogue=config.catalogue(),
        prices=config.price_table(),
        reclaim_deficit_vcpu=deficit,
        spot_price_multiplier=multiplier,
    )


def capacity(plan, catalogue, pool=None):
    return sum(
        catalogue[name].allocatable_vcpu * n
        for (p, name), n in plan.nodes.items()
        if pool is None or p is pool
    )


# ----------------------------------------------------------- stress floor


def test_stress_floor_satisfies_both_survival_constraints():
    policy = HedgedPolicy(stress_q=1 / 3)
    plan = policy.decide(ctx(demand=80.0))
    cat = CONFIG.catalogue()
    od = capacity(plan, cat, Pool.ON_DEMAND)
    spot = capacity(plan, cat) - od
    effective = 80 * 1.15 + CONFIG.policy.drain_headroom_vcpu
    assert od + (1 - 1 / 6) * spot >= effective - 1e-6  # assumed q, with headroom
    assert od + (1 - 1 / 3) * spot >= 80 - 1e-6  # stress q, no headroom


def test_stress_floor_is_cheaper_than_the_fixed_fraction_floor():
    p3 = HedgedPolicy().decide(ctx(demand=80.0))
    stress = HedgedPolicy(stress_q=1 / 3).decide(ctx(demand=80.0))
    assert stress.predicted_cost_per_hour < p3.predicted_cost_per_hour


def test_stress_mix_is_at_least_as_good_as_brute_force():
    policy = HedgedPolicy(stress_q=0.4)
    od, spot = policy._stress_mix(100.0, 85.0, 8.0, 1 / 6, 0.014, 0.04, 0.85)
    grid = np.linspace(0, 99.0, 99_001)
    costs = np.maximum.reduce([np.full_like(grid, 8.0), 100.0 - (5 / 6) * grid, 85.0 - 0.6 * grid])
    best = float(np.min(costs * 0.04 + grid * 0.014))
    exact = od * 0.04 + spot * 0.014
    assert exact <= best + 1e-12  # the breakpoint is exact, the grid only approximates it
    assert exact == pytest.approx(best, rel=1e-3)
    assert od + (5 / 6) * spot >= 100.0 - 1e-9 and od + 0.6 * spot >= 85.0 - 1e-9


# ---------------------------------------------------------- mixed shapes


def test_mixed_shapes_use_a_large_bulk_and_a_small_remainder():
    policy = HedgedPolicy(mixed_shapes=True, base_vcpu=8)
    plan = policy.decide(ctx(demand=80.0))
    shapes = Counter(name for (_, name), n in plan.nodes.items() for _ in range(n))
    assert "c6i.2xlarge" in shapes  # 8 vCPU bulk
    assert set(shapes) <= {"c6i.2xlarge", "c6i.large"}  # remainder on 2 vCPU
    per_pool = Counter()
    for (pool, name), n in plan.nodes.items():
        if name == "c6i.large":
            per_pool[pool] += n
    # Never more top-up nodes than it takes to replace them with one base node.
    assert all(n * 2 < 8 for n in per_pool.values())


def test_spot_base_shape_puts_spot_bulk_on_smaller_nodes():
    # 8-vCPU on-demand bulk, 4-vCPU spot bulk: an abrupt spot reclaim takes
    # out half the pods per node.
    policy = HedgedPolicy(mixed_shapes=True, base_vcpu=8, spot_base_vcpu=4)
    plan = policy.decide(ctx(demand=80.0))
    spot_shapes = {name for (pool, name) in plan.nodes if pool.is_spot}
    od_shapes = {name for (pool, name) in plan.nodes if not pool.is_spot}
    assert "c6i.xlarge" in spot_shapes and "c6i.2xlarge" not in spot_shapes
    assert "c6i.2xlarge" in od_shapes
    # The held shapes survive a state round trip (decision replay).
    clone = HedgedPolicy(mixed_shapes=True, base_vcpu=8, spot_base_vcpu=4)
    clone.load_state(policy.state())
    assert clone.decide(ctx(demand=80.0)).nodes == policy.decide(ctx(demand=80.0)).nodes


def test_mixed_counts_round_up_when_top_up_costs_as_much_as_a_base_node():
    cat = CONFIG.catalogue()
    base, top = cat["c6i.2xlarge"], cat["c6i.large"]
    # 7.5 vCPU remainder would need 5 small nodes (10 vCPU) > one 8-vCPU node.
    assert HedgedPolicy._mixed_counts(ctx(), Pool.ON_DEMAND, 7.5, base, top) == (1, 0)
    assert HedgedPolicy._mixed_counts(ctx(), Pool.ON_DEMAND, 9.0, base, top) == (1, 1)


def test_make_before_break_keeps_nodes_while_the_plan_boots():
    policy = HedgedPolicy(mixed_shapes=True, base_vcpu=8, make_before_break=True)
    small = {(Pool.ON_DEMAND, "c6i.large"): 6}
    # Six ready 2-vCPU nodes; the replan wants 8-vCPU nodes that are not ready.
    plan = policy.decide(
        ctx(
            demand=40.0,
            node_counts=small,
            capacity={Pool.ON_DEMAND: 6 * 1.7, Pool.SPOT_A: 0.0, Pool.SPOT_B: 0.0},
        )
    )
    assert plan.nodes.get((Pool.ON_DEMAND, "c6i.large"), 0) >= 6


# ------------------------------------------------------- lead time / ramp


def test_window_lookahead_holds_capacity_through_a_forecast_dip():
    # Forecast falls 2 vCPU per minute: the point lookahead (t + 90 s -> the
    # 120 s grid point) already plans for the dip; the window keeps planning for
    # the largest P90 until the next decision's nodes can land (t + 150 s).
    points = tuple(ForecastPoint(s, 90.0 - s / 30, 90.0 - s / 30) for s in range(0, 1801, 60))
    context = replace(ctx(demand=90.0), forecast=Forecast(points=points))
    window = HedgedPolicy(lookahead="window")
    window.decide(context)
    point = HedgedPolicy()
    point.decide(context)
    assert window.last_explain["forecastDemandVcpu"] == pytest.approx(90.0)
    assert point.last_explain["forecastDemandVcpu"] == pytest.approx(86.0)


def test_ramp_buffer_only_adds_capacity_on_rising_demand():
    policy = HedgedPolicy(ramp_buffer=True)
    for minute, demand in enumerate([60, 62, 64, 66, 68, 70, 72]):
        policy.decide(ctx(demand=float(demand), now=minute * 60.0))
    rising = policy.last_explain["rampBufferVcpu"]
    assert rising == pytest.approx(2.0 * 2.5)  # 2 vCPU/min x (90 s + 60 s)
    falling = HedgedPolicy(ramp_buffer=True)
    for minute, demand in enumerate([72, 70, 68, 66, 64, 62, 60]):
        falling.decide(ctx(demand=float(demand), now=minute * 60.0))
    assert falling.last_explain["rampBufferVcpu"] == 0.0


def test_dynamic_drain_headroom_is_one_node_when_notice_is_short():
    policy = HedgedPolicy(dynamic_drain_headroom=True)
    policy.decide(ctx())
    assert policy.last_explain["drainHeadroomVcpu"] == pytest.approx(3.7)  # one 4-vCPU node
    long_notice = parse_config({"policy": {"noticeSeconds": 600}})
    policy = HedgedPolicy(dynamic_drain_headroom=True)
    policy.decide(ctx(config=long_notice))
    assert policy.last_explain["drainHeadroomVcpu"] == 0.0


# ----------------------------------------------------------- price / q


def test_price_aware_policy_drops_spot_above_break_even():
    aware = HedgedPolicy(price_aware=True)
    # Spot at 0.35 x on-demand; a 2.5x spike makes it 0.875 x: discount 12.5 % < q.
    plan = aware.decide(ctx(multiplier=2.5))
    assert aware.last_explain["useSpot"] is False
    assert all(pool is Pool.ON_DEMAND for (pool, _) in plan.nodes)
    taker = HedgedPolicy()
    taker.decide(ctx(multiplier=2.5))
    assert taker.last_explain["useSpot"] is True


def test_adaptive_q_rises_after_a_worse_than_assumed_loss_and_never_falls_below():
    policy = HedgedPolicy(adaptive_q=True)
    spot = {Pool.ON_DEMAND: 20.0, Pool.SPOT_A: 30.0, Pool.SPOT_B: 30.0}
    policy.decide(ctx(capacity=spot))
    policy.decide(ctx(capacity=spot, deficit=30.0, now=60.0))  # lost 3/8 of spot
    assert policy._q(ctx()) > 1 / 6
    calm = HedgedPolicy(adaptive_q=True)
    calm.decide(ctx(capacity=spot))
    calm.decide(ctx(capacity=spot, deficit=1.0, now=60.0))  # tiny loss
    assert calm._q(ctx()) == pytest.approx(1 / 6)


# ------------------------------------------------------------- conformal


def test_conformal_p90_reaches_nominal_coverage_on_a_heteroscedastic_series():
    rng = np.random.default_rng(1)
    policy = HedgedPolicy(conformal=True, conformal_window=500)
    for minute in range(3000):
        level = 80.0 + 20 * np.sin(minute / 200)
        actual = level + rng.normal(0, 2 + 3 * (minute % 400 > 200))
        forecast = Forecast(
            points=tuple(ForecastPoint(s, level, level + 1.0) for s in range(0, 1801, 60))
        )
        policy.decide(replace(ctx(demand=float(actual), now=minute * 60.0), forecast=forecast))
    coverage = policy.coverage_hits / policy.coverage_total
    assert 0.85 <= coverage <= 0.95


# ----------------------------------------------------- P3+ / simulation


def test_p3_plus_options_are_valid_and_named():
    policy = build_hedged_plus()
    assert policy.name == P3_PLUS_OPTIONS["name"]
    assert policy.stress_q == pytest.approx(1 / 3)


def test_reclaims_are_tracked_to_recovery_with_notice():
    demand = np.full(1440, 80.0)
    config = parse_config({"experiment": {"horizonDays": 1}})
    result, _ = simulate(
        config,
        demand,
        "p3",
        InterruptionConfig(model="correlated", correlated_prob_per_hour=1.0, correlated_q=0.3),
        seed=2,
    )
    assert result.interruption_count > 0
    assert result.recovery_seconds  # noticed reclaims now count (they did not before)
    assert len(result.reschedule_seconds) == len(result.recovery_seconds)
    assert all(
        r >= s for r, s in zip(result.recovery_seconds, result.reschedule_seconds, strict=True)
    )


# ------------------------------------------------------------- traces


def test_day_block_bootstrap_keeps_days_and_envelope():
    values = np.concatenate([np.full(1440, float(d)) for d in range(14)])
    boot = day_block_bootstrap(values, seed=3)
    assert boot.shape == values.shape
    days = boot.reshape(14, 1440)[:, 0]
    assert set(days) <= set(range(14))
    # Weekend slots draw weekend days only (positions 5, 6 mod 7).
    for position, source in enumerate(days):
        assert ((position % 7) >= 5) == ((int(source) % 7) >= 5)
    assert not np.array_equal(boot, values)
    assert np.array_equal(day_block_bootstrap(values, seed=0), values)
    assert np.array_equal(day_block_bootstrap(values, seed=3), boot)


def test_matrix_spec_accepts_named_traces_and_rejects_unknown_ones():
    spec = {
        "traces": {"boot1": {"bootstrapSeed": 1}},
        "interruptionModels": {"correlated": {"model": "correlated"}},
        "slices": {
            "t": {
                "policies": ["p3plus"],
                "seeds": 1,
                "fixed": {"interruption": "correlated"},
                "grid": {"trace": ["boot1"]},
            }
        },
    }
    cells = parse_matrix_spec(spec).cells()
    assert cells[0].params["trace"] == "boot1"
    spec["slices"]["t"]["grid"]["trace"] = ["nope"]
    with pytest.raises(ValueError, match="unknown trace"):
        parse_matrix_spec(spec)
