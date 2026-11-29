"""Controller runtime: the same policy, driven by a cluster instead of a simulator.

The runtime is deliberately thin. It obtains demand, builds the same
``DecisionContext`` the simulator builds, calls the same policy object, hands the
plan to an actuator, and appends one auditable record. No policy logic lives here.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from spothedge.config import Config, load_config
from spothedge.controller.explain import SCHEMA_VERSION, context_inputs, explain_decision
from spothedge.controller.replay import config_digest, policy_identity, policy_state
from spothedge.forecast.seasonal import HistoryView, SeasonalNaiveForecaster
from spothedge.model.types import DecisionRecord, Plan, Pool
from spothedge.policy.base import DecisionContext
from spothedge.policy.baselines import build_baseline, nodes_for
from spothedge.policy.hedged import build_hedged, build_hedged_plus, build_hedged_plus_v2


class DemandSource(Protocol):
    def demand(self, now_seconds: float) -> float: ...

    def prefill(self, now_seconds: float) -> list[float]: ...


class TraceReplaySource:
    """Replays the demand trace at ``time_scale`` × wall-clock speed."""

    def __init__(self, csv_path: Path, time_scale: float, start: float | None = None) -> None:
        import pandas as pd

        self.values = pd.read_csv(csv_path)["demand_vcpu"].to_numpy(dtype=float)
        self.time_scale = time_scale
        self.start = time.time() if start is None else start

    def _minute(self, now_seconds: float) -> int:
        elapsed = (now_seconds - self.start) * self.time_scale
        return max(0, int(elapsed // 60))

    def demand(self, now_seconds: float) -> float:
        index = min(self._minute(now_seconds), len(self.values) - 1)
        return float(self.values[index])

    def prefill(self, now_seconds: float) -> list[float]:
        minute = min(self._minute(now_seconds), len(self.values) - 1)
        start = max(0, minute - 1440)
        return [float(v) for v in self.values[start:minute]]


class PrometheusSource:
    """Demand from a PromQL query, converted from rps to vCPU equivalents."""

    def __init__(self, base_url: str, query: str, rps_per_vcpu: float = 20.0) -> None:
        import urllib.parse
        import urllib.request

        self.base_url = base_url.rstrip("/")
        self.query = query
        self.rps_per_vcpu = rps_per_vcpu
        self._urllib = urllib.request
        self._parse = urllib.parse

    def demand(self, now_seconds: float) -> float:
        url = f"{self.base_url}/api/v1/query?query={self._parse.quote(self.query)}"
        with self._urllib.urlopen(url, timeout=5) as response:
            payload = json.load(response)
        result = payload["data"]["result"]
        if not result:
            raise RuntimeError("empty Prometheus result")
        rps = float(result[0]["value"][1])
        return rps / self.rps_per_vcpu

    def prefill(self, now_seconds: float) -> list[float]:
        return []


@dataclass
class Override:
    """Operator override from ``HedgedService.spec.manualOverride``.

    ``force_on_demand`` replaces whatever the policy planned by an all-on-demand
    plan with the same capacity (never less than the policy's effective demand),
    so every spot node is drained by the next reconcile. The policy still runs
    every tick, so its state stays current and leaving the override is smooth.
    """

    force_on_demand: bool = False
    reason: str = ""


def force_on_demand_plan(plan: Plan, ctx: DecisionContext, effective_vcpu: float) -> Plan:
    """All capacity on on-demand nodes of the largest shape the plan already uses."""

    catalogue = ctx.catalogue
    names = [name for (_, name), count in plan.nodes.items() if count > 0]
    if names:
        instance = max((catalogue[n] for n in names), key=lambda i: (i.vcpu, i.name))
    else:
        target_vcpu = ctx.config.policy.shape_vcpu
        instance = min(catalogue.values(), key=lambda i: (abs(i.vcpu - target_vcpu), i.vcpu))
    target = max(plan.capacity_vcpu(catalogue), effective_vcpu)
    count = nodes_for(target, instance)
    nodes = {(Pool.ON_DEMAND, instance.name): count} if count else {}
    cost = count * ctx.prices.usd_per_hour(Pool.ON_DEMAND, instance)
    return Plan(nodes=nodes, predicted_cost_per_hour=cost, solver_status="OVERRIDE")


@dataclass
class ControllerRuntime:
    config: Config
    policy: object
    actuator: object
    source: DemandSource
    log_path: Path
    history: list[float] = field(default_factory=list)
    forecaster: SeasonalNaiveForecaster = field(default_factory=SeasonalNaiveForecaster)
    started_at: float = field(default_factory=time.time)
    decisions: int = 0
    override: Override = field(default_factory=Override)
    #: Optional ``DecisionExporter``; every record is also exported to Prometheus.
    exporter: object | None = None
    _seen_reclaims: set = field(default_factory=set)
    #: docs/02 section 10: use the last demand value while the source fails;
    #: after this many seconds without a good value, freeze the plan.
    stale_after_seconds: float = 300.0
    _last_good: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        self.history = list(self.source.prefill(self.started_at))
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def _reclaim_deficit(self, now_seconds: float) -> float:
        getter = getattr(self.actuator, "pending_reclaims", None)
        if getter is None:
            return 0.0
        return sum(capacity for _, capacity, _ in getter(now_seconds))

    def _service_reclaims(self, now_seconds: float, demand: float, capacity: float) -> None:
        getter = getattr(self.actuator, "pending_reclaims", None)
        if getter is None:
            return
        drain_seconds = float(self.config.policy.drain_seconds)
        spare = capacity - demand
        for name, node_capacity, deadline in sorted(getter(now_seconds), key=lambda r: r[2]):
            if now_seconds + drain_seconds >= deadline or spare >= node_capacity:
                self.actuator.drain(name, now_seconds + drain_seconds)
                spare -= node_capacity

    def _read_demand(self, now_seconds: float) -> tuple[float | None, str | None]:
        """(demand, degradation) - the last good value while the source fails."""

        try:
            demand = float(self.source.demand(now_seconds))
        except Exception as exc:  # noqa: BLE001 - any source failure degrades, never crashes
            if self._last_good is None:
                return None, f"DEMAND_SOURCE_DOWN: {type(exc).__name__}"
            seen_at, value = self._last_good
            if now_seconds - seen_at > self.stale_after_seconds:
                return None, f"DEMAND_STALE_{now_seconds - seen_at:.0f}s"
            return value, f"DEMAND_LAST_VALUE: {type(exc).__name__}"
        self._last_good = (now_seconds, demand)
        return demand, None

    def _fail_static(self, now_seconds: float, why: str) -> dict:
        """Touch no node, keep the workload running, and say so in the log."""

        state = self.actuator.current()
        self.decisions += 1
        record = DecisionRecord(
            schema_version=SCHEMA_VERSION,
            decision_id=DecisionRecord.new_id(),
            tick=self.decisions,
            inputs={
                "nowSeconds": now_seconds,
                "nodeCounts": {f"{p.value}/{n}": c for (p, n), c in state.nodes.items()},
                "degraded": why,
            },
            constraints={"status": "NOT_EVALUATED"},
            plan={
                "nodes": {f"{p.value}/{n}": c for (p, n), c in state.nodes.items()},
                "solverStatus": "FAIL_STATIC",
            },
            reason="DEGRADED_FAIL_STATIC",
            solver={"name": "none"},
            action={"launched": [], "drained": []},
        ).to_dict()
        record["override"] = {
            "forceOnDemand": self.override.force_on_demand,
            "reason": self.override.reason,
        }
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        return record

    def tick(self, now_seconds: float) -> dict:
        demand, degraded = self._read_demand(now_seconds)
        if demand is None:
            return self._fail_static(now_seconds, degraded or "DEMAND_UNAVAILABLE")
        self.history.append(demand)
        view = HistoryView(self.history, len(self.history))
        self.forecaster.update(view)
        forecast = self.forecaster.forecast(view)

        state = self.actuator.current()
        catalogue = self.config.catalogue()
        capacity_by_pool = dict.fromkeys(Pool, 0.0)
        for (pool, name), count in state.nodes.items():
            instance = catalogue.get(name)
            if instance is not None:
                capacity_by_pool[pool] += instance.allocatable_vcpu * count

        context = DecisionContext(
            now_seconds=now_seconds,
            demand_vcpu=demand,
            forecast=forecast,
            capacity_by_pool=capacity_by_pool,
            node_counts=dict(state.nodes),
            config=self.config,
            catalogue=catalogue,
            prices=self.config.price_table(),
            reclaim_deficit_vcpu=self._reclaim_deficit(now_seconds),
        )
        state_before = policy_state(self.policy)
        try:
            policy_plan = self.policy.decide(context)
        except Exception as exc:  # noqa: BLE001 - a policy bug must not move nodes
            if state_before is not None:
                self.policy.load_state(state_before)
            return self._fail_static(now_seconds, f"POLICY_ERROR: {type(exc).__name__}: {exc}")
        explained = explain_decision(context, policy_plan, self.policy)
        plan = policy_plan
        reason = explained["reason"]
        if self.override.force_on_demand:
            constraints = explained["constraints"]
            effective = float(constraints.get("effectiveDemandVcpu", constraints["survivalRhs"]))
            plan = force_on_demand_plan(policy_plan, context, effective)
            reason = "MANUAL_OVERRIDE_FORCE_ON_DEMAND"
        actions = self.actuator.ensure(plan, now_seconds)
        self._service_reclaims(now_seconds, demand, sum(capacity_by_pool.values()))

        plan_section = explained["plan"]
        if plan is not policy_plan:
            plan_section = {
                **explain_decision(context, plan, self.policy)["plan"],
                "policyNodes": explained["plan"]["nodes"],
            }
        self.decisions += 1
        record = DecisionRecord(
            schema_version=SCHEMA_VERSION,
            decision_id=DecisionRecord.new_id(),
            tick=self.decisions,
            inputs={
                **context_inputs(context, state_before),
                "forecastP90Vcpu": round(
                    forecast.at(self.config.policy.lead_time_seconds).vcpu_p90, 3
                ),
                "drainingNodes": list(state.draining),
            },
            constraints=explained["constraints"],
            plan=plan_section,
            reason=reason,
            solver={"name": "closed-form" if "Hedged" in type(self.policy).__name__ else "rule"},
            action={
                "launched": actions.get("launched", []),
                "drained": actions.get("drained", []),
            },
        ).to_dict()
        record["policy"] = policy_identity(self.policy)
        record["configDigest"] = config_digest(self.config)
        record["override"] = {
            "forceOnDemand": self.override.force_on_demand,
            "reason": self.override.reason,
        }
        if degraded:
            record["inputs"]["degraded"] = degraded
        if self.exporter is not None:
            self.exporter.observe(record)
            getter = getattr(self.actuator, "pending_reclaims", None)
            names = {name for name, _, _ in getter(now_seconds)} if getter else set()
            for name in sorted(names - self._seen_reclaims):
                pool = next((p.value for p in Pool if name.startswith(p.value)), "unknown")
                self.exporter.observe_reclaim(pool)
            self._seen_reclaims = names
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
            handle.flush()
        return record


def build_policy(name: str, config: Config | None = None):
    key = name.lower()
    if key in {"p3", "hedge", "hedged"}:
        return build_hedged()
    if key in {"p3plus", "p3+"}:
        return build_hedged_plus()
    if key in {"p3plus2", "p3+v2"}:
        return build_hedged_plus_v2()
    return build_baseline(key, config)


def build_runtime(config_path: Path, policy_name: str, actuator, source, log_path: Path):
    config = load_config(config_path)
    return ControllerRuntime(
        config=config,
        policy=build_policy(policy_name),
        actuator=actuator,
        source=source,
        log_path=Path(log_path),
    )
