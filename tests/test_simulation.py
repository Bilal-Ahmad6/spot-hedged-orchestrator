import numpy as np

from spothedge.config import parse_config
from spothedge.simulate.interruptions import InterruptionConfig
from spothedge.simulate.runner import simulate


def config_1day():
    return parse_config(
        {
            "slo": {"p95LatencyMs": 150},
            "capacity": {"podCpuRequestMilli": 500},
            "policy": {"headroomH": 0.15, "lossFractionQ": 0.5, "drainSeconds": 20},
            "price": {"onDemandUsdPerVcpuHour": 0.04, "spotDiscount": 0.65},
            "workload": {"seed": 11},
            "experiment": {"horizonDays": 1, "tickSeconds": 60},
        }
    )


def test_same_seed_produces_identical_results():
    demand = np.full(1440, 80.0)
    interruptions = InterruptionConfig(
        model="correlated",
        correlated_prob_per_hour=2.0,
        correlated_q=0.5,
        notice_seconds=0,
    )
    first, _ = simulate(config_1day(), demand, "p2", interruptions, seed=11)
    second, _ = simulate(config_1day(), demand, "p2", interruptions, seed=11)
    assert first.to_dict() == second.to_dict()


def test_abrupt_reclaim_causes_measurable_loss():
    demand = np.full(1440, 80.0)
    abrupt = InterruptionConfig(
        model="correlated",
        correlated_prob_per_hour=2.0,
        correlated_q=0.5,
        notice_seconds=0,
    )
    graceful = InterruptionConfig(
        model="correlated",
        correlated_prob_per_hour=2.0,
        correlated_q=0.5,
        notice_seconds=120,
    )
    hard, _ = simulate(config_1day(), demand, "p2", abrupt, seed=11)
    soft, _ = simulate(config_1day(), demand, "p2", graceful, seed=11)

    assert hard.interruption_count > 0
    assert hard.lost_in_flight > 0
    assert soft.lost_in_flight == 0


def test_steady_state_has_no_failures_without_interruptions():
    demand = np.full(1440, 60.0)
    result, _ = simulate(
        config_1day(),
        demand,
        "p2",
        InterruptionConfig(model="none"),
        seed=11,
    )
    assert result.availability == 1.0
    assert result.lost_in_flight == 0
    assert result.violation_seconds == 0


def test_baselines_take_headroom_from_config():
    from spothedge.config import parse_config
    from spothedge.policy.baselines import build_baseline

    config = parse_config({"policy": {"headroomH": 0.30}})
    assert build_baseline("p1", config).target_utilisation == 1.0 / 1.30
    assert build_baseline("p2", config).headroom == 0.30
    # Default h keeps the recorded baselines unchanged.
    default = parse_config({})
    assert build_baseline("p1", default).target_utilisation == 1.0 / 1.15


def test_hedge_without_pool_spread_uses_one_spot_pool():
    from spothedge.model.types import Pool

    demand = np.full(240, 80.0)
    _, sim = simulate(
        config_1day(),
        demand,
        "p3",
        InterruptionConfig(model="none"),
        seed=1,
        policy_options={"spread_pools": False},
    )
    pools = {node.pool for node in sim._pool.nodes}
    assert Pool.SPOT_B not in pools
    assert Pool.SPOT_A in pools


def test_volatile_prices_change_spot_cost_only():
    from dataclasses import replace

    config = config_1day()
    volatile = replace(config, price=replace(config.price, volatile=True, volatile_period_hours=48))
    demand = np.full(1440, 80.0)
    flat, _ = simulate(config, demand, "p2", InterruptionConfig(model="none"), seed=1)
    wavy, _ = simulate(volatile, demand, "p2", InterruptionConfig(model="none"), seed=1)
    assert wavy.cost_by_pool["on-demand"] == flat.cost_by_pool["on-demand"]
    # First half of a 48 h period is above the static price.
    assert wavy.cost_by_pool["spot-a"] > flat.cost_by_pool["spot-a"]
