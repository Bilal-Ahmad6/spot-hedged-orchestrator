"""H5 / A5: every decision record replays to the identical plan.

The runtime is driven over the real trace (time-scaled, so 1 s = 1 min) with an
in-memory actuator and occasional reclaim notices, then each logged record is
replayed through a freshly built policy. A5 asks for 1,000 identical replays;
this checks 1,000 per hedge variant plus the HPA baseline.
"""

import json
import random
from pathlib import Path

import pytest

from spothedge.config import load_config, parse_config
from spothedge.controller.replay import read_log, replay_log, replay_record
from spothedge.controller.runtime import ControllerRuntime, Override, TraceReplaySource
from spothedge.model.types import ClusterState, Pool
from spothedge.policy.baselines import OnDemandHpa
from spothedge.policy.hedged import build_hedged, build_hedged_plus, build_hedged_plus_v2

TRACE = Path("experiments/traces/demand_30d.csv")
START = 1_000_000.0


class MemoryActuator:
    """Applies plans instantly and injects seeded reclaim notices."""

    def __init__(self, seed: int = 3):
        self.nodes: dict = {}
        self.rng = random.Random(seed)
        self.pending: list[tuple[str, float, float]] = []

    def current(self) -> ClusterState:
        return ClusterState(nodes=dict(self.nodes))

    def ensure(self, plan, now_seconds):
        self.nodes = {key: count for key, count in plan.nodes.items() if count > 0}
        return {"launched": [], "drained": []}

    def drain(self, node_name, delete_after_seconds):
        self.pending = [p for p in self.pending if p[0] != node_name]

    def reap(self, now_seconds):
        return []

    def pending_reclaims(self, now_seconds):
        spot = [key for key in self.nodes if key[0] is not Pool.ON_DEMAND]
        if spot and not self.pending and self.rng.random() < 0.02:
            pool, name = self.rng.choice(spot)
            self.pending.append((f"{pool.value}-{name}", 3.7, now_seconds + 120))
        return list(self.pending)


def run_ticks(tmp_path, policy, ticks=1000, override=None):
    config = load_config("configs/base.yaml")
    runtime = ControllerRuntime(
        config=config,
        policy=policy,
        actuator=MemoryActuator(),
        source=TraceReplaySource(TRACE, time_scale=60.0, start=START - 1440 * 60 / 60.0),
        log_path=tmp_path / "decisions.jsonl",
        started_at=START,
    )
    if override is not None:
        runtime.override = override
    for tick in range(ticks):
        runtime.tick(START + tick)
    return config, read_log(tmp_path / "decisions.jsonl")


@pytest.mark.parametrize(
    "factory",
    [
        build_hedged,
        build_hedged_plus,
        # A short conformal window so the calibrated branch is exercised.
        lambda: build_hedged_plus({"conformal": True, "conformal_window": 120}),
        build_hedged_plus_v2,
        OnDemandHpa,
    ],
    ids=["p3", "p3plus", "p3plus-conformal", "p3plus2", "p1"],
)
def test_a5_one_thousand_records_replay_identically(tmp_path, factory):
    config, records = run_ticks(tmp_path, factory())
    assert len(records) == 1000
    report = replay_log(records, config)
    assert report["mismatches"] == []
    assert report["identical"] == 1000


def test_records_carry_the_eq1_terms(tmp_path):
    _, records = run_ticks(tmp_path, build_hedged(), ticks=50)
    record = records[-1]
    constraints = record["constraints"]
    for key in (
        "forecastDemandVcpu",
        "headroomH",
        "lossFractionQ",
        "spotPriceUsdPerVcpuHour",
        "survivalLhs",
        "survivalRhs",
        "survivalSlack",
        "breakEvenDiscount",
        "status",
    ):
        assert key in constraints, key
    assert constraints["survivalSlack"] == pytest.approx(
        constraints["survivalLhs"] - constraints["survivalRhs"], abs=1e-3
    )
    assert constraints["survivalRhs"] == pytest.approx(
        constraints["forecastDemandVcpu"] * (1 + constraints["headroomH"]), abs=1e-3
    )
    assert constraints["status"] == "SATISFIED"
    mix = record["plan"]["nodeMix"]
    assert mix["onDemandVcpu"] > 0 and mix["spotVcpu"] > 0
    assert record["schemaVersion"] == "1.1"
    json.dumps(record)  # serialisable


