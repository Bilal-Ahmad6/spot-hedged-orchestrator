"""Interruption models I1-I4: scenario semantics, not just determinism."""

import random

from spothedge.model.types import Pool
from spothedge.simulate.interruptions import InterruptionConfig, InterruptionModel
from spothedge.simulate.nodes import SimNode


def spot_nodes(count: int = 10) -> list[SimNode]:
    return [
        SimNode(
            node_id=f"spot-{i}",
            pool=Pool.SPOT_A if i % 2 else Pool.SPOT_B,
            instance_type="c6i.xlarge",
            vcpu=4,
            allocatable_vcpu=3.7,
            launched_at=0.0,
            ready_at=0.0,
        )
        for i in range(count)
    ]


def events_over_day(config: InterruptionConfig, demand_vcpu: float) -> int:
    model = InterruptionModel(config, random.Random(3))
    nodes = spot_nodes()
    return sum(len(model.poll(t * 60.0, 60.0, nodes, demand_vcpu)) for t in range(1440))


def test_peak_model_is_silent_below_the_peak_threshold():
    """Regression: model="peak" used to behave exactly like "correlated"."""

    config = InterruptionConfig(
        model="peak", correlated_prob_per_hour=5.0, peak_threshold_vcpu=127.5
    )
    assert events_over_day(config, demand_vcpu=60.0) == 0
    assert events_over_day(config, demand_vcpu=150.0) > 0


def test_correlated_model_ignores_the_peak_threshold():
    config = InterruptionConfig(
        model="correlated", correlated_prob_per_hour=5.0, peak_threshold_vcpu=127.5
    )
    assert events_over_day(config, demand_vcpu=60.0) > 0


def test_correlated_event_takes_at_least_q_of_spot_capacity():
    config = InterruptionConfig(model="correlated", correlated_prob_per_hour=1e6, correlated_q=0.5)
    model = InterruptionModel(config, random.Random(1))
    nodes = spot_nodes(10)
    events = model.poll(0.0, 60.0, nodes, 100.0)
    assert len(events) == 5
