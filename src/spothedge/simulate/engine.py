"""Time-stepped simulation engine.

One tick = forecast + policy decision + reclaim servicing + SLO evaluation +
ledger accrual. Node readiness and drain ramps are continuous functions of time,
so every quantity is derived from timestamps rather than mutated state.

Reclaim handling is deliberately policy-agnostic:

* a **notice** puts the node on a pending list and starts a deadline clock;
* the node is drained as soon as there is spare capacity, or when the deadline
  forces it, whichever comes first;
* a policy that provisions for the pending deficit gets its replacement before
  the drain; a policy that ignores it drains into a full cluster and loses
  capacity. That difference is the point of the comparison.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import numpy as np

from spothedge.config import Config
from spothedge.forecast.seasonal import HistoryView, SeasonalNaiveForecaster
from spothedge.model.types import DecisionRecord, Interruption, Plan, Pool
from spothedge.policy.base import DecisionContext, Policy
from spothedge.simulate.interruptions import InterruptionConfig, InterruptionModel
from spothedge.simulate.ledger import CostLedger
from spothedge.simulate.nodes import NodePool
from spothedge.simulate.queueing import (
    WorkloadModel,
    lost_in_flight,
    p95_latency_ms,
    served_fraction,
)

P95_STAT_CAP_MS = 10_000.0

#: Violation causes, in the precedence order used by ``_classify_violation``.
#: See docs/06-observability.md for the definitions.
VIOLATION_CAUSES = (
    "floor_exhausted",
    "reclaim_loss",
    "infeasible_constraint",
    "startup_delay",
    "forecast_miss",
    "under_provisioned",
    "high_utilisation",
)

#: Columns of the optional per-tick time series (figures c, e, f).
TIMESERIES_COLUMNS = (
    "t",
    "demand_vcpu",
    "capacity_on_demand_vcpu",
    "capacity_spot_vcpu",
    "capacity_pending_vcpu",
    "planned_capacity_vcpu",
    "forecast_p90_vcpu",
    "p95_ms",
    "served_fraction",
    "survival_slack_vcpu",
    "reclaims",
    "violation",
)


@dataclass(slots=True)
class PendingReclaim:
    node_id: str
    deadline: float
    capacity: float


@dataclass(slots=True)
class ReclaimEvent:
    """One reclaim, tracked from its notice until the cluster has recovered.

    * ``rescheduled_at`` - first tick at which capacity *committed* outside the
      reclaimed nodes (ready or booting, not draining) is back to what was
      committed before the notice: the replacement has been ordered.
    * ``recovered_at`` - first tick at which *ready* capacity outside the
      reclaimed nodes is back to 99 % of the pre-notice ready capacity, or of the
      current plan if demand has since fallen (a policy is not penalised for not
      replacing capacity it no longer needs).
    """

    started: float
    node_ids: set
    lost_vcpu: float
    ready_before: float
    committed_before: float
    rescheduled_at: float | None = None
    recovered_at: float | None = None


@dataclass
class SimulationResult:
    policy: str
    cost_usd: float
    cost_by_pool: dict[str, float]
    node_hours: float
    availability: float
    total_requests: float
    failed_requests: float
    violation_seconds: float
    p95_mean_ms: float
    p95_p95_ms: float
    p95_max_ms: float
    lost_in_flight: float
    node_launches: int
    node_drains: int
    interruption_count: int
    mean_capacity_vcpu: float
    peak_capacity_vcpu: float
    mean_demand_vcpu: float
    recovery_seconds: list[float]
    reschedule_seconds: list[float] = field(default_factory=list)
    unrecovered_reclaims: int = 0
    violation_causes: dict[str, float] = field(default_factory=dict)
    violation_episodes: int = 0
    longest_violation_seconds: float = 0.0

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Simulation:
    config: Config
    policy: Policy
    demand: np.ndarray
    interruptions: InterruptionConfig = field(default_factory=InterruptionConfig)
    seed: int | None = None
    record_every: int = 0
    warm_start: bool = True
    workload: WorkloadModel | None = None
    #: Record one row per tick (for figures); off for matrix cells to save memory.
    timeseries: bool = False

    def __post_init__(self) -> None:
        if len(self.demand) == 0:
            raise ValueError("demand series is empty")
        self._catalogue = self.config.catalogue()
        self._prices = self.config.price_table()
        self._pool = NodePool(catalogue=self._catalogue)
        self._ledger = CostLedger(
            prices=self._prices,
            catalogue=self._catalogue,
            spot_multiplier=(
                self.config.price.spot_multiplier if self.config.price.volatile else None
            ),
        )
        self._rng = random.Random(self.seed if self.seed is not None else self.config.workload.seed)
        self._interruption_model = InterruptionModel(self.interruptions, self._rng)
        self._workload = self.workload or WorkloadModel(
            service_time_s=self.config.workload.service_time_s,
            service_cv=self.config.workload.service_cv,
            requests_per_vcpu_second=self.config.workload.requests_per_vcpu_second,
        )
        self._forecaster = SeasonalNaiveForecaster(
            horizon_seconds=self.config.policy.horizon_seconds
        )
        self._pending: list[PendingReclaim] = []
        self._records: list[dict] = []
        self._events: list[ReclaimEvent] = []
        self._recovery_seconds: list[float] = []
        self._reschedule_seconds: list[float] = []
        self._reclaimed_ids: set[str] = set()
        self._lost = 0.0
        self._total_requests = 0.0
        self._failed_requests = 0.0
        self._violation_seconds = 0.0
        self._p95_samples: list[float] = []
        self._capacities: list[float] = []
        self._demands: list[float] = []
        self._launches = 0
        self._drains = 0
        self._interruptions = 0
        # SLO-violation tracker: seconds per cause, episodes, longest episode.
        self._causes: dict[str, float] = dict.fromkeys(VIOLATION_CAUSES, 0.0)
        self._episodes = 0
        self._episode_start: float | None = None
        self._longest_episode = 0.0
        self._last_reclaim_t = -math.inf
        self._reclaims_this_tick = 0
        # P90 forecast issued one lead time earlier, keyed by the target minute.
        self._issued_p90: dict[int, float] = {}
        self._series: dict[str, list[float]] = {name: [] for name in TIMESERIES_COLUMNS}

    # ------------------------------------------------------------------ helpers

    @property
    def policy_tick_seconds(self) -> int:
        return int(self.config.experiment.tick_seconds)

    def _demand_at(self, t: float) -> float:
        minute = int(t) // 60
        if minute >= len(self.demand):
            return float(self.demand[-1])
        return float(self.demand[minute])

    def _node(self, node_id: str):
        return next((n for n in self._pool.nodes if n.node_id == node_id), None)

    def _register_interruption(self, event: Interruption, t: float, capacity_before: float) -> None:
        node = self._node(event.node)
        if node is None or node.is_terminated(t) or node.drain_started_at is not None:
            return
        self._interruptions += 1
        self._last_reclaim_t = t
        self._reclaims_this_tick += 1
        self._open_event(node, t)
        drain_seconds = float(self.config.policy.drain_seconds)
        if event.notice_seconds >= drain_seconds:
            # Give the policy a chance to replace it before the drain.
            self._pending.append(
                PendingReclaim(
                    node_id=node.node_id,
                    deadline=t + event.notice_seconds,
                    capacity=node.allocatable_vcpu,
                )
            )
        else:
            pods = node.pods_at(t, self.config.pod_cpu_vcpu)
            self._lost += lost_in_flight(
                self._demand_at(t),
                pods,
                capacity_before,
                self.config.pod_cpu_vcpu,
                self._workload,
            )
            self._pool.drain(node, t, 0.0)

    def _service_reclaims(self, t: float, demand: float, capacity: float) -> None:
        if not self._pending:
            return
        drain_seconds = float(self.config.policy.drain_seconds)
        spare = capacity - demand
        keep: list[PendingReclaim] = []

        for reclaim in sorted(self._pending, key=lambda r: r.deadline):
            node = self._node(reclaim.node_id)
            if node is None or node.is_terminated(t) or node.drain_started_at is not None:
                continue
            forced = t + drain_seconds >= reclaim.deadline
            if forced or spare >= reclaim.capacity - 1e-9:
                self._pool.drain(node, t, drain_seconds)
                spare -= reclaim.capacity
                continue
            if t >= reclaim.deadline:
                pods = node.pods_at(t, self.config.pod_cpu_vcpu)
                self._lost += lost_in_flight(
                    demand,
                    pods,
                    capacity,
                    self.config.pod_cpu_vcpu,
                    self._workload,
                )
                self._pool.drain(node, t, 0.0)
                continue
            keep.append(reclaim)

        self._pending = keep

    def _reclaim_deficit(self, t: float) -> float:
        total = 0.0
        for reclaim in self._pending:
            node = self._node(reclaim.node_id)
            if node is not None and node.drain_started_at is None and not node.is_terminated(t):
                total += reclaim.capacity
        return total

    def _outside_reclaimed(self, t: float) -> tuple[float, float]:
        """(ready, committed) capacity of nodes that are not being reclaimed."""

        ready = committed = 0.0
        reclaimed = self._reclaimed_ids
        for node in self._pool.nodes:
            if node.node_id in reclaimed or node.drain_started_at is not None:
                continue
            committed += node.allocatable_vcpu
            if t >= node.ready_at:
                ready += node.allocatable_vcpu
        return ready, committed

    def _open_event(self, node, t: float) -> None:
        """Start tracking a reclaim; events in the same tick are merged."""

        if self._events and self._events[-1].started == t:
            event = self._events[-1]
            event.node_ids.add(node.node_id)
            event.lost_vcpu += node.allocatable_vcpu
            self._reclaimed_ids.add(node.node_id)
            return
        ready, committed = self._outside_reclaimed(t)
        self._reclaimed_ids.add(node.node_id)
        self._events.append(
            ReclaimEvent(
                started=t,
                node_ids={node.node_id},
                lost_vcpu=node.allocatable_vcpu,
                ready_before=ready,
                committed_before=committed,
            )
        )

    def _check_recovery(self, t: float, plan_capacity: float) -> None:
        open_events = [e for e in self._events if e.recovered_at is None]
        if not open_events:
            return
        ready, committed = self._outside_reclaimed(t)
        for event in open_events:
            if t <= event.started:
                continue
            if event.rescheduled_at is None and committed >= event.committed_before - 1e-9:
                event.rescheduled_at = t
                self._reschedule_seconds.append(t - event.started)
            target = 0.99 * min(event.ready_before, plan_capacity)
            if ready >= target - 1e-9:
                if event.rescheduled_at is None:
                    event.rescheduled_at = t
                    self._reschedule_seconds.append(t - event.started)
                event.recovered_at = t
                self._recovery_seconds.append(t - event.started)
                self._reclaimed_ids.difference_update(event.node_ids)

    def _record(
        self,
        t: float,
        tick: int,
        demand: float,
        capacity: float,
        p95: float,
        served: float,
        plan: Plan,
        forecast,
    ) -> None:
        record = DecisionRecord(
            schema_version="1.0",
            decision_id=DecisionRecord.new_id(),
            tick=tick,
            inputs={
                "demandVcpu": round(demand, 3),
                "capacityByPool": {
                    pool.value: round(value, 3)
                    for pool, value in self._pool.capacity_by_pool(t).items()
                },
                "p95LatencyMs": round(p95, 2) if math.isfinite(p95) else None,
                "servedFraction": round(served, 5),
                "sloP95Ms": self.config.slo.p95_latency_ms,
                "forecastP90Vcpu": round(
                    forecast.at(self.config.policy.lead_time_seconds).vcpu_p90, 3
                ),
                "reclaimDeficitVcpu": round(self._reclaim_deficit(t), 3),
            },
            constraints={"status": "SEE_POLICY"},
            plan={
                "nodes": {
                    f"{pool.value}/{name}": count
                    for (pool, name), count in plan.nodes.items()
                },
                "predictedCostPerHour": round(plan.predicted_cost_per_hour, 4),
                "solverStatus": plan.solver_status,
            },
            reason="POLICY_DECISION",
            solver={"name": "closed-form" if self.policy.name.startswith("P3") else "rule"},
            action={},
        )
        self._records.append(record.to_dict())

    # ------------------------------------------------------------ diagnostics

    def _pending_capacity(self, t: float) -> float:
        """Capacity already ordered but still booting (launched, not ready)."""

        return sum(
            node.allocatable_vcpu
            for node in self._pool.nodes
            if node.ready_at > t and node.drain_started_at is None
        )

    def _meets_slo(self, demand: float, capacity: float) -> bool:
        p95 = p95_latency_ms(demand, capacity, self.config.pod_cpu_vcpu, self._workload)
        return (
            p95 <= self.config.slo.p95_latency_ms
            and served_fraction(demand, capacity) >= self.config.slo.min_availability
        )

    def _classify_violation(
        self,
        t: float,
        demand: float,
        capacity: float,
        on_demand_capacity: float,
        plan: Plan,
    ) -> str:
        """Attribute one violating tick to a single cause (first match wins).

        The order goes from external shocks to policy choices, so a minute is
        blamed on the policy only when nothing outside it explains the miss:

        1. ``floor_exhausted``  - a reclaim is being absorbed and the on-demand
           capacity alone cannot carry demand (q exceeded the floor's protection);
        2. ``reclaim_loss``     - a reclaim is being absorbed (spot lost faster
           than it was replaced);
        3. ``infeasible_constraint`` - the plan hit the ``maxNodes`` quota;
        4. ``startup_delay``    - capacity already ordered would have met the SLO
           had it finished booting (node lead time);
        5. ``forecast_miss``    - demand exceeded the P90 forecast issued one lead
           time earlier;
        6. ``under_provisioned`` - the policy's own plan holds less than demand;
        7. ``high_utilisation`` - capacity covers demand but queueing pushes p95
           over the threshold (headroom too thin).
        """

        policy = self.config.policy
        window = (
            policy.lead_time_seconds
            + policy.notice_seconds
            + policy.drain_seconds
            + 2 * self.policy_tick_seconds
        )
        if t - self._last_reclaim_t <= window:
            if on_demand_capacity < demand:
                return "floor_exhausted"
            return "reclaim_loss"
        if plan.node_count() >= policy.max_nodes:
            return "infeasible_constraint"
        pending = self._pending_capacity(t)
        if pending > 0 and self._meets_slo(demand, capacity + pending):
            return "startup_delay"
        issued = self._issued_p90.get(int(t) // 60)
        if issued is not None and demand > issued:
            return "forecast_miss"
        if plan.capacity_vcpu(self._catalogue) < demand:
            return "under_provisioned"
        return "high_utilisation"

    def _track_episode(self, t: float, violating: bool) -> None:
        """Count contiguous runs of violating ticks and the longest one."""

        if violating and self._episode_start is None:
            self._episode_start = t
            self._episodes += 1
        elif not violating and self._episode_start is not None:
            self._longest_episode = max(self._longest_episode, t - self._episode_start)
            self._episode_start = None

    def timeseries_frame(self):
        """Per-tick series as a DataFrame (requires ``timeseries=True``)."""

        import pandas as pd

        if not self.timeseries:
            raise RuntimeError("simulation was run without timeseries=True")
        return pd.DataFrame(self._series)

    def _append_series(self, t, demand, by_pool, plan, p95, served, violating) -> None:
        """One time-series row.

        Slack is the proposal's Eq. (1) evaluated on ready capacity,
        ``C_od + (1 - q) C_s - D (1 + h)``: negative means a simultaneous loss of
        the assumed fraction ``q`` would leave less than the headroom ``h``.
        """

        policy = self.config.policy
        on_demand = by_pool[Pool.ON_DEMAND]
        spot = sum(value for pool, value in by_pool.items() if pool.is_spot)
        slack = (
            on_demand
            + (1.0 - policy.loss_fraction_q) * spot
            - demand * (1.0 + policy.headroom_h)
        )
        row = {
            "t": t,
            "demand_vcpu": demand,
            "capacity_on_demand_vcpu": on_demand,
            "capacity_spot_vcpu": spot,
            "capacity_pending_vcpu": self._pending_capacity(t),
            "planned_capacity_vcpu": plan.capacity_vcpu(self._catalogue),
            "forecast_p90_vcpu": self._issued_p90.get(int(t) // 60, math.nan),
            "p95_ms": min(p95, P95_STAT_CAP_MS),
            "served_fraction": served,
            "survival_slack_vcpu": slack,
            "reclaims": self._reclaims_this_tick,
            "violation": int(violating),
        }
        for name in TIMESERIES_COLUMNS:
            self._series[name].append(row[name])

    # --------------------------------------------------------------------- run

    def run(self) -> SimulationResult:
        dt = self.policy_tick_seconds
        ticks = int(math.ceil(len(self.demand) * 60 / dt))

        for tick in range(ticks):
            t = tick * dt
            demand = self._demand_at(t)
            minute = int(t) // 60
            history = HistoryView(self.demand, minute + 1)
            self._forecaster.update(history)
            forecast = self._forecaster.forecast(history)

            # Remember the P90 issued now for t + leadTime, to score it later.
            lead = self.config.policy.lead_time_seconds
            self._issued_p90[(int(t) + lead) // 60] = forecast.at(lead).vcpu_p90
            self._issued_p90.pop(int(t) // 60 - 1, None)
            self._reclaims_this_tick = 0

            capacity_before = self._pool.capacity(t)
            events = self._interruption_model.poll(
                t, dt, self._pool.ready_spot_nodes(t), demand
            )
            for event in events:
                self._register_interruption(event, t, capacity_before)

            context = DecisionContext(
                now_seconds=t,
                demand_vcpu=demand,
                forecast=forecast,
                capacity_by_pool=self._pool.capacity_by_pool(t),
                node_counts=self._pool.counts(t),
                config=self.config,
                catalogue=self._catalogue,
                prices=self._prices,
                reclaim_deficit_vcpu=self._reclaim_deficit(t),
                spot_price_multiplier=self.config.price.spot_multiplier(t),
            )
            plan = self.policy.decide(context)
            actions = self._pool.ensure(
                plan,
                t,
                lead_seconds=float(self.config.policy.lead_time_seconds),
                drain_seconds=float(self.config.policy.drain_seconds),
                immediate=self.warm_start and tick == 0,
            )
            self._launches += len(actions["launched"])
            self._drains += len(actions["drained"])

            capacity = self._pool.capacity(t)
            self._service_reclaims(t, demand, capacity)

            p95 = p95_latency_ms(demand, capacity, self.config.pod_cpu_vcpu, self._workload)
            served = served_fraction(demand, capacity)
            requests = demand * self._workload.requests_per_vcpu_second * dt
            failed = (1.0 - served) * requests

            self._total_requests += requests
            self._failed_requests += failed
            violating = demand > 0 and (
                p95 > self.config.slo.p95_latency_ms
                or served < self.config.slo.min_availability
            )
            by_pool = self._pool.capacity_by_pool(t) if violating or self.timeseries else None
            if violating:
                self._violation_seconds += dt
                cause = self._classify_violation(
                    t, demand, capacity, by_pool[Pool.ON_DEMAND], plan
                )
                self._causes[cause] += dt
            self._track_episode(t, violating)
            if self.timeseries:
                self._append_series(t, demand, by_pool, plan, p95, served, violating)

            self._p95_samples.append(min(p95, P95_STAT_CAP_MS))
            self._capacities.append(capacity)
            self._demands.append(demand)

            self._ledger.accrue(self._pool.nodes, t, dt)
            if self._events:
                self._check_recovery(t, plan.capacity_vcpu(self._catalogue))

            if self.record_every and tick % self.record_every == 0:
                self._record(t, tick, demand, capacity, p95, served, plan, forecast)

            self._pool.advance(t)

        if self._episode_start is not None:
            self._longest_episode = max(self._longest_episode, ticks * dt - self._episode_start)

        failed_total = self._failed_requests + self._lost
        availability = 1.0 - failed_total / self._total_requests if self._total_requests else 1.0
        p95_array = np.asarray(self._p95_samples, dtype=float)

        return SimulationResult(
            policy=self.policy.name,
            cost_usd=self._ledger.total_usd,
            cost_by_pool={pool.value: value for pool, value in self._ledger.by_pool.items()},
            node_hours=self._ledger.node_hours(),
            availability=max(0.0, min(1.0, availability)),
            total_requests=self._total_requests,
            failed_requests=failed_total,
            violation_seconds=self._violation_seconds,
            p95_mean_ms=float(np.mean(p95_array)),
            p95_p95_ms=float(np.percentile(p95_array, 95)),
            p95_max_ms=float(np.max(p95_array)),
            lost_in_flight=self._lost,
            node_launches=self._launches,
            node_drains=self._drains,
            interruption_count=self._interruptions,
            mean_capacity_vcpu=float(np.mean(self._capacities)),
            peak_capacity_vcpu=float(np.max(self._capacities)),
            mean_demand_vcpu=float(np.mean(self._demands)),
            recovery_seconds=self._recovery_seconds,
            reschedule_seconds=self._reschedule_seconds,
            unrecovered_reclaims=sum(1 for e in self._events if e.recovered_at is None),
            violation_causes={k: v for k, v in self._causes.items() if v},
            violation_episodes=self._episodes,
            longest_violation_seconds=self._longest_episode,
        )

    @property
    def records(self) -> list[dict]:
        return self._records