def test_replay_refuses_a_different_config(tmp_path):
    _, records = run_ticks(tmp_path, build_hedged(), ticks=5)
    other = parse_config({"policy": {"headroomH": 0.3}})
    with pytest.raises(ValueError, match="config"):
        replay_record(records[-1], other)


def test_force_on_demand_override_drains_all_spot(tmp_path):
    override = Override(force_on_demand=True, reason="incident INC-42")
    config, records = run_ticks(tmp_path, build_hedged(), ticks=30, override=override)
    for record in records:
        assert record["reason"] == "MANUAL_OVERRIDE_FORCE_ON_DEMAND"
        assert record["override"] == {"forceOnDemand": True, "reason": "incident INC-42"}
        assert all(key.startswith("on-demand/") for key in record["plan"]["nodes"])
        assert record["plan"]["nodeMix"]["spotVcpu"] == 0
        # The override never provides less capacity than the policy wanted.
        assert (
            record["plan"]["nodeMix"]["onDemandVcpu"]
            >= record["constraints"]["effectiveDemandVcpu"] - 1e-6
        )
        assert record["plan"]["policyNodes"]
    # The policy's own decisions are still replayable under the override.
    assert replay_log(records, config)["mismatches"] == []


class FlakySource:
    """Fails on demand between ``fail_from`` and ``fail_until`` (seconds)."""

    def __init__(self, fail_from, fail_until, value=80.0):
        self.fail_from, self.fail_until, self.value = fail_from, fail_until, value

    def demand(self, now_seconds):
        if self.fail_from <= now_seconds < self.fail_until:
            raise ConnectionError("prometheus unreachable")
        return self.value

    def prefill(self, now_seconds):
        return [self.value] * 1440


def test_fail_static_uses_last_value_then_freezes_the_plan(tmp_path):
    config = load_config("configs/base.yaml")
    actuator = MemoryActuator()
    runtime = ControllerRuntime(
        config=config,
        policy=build_hedged(),
        actuator=actuator,
        source=FlakySource(fail_from=120, fail_until=1000),
        log_path=tmp_path / "decisions.jsonl",
        started_at=0.0,
    )
    records = [runtime.tick(float(t)) for t in range(0, 1200, 60)]
    by_time = {int(r["inputs"]["nowSeconds"]): r for r in records}
    # Within 5 minutes of the last good value: keep deciding on the last value.
    assert by_time[180]["inputs"]["degraded"].startswith("DEMAND_LAST_VALUE")
    assert by_time[180]["reason"] != "DEGRADED_FAIL_STATIC"
    # Stale for more than 5 minutes: freeze, touch nothing, log it.
    frozen = [r for r in records if r["reason"] == "DEGRADED_FAIL_STATIC"]
    assert frozen and all(r["action"] == {"launched": [], "drained": []} for r in frozen)
    assert all(r["plan"]["nodes"] == frozen[0]["plan"]["nodes"] for r in frozen)
    # Recovers on its own when the source comes back.
    assert by_time[1020]["reason"] != "DEGRADED_FAIL_STATIC"


def test_policy_exception_is_fail_static(tmp_path):
    class Broken:
        name = "broken"

        def decide(self, ctx):
            raise RuntimeError("bug")

    config = load_config("configs/base.yaml")
    actuator = MemoryActuator()
    actuator.nodes = {(Pool.ON_DEMAND, "c6i.xlarge"): 3}
    runtime = ControllerRuntime(
        config=config,
        policy=Broken(),
        actuator=actuator,
        source=FlakySource(0, 0),
        log_path=tmp_path / "decisions.jsonl",
        started_at=0.0,
    )
    record = runtime.tick(0.0)
    assert record["reason"] == "DEGRADED_FAIL_STATIC"
    assert "POLICY_ERROR" in record["inputs"]["degraded"]
    assert actuator.nodes == {(Pool.ON_DEMAND, "c6i.xlarge"): 3}


def test_exporter_renders_decision_gauges(tmp_path):
    from spothedge.metrics.exporter import DecisionExporter

    _, records = run_ticks(tmp_path, build_hedged(), ticks=3)
    exporter = DecisionExporter()
    for record in records:
        exporter.observe(record)
    exporter.observe_reclaim("spot-a")
    text = exporter.render()
    assert "# TYPE spothedge_survival_slack_vcpu gauge" in text
    assert 'spothedge_capacity_vcpu{pool="on-demand"}' in text
    assert "spothedge_decisions_total 3" in text
    assert 'spothedge_reclaim_notices_total{pool="spot-a"} 1' in text
    assert "spothedge_override_force_on_demand 0" in text
