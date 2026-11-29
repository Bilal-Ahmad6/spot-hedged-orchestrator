"""The hedged allocation policy.

Given demand ``D``, an assumed simultaneous spot-loss fraction ``q``, and an
on-demand floor, the cheapest surviving mix is:

    spot S    <= (D - floor) / (1 - q)
    on-demand  = D - (1 - q) * S
    total      = D + q * S          (the over-provisioning that buys survival)

Spot is only worth buying when its discount exceeds ``q``; below that threshold
the over-provisioning costs more than the discount saves. That is the general form
of the proposal's 16.67 % break-even point.

The instance shape is chosen **once**, from the packing optimum, and then held.
Re-optimising the shape every minute makes the reconciler drain and relaunch the
cluster whenever rounding changes, which empties capacity for the whole lead time
(measured: 180,000 launches and 93 % availability). Shape stability is not a
performance detail; it is a correctness requirement.

Counts are adjusted at the margin, inside a capacity band, with a scale-down
cooldown. Without the band the planner chases forecast noise and performs tens of
thousands of node launches.

P3 is the pre-registered policy: every switch below defaults to its P3 value and
the pre-registered results are reproduced bit for bit. ``P3_PLUS_OPTIONS`` is the
post-hoc variant evaluated in ``experiments/configs/optimised.yaml``; the
mechanisms, their maths and their measured effect are in docs/07-optimisations.md.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from spothedge.forecast.seasonal import Z90
from spothedge.model.types import Plan, Pool
from spothedge.policy.base import DecisionContext

#: The P3+ variant: the switches that earned their place in the optimisation
#: study (docs/07-optimisations.md). Kept here so the simulator, the controller
#: and the replay test all build exactly the same policy.
P3_PLUS_OPTIONS: dict[str, Any] = {
    "name": "P3+-hedged-optimised",
    "lookahead": "window",  # plan until the next decision's nodes can land
    "ramp_buffer": True,  # observed slope x (lead time + tick)
    "dynamic_drain_headroom": True,  # one node, or none if notice covers boot
    "stress_q": 1.0 / 3.0,  # stress-survival floor replaces the 25 % floor
    "mixed_shapes": True,  # 8-vCPU bulk, 2-vCPU remainder
    "base_vcpu": 8,
    "make_before_break": True,  # never shrink a pool while its plan boots
    "price_aware": True,  # break-even check on the current spot price
}

#: P3+ v2: the Phase 1 candidate frozen for the confirmatory run (docs/08).
#: Tuned on the development set only (seeds 1-10, the azure trace, boot1-4);
#: experiments/configs/phase1-dev.yaml holds every variant that was tried.
P3_PLUS_V2_OPTIONS: dict[str, Any] = {
    **P3_PLUS_OPTIONS,
    "name": "P3+v2-hedged-confirmatory",
    "dynamic_drain_headroom": False,  # neutral-to-harmful with 8-vCPU nodes
    "ramp_window_minutes": 2,  # react to a ramp within two minutes
}


@dataclass
class HedgedPolicy:
    name: str = "P3-hedged"
    scale_down_cooldown_seconds: int = 900
    scale_up_band: float = 0.95
    scale_down_band: float = 1.20
    # Ablation switches (docs/03 section 7). Both default to the full policy.
    use_lead_forecast: bool = True  # False: plan for the next tick, not t + leadTime
    spread_pools: bool = True  # False: put all spot in one pool (no diversity)
    # ---- optimisation switches (docs/07). Defaults reproduce P3 exactly. ----
    #: "point": P90 at t + leadTime (P3). "window": the largest P90 between now
    #: and t + leadTime + tick, i.e. until the *next* decision's nodes can land.
    lookahead: str = "point"
    #: Add the observed upward slope times the time it takes capacity to land.
    ramp_buffer: bool = False
    ramp_window_minutes: int = 5
    #: Base load on a large shape, the rounding remainder on the smallest shape.
    mixed_shapes: bool = False
    base_vcpu: int = 8
    #: React to the *current* spot price (``ctx.spot_price_multiplier``).
    price_aware: bool = False
    #: Estimate q from observed reclaim notices instead of using the config value.
    adaptive_q: bool = False
    adaptive_q_weight: float = 0.3
    adaptive_q_max: float = 0.9
    #: Size drain headroom from the notice window instead of the static value.
    dynamic_drain_headroom: bool = False
    #: Replace the forecaster's Gaussian P90 by a rolling split-conformal one:
    #: point forecast + the empirical ``conformal_level`` quantile of the last
    #: ``conformal_window`` realised errors at the planning horizon.
    conformal: bool = False
    #: Scale conformal scores by the forecaster's own sigma (locally adaptive).
    conformal_normalised: bool = True
    #: Never drain a pool's nodes while capacity planned for that pool boots.
    make_before_break: bool = False
    #: Replace the fixed on-demand floor fraction by a second survival
    #: constraint: lose ``stress_q`` of spot and still serve D (no headroom).
    stress_q: float | None = None
    conformal_level: float = 0.90
    conformal_window: int = 1440
    # ---- Phase 1 switches (docs/07 section 10). Defaults reproduce P3+ exactly. ----
    #: Bulk shape for the spot pools when ``mixed_shapes`` is on; None = ``base_vcpu``.
    #: Smaller spot nodes shrink the blast radius of an abrupt reclaim.
    spot_base_vcpu: int | None = None
    #: Multiplier on the ramp buffer (1.0 = observed slope x landing time).
    ramp_gain: float = 1.0
    #: Extra seconds added to the window lookahead horizon.
    lookahead_extra_seconds: int = 0
    _instance_name: str | None = None
    _spot_instance_name: str | None = None
    _topup_name: str | None = None
    _last_down: float = -1e9
    _last_up: float = -1e9
    _recent: deque = field(default_factory=lambda: deque(maxlen=64))
    _q_estimate: float | None = None
    _prev_deficit: float = 0.0
    _prev_spot: float = 0.0
    _issued: dict = field(default_factory=dict)
    _errors: deque = field(default_factory=lambda: deque(maxlen=1440))
    _margin: float | None = None
    _seen: deque = field(default_factory=lambda: deque(maxlen=16))
    coverage_hits: int = 0
    coverage_total: int = 0
    #: What the last decision computed, for the decision record (docs/02 section 4).
    last_explain: dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------ policy

    def decide(self, ctx: DecisionContext) -> Plan:
        policy = ctx.config.policy
        self._observe(ctx)
        if ctx.forecast is not None and self.conformal:
            demand_p90 = self._conformal_demand(ctx)
        elif ctx.forecast is not None:
            if self.lookahead == "window":
                horizon = (
                    policy.lead_time_seconds + policy.tick_seconds + self.lookahead_extra_seconds
                )
                demand_p90 = ctx.forecast.max_p90(horizon)
            else:
                lookahead = policy.lead_time_seconds if self.use_lead_forecast else 0
                point = ctx.forecast.at(lookahead)
                demand_p90 = point.vcpu_p90
        else:
            demand_p90 = ctx.demand_vcpu

        ramp = self._ramp_vcpu(ctx) if self.ramp_buffer else 0.0
        drain_headroom = self._drain_headroom(ctx)
        effective = (
            demand_p90 * (1.0 + policy.headroom_h)
            + drain_headroom
            + ramp
            + ctx.reclaim_deficit_vcpu
        )
        explain: dict[str, Any] = {
            "forecastDemandVcpu": demand_p90,
            "headroomH": policy.headroom_h,
            "drainHeadroomVcpu": drain_headroom,
            "rampBufferVcpu": ramp,
            "reclaimDeficitVcpu": ctx.reclaim_deficit_vcpu,
            "effectiveDemandVcpu": effective,
        }
        if effective <= 0:
            self.last_explain = {**explain, "branch": "idle"}
            return Plan(nodes={}, predicted_cost_per_hour=0.0)

        floor = min(
            effective,
            max(
                policy.on_demand_floor_vcpu,
                policy.on_demand_floor_fraction * effective,
            ),
        )

        spot_price = ctx.prices.usd_per_vcpu_hour(Pool.SPOT_A)
        if self.price_aware:
            spot_price *= ctx.spot_price_multiplier
        discount = 1.0 - (spot_price / ctx.prices.usd_per_vcpu_hour(Pool.ON_DEMAND))
        q = self._q(ctx)
        use_spot = discount > q and q < 1.0

        self._stress_demand = None
        if use_spot and self.stress_q is not None:
            floor = min(effective, policy.on_demand_floor_vcpu)
            stress_demand = demand_p90 + ramp + ctx.reclaim_deficit_vcpu
            od_target, spot_target = self._stress_mix(
                effective,
                stress_demand,
                floor,
                q,
                spot_price,
                ctx.prices.usd_per_vcpu_hour(Pool.ON_DEMAND),
                policy.max_spot_share,
            )
            self._stress_demand = stress_demand
        elif use_spot:
            spot_max_survival = (effective - floor) / (1.0 - q)
            share = policy.max_spot_share
            ratio = share / (1.0 - share)
            spot_max_share = ratio * effective / (1.0 + ratio * (1.0 - q))
            spot_target = max(0.0, min(spot_max_survival, spot_max_share, effective))
            od_target = effective - (1.0 - q) * spot_target
        else:
            spot_target = 0.0
            od_target = effective

        explain.update(
            {
                "lossFractionQ": q,
                "spotDiscount": discount,
                # Replacing x vCPU of on-demand with spot needs x / (1 - q) spot
                # to survive the same loss, so spot pays iff discount > q.
                "breakEvenDiscount": q,
                "useSpot": use_spot,
                "onDemandFloorVcpu": floor,
                "onDemandTargetVcpu": od_target,
                "spotTargetVcpu": spot_target,
            }
        )

        if self._instance_name is None:
            self._instance_name = self._choose_shape(ctx, od_target + spot_target, od_target)
            if self.mixed_shapes:
                self._topup_name = min(ctx.catalogue.values(), key=lambda i: (i.vcpu, i.name)).name
                if self.spot_base_vcpu is not None:
                    self._spot_instance_name = self._closest_shape(ctx, self.spot_base_vcpu)
        nodes, cost = self._pack(ctx, max(od_target, floor), spot_target)
        if self.make_before_break and ctx.node_counts:
            nodes, cost = self._hold_until_ready(ctx, nodes, cost)

        if ctx.node_counts:
            current_capacity = self._capacity_of(ctx)
            within_band = (
                effective * self.scale_up_band
                <= current_capacity
                <= effective * self.scale_down_band
            )
            cooling = (
                current_capacity > effective * self.scale_down_band
                and ctx.now_seconds - self._last_down < self.scale_down_cooldown_seconds
            )
            if within_band or cooling:
                kept = self._keep_current(ctx, effective, floor, q)
                if kept is not None:
                    kept_cost = sum(
                        ctx.prices.usd_per_hour(pool, ctx.catalogue[name]) * count
                        for (pool, name), count in kept.items()
                    )
                    self.last_explain = {**explain, "branch": "keep-current"}
                    return Plan(nodes=kept, predicted_cost_per_hour=kept_cost)

            if sum(nodes.values()) > sum(ctx.node_counts.values()):
                self._last_up = ctx.now_seconds
            else:
                self._last_down = ctx.now_seconds

        self.last_explain = {**explain, "branch": "replan"}
        return Plan(nodes=nodes, predicted_cost_per_hour=cost)

    # --------------------------------------------------------------- packing

    def _pack(
        self, ctx: DecisionContext, od_capacity: float, spot_target: float
    ) -> tuple[dict[tuple[Pool, str], int], float]:
        """Turn capacity targets into node counts per (pool, shape)."""

        instance = ctx.catalogue[self._instance_name]
        nodes: dict[tuple[Pool, str], int] = {}
        if not self.mixed_shapes:
            allocatable = instance.allocatable_vcpu
            od_nodes = self._ceil(od_capacity, allocatable)
            if od_nodes:
                nodes[(Pool.ON_DEMAND, instance.name)] = od_nodes
            if self.spread_pools:
                spot_nodes = self._ceil(spot_target / 2.0, allocatable)
                if spot_nodes:
                    nodes[(Pool.SPOT_A, instance.name)] = spot_nodes
                    nodes[(Pool.SPOT_B, instance.name)] = spot_nodes
                spot_total = 2 * spot_nodes
            else:
                spot_total = self._ceil(spot_target, allocatable)
                if spot_total:
                    nodes[(Pool.SPOT_A, instance.name)] = spot_total
            cost = od_nodes * ctx.prices.usd_per_hour(
                Pool.ON_DEMAND, instance
            ) + spot_total * ctx.prices.usd_per_hour(Pool.SPOT_A, instance)
            return nodes, cost

        targets = [(Pool.ON_DEMAND, od_capacity)]
        if self.spread_pools:
            targets += [(Pool.SPOT_A, spot_target / 2.0), (Pool.SPOT_B, spot_target / 2.0)]
        else:
            targets.append((Pool.SPOT_A, spot_target))
        topup = ctx.catalogue[self._topup_name or instance.name]
        spot_instance = ctx.catalogue[self._spot_instance_name or instance.name]
        cost = 0.0
        for pool, capacity in targets:
            base = spot_instance if pool.is_spot else instance
            base_count, top_count = self._mixed_counts(ctx, pool, capacity, base, topup)
            if base_count:
                nodes[(pool, base.name)] = base_count
            if top_count:
                nodes[(pool, topup.name)] = nodes.get((pool, topup.name), 0) + top_count
            cost += base_count * ctx.prices.usd_per_hour(pool, base)
            cost += top_count * ctx.prices.usd_per_hour(pool, topup)
        return nodes, cost

    def _hold_until_ready(self, ctx, nodes, cost):
        """Keep a pool's current nodes while capacity planned for it is booting.

        A replan can swap shapes inside a pool (e.g. three 2-vCPU nodes for one
        8-vCPU node). Without this the reconciler drains the small nodes at once
        and the pool is short for the whole lead time. Here a pool shrinks only
        once its ready capacity already covers its plan.
        """

        planned = dict.fromkeys(Pool, 0.0)
        for (pool, name), count in nodes.items():
            planned[pool] += ctx.catalogue[name].allocatable_vcpu * count
        held = dict(nodes)
        for (pool, name), count in ctx.node_counts.items():
            if count <= 0 or ctx.capacity_by_pool.get(pool, 0.0) >= planned[pool] - 1e-9:
                continue
            if held.get((pool, name), 0) < count:
                held[(pool, name)] = count
        if held == nodes:
            return nodes, cost
        held_cost = sum(
            ctx.prices.usd_per_hour(pool, ctx.catalogue[name]) * count
            for (pool, name), count in held.items()
        )
        return held, held_cost

    @staticmethod
    def _mixed_counts(ctx, pool, capacity, base, topup) -> tuple[int, int]:
        """Whole base nodes for the bulk, small nodes for the remainder.

        One more base node replaces the top-up whenever the top-up would cost at
        least as much, so mixing never costs more than rounding up the base shape.
        """

        if capacity <= 0:
            return 0, 0
        base_count = int(capacity // base.allocatable_vcpu)
        remainder = capacity - base_count * base.allocatable_vcpu
        if remainder <= 1e-9:
            return base_count, 0
        top_count = math.ceil(remainder / topup.allocatable_vcpu)
        if top_count * ctx.prices.usd_per_hour(pool, topup) >= ctx.prices.usd_per_hour(pool, base):
            return base_count + 1, 0
        return base_count, top_count

    # ------------------------------------------------------------- mechanisms

    def _stress_mix(
        self,
        effective: float,
        stress_demand: float,
        floor: float,
        q: float,
        spot_price: float,
        od_price: float,
        max_share: float,
    ) -> tuple[float, float]:
        """Cheapest (on-demand, spot) capacity under two survival constraints.

            OD >= floor
            OD + (1 - q)   S >= effective       (assumed loss, with headroom)
            OD + (1 - q_s) S >= stress_demand   (stress loss, no headroom)
            S  <= share cap

        For a given S the least on-demand is the max of the three lower bounds,
        so cost(S) is convex and piecewise linear; the optimum is one of its
        breakpoints, which are evaluated exactly (ties keep the smaller S).
        """

        qs = max(q, float(self.stress_q))
        ratio = max_share / (1.0 - max_share)
        cap = ratio * effective / (1.0 + ratio * (1.0 - q))

        def od_for(spot: float) -> float:
            return max(floor, effective - (1.0 - q) * spot, stress_demand - (1.0 - qs) * spot)

        candidates = {0.0, cap}
        if q < 1.0:
            candidates.add((effective - floor) / (1.0 - q))
        if qs < 1.0:
            candidates.add((stress_demand - floor) / (1.0 - qs))
        if qs > q:
            candidates.add((effective - stress_demand) / (qs - q))
        best = None
        for spot in sorted(candidates):
            spot = min(max(spot, 0.0), cap)
            on_demand = od_for(spot)
            cost = on_demand * od_price + spot * spot_price
            if best is None or cost < best[0] - 1e-12:
                best = (cost, on_demand, spot)
        return best[1], best[2]

    def _observe(self, ctx: DecisionContext) -> None:
        """Fold this tick into the ramp history and the q estimate."""

        if not (self.ramp_buffer or self.adaptive_q):
            return
        self._recent.append(ctx.demand_vcpu)
        if not self.adaptive_q:
            return
        spot = sum(v for pool, v in ctx.capacity_by_pool.items() if pool.is_spot)
        new_notice = ctx.reclaim_deficit_vcpu - self._prev_deficit
        if new_notice > 1e-9 and self._prev_spot > 0:
            observed = min(1.0, new_notice / self._prev_spot)
            prior = (
                self._q_estimate
                if self._q_estimate is not None
                else ctx.config.policy.loss_fraction_q
            )
            weight = self.adaptive_q_weight
            self._q_estimate = weight * observed + (1.0 - weight) * prior
        self._prev_deficit = ctx.reclaim_deficit_vcpu
        self._prev_spot = spot

    def _horizon_seconds(self, ctx: DecisionContext) -> int:
        policy = ctx.config.policy
        if self.lookahead == "window":
            return policy.lead_time_seconds + policy.tick_seconds + self.lookahead_extra_seconds
        return policy.lead_time_seconds if self.use_lead_forecast else 0

    def _conformal_demand(self, ctx: DecisionContext) -> float:
        """Calibrated planning demand: point forecast plus a conformal margin.

        Each tick the policy stores the point forecast it issued for
        ``t + horizon`` and, when that minute arrives, records the realised
        error ``actual - forecast``. The margin is the empirical quantile of the
        last day of errors (with the usual finite-sample ``(n + 1)`` correction),
        so the planning value covers demand at the nominal level without any
        distributional assumption. Until a full window of errors exists the
        forecaster's own P90 is used.
        """

        import numpy as np

        horizon = self._horizon_seconds(ctx)
        steps = max(1, math.ceil(horizon / 60))
        minute = int(ctx.now_seconds) // 60
        self._seen.append(ctx.demand_vcpu)
        issued = self._issued.pop(minute, None)
        if issued is not None:
            # Window mode plans for the largest demand in the window, so it is
            # scored against the largest demand that actually occurred in it.
            span = int(issued[2])
            actual = max(list(self._seen)[-span:]) if span > 1 else ctx.demand_vcpu
            error = actual - issued[0]
            if self.conformal_normalised:
                error /= issued[3]
            self._errors.append(error)
            self.coverage_total += 1
            self.coverage_hits += int(actual <= issued[1])
        if self._errors.maxlen != self.conformal_window:
            self._errors = deque(self._errors, maxlen=self.conformal_window)

        if self.lookahead == "window":
            reach = steps * 60
            candidates = [p for p in ctx.forecast.points if p.at_seconds <= reach]
            point = max(p.vcpu for p in candidates) if candidates else ctx.forecast.at(0).vcpu
            fallback = ctx.forecast.max_p90(reach)
        else:
            chosen = ctx.forecast.at(horizon)
            point, fallback = chosen.vcpu, chosen.vcpu_p90
        # The forecaster's Gaussian P90 is point + z * sigma; recover sigma.
        # Floor the scale so a near-zero sigma cannot blow a score up: at least
        # 2 % of the point forecast or 0.5 vCPU.
        sigma = max(max(0.0, fallback - point) / Z90, 0.02 * point, 0.5)

        if len(self._errors) >= self.conformal_window:
            errors = np.fromiter(self._errors, dtype=float, count=len(self._errors))
            n = len(errors)
            rank = min(n - 1, math.ceil((n + 1) * self.conformal_level) - 1)
            score = float(np.partition(errors, rank)[rank])
            scale = sigma if self.conformal_normalised else 1.0
            self._margin = max(0.0, score * scale)
            planned = point + self._margin
        else:
            planned = fallback
        span = steps + 1 if self.lookahead == "window" else 1
        self._issued[minute + steps] = (point, planned, span, sigma)
        return planned

    def _q(self, ctx: DecisionContext) -> float:
        """Assumed simultaneous loss fraction.

        Adaptive q never drops below the configured value: the estimate can only
        add protection after a worse-than-assumed event, never remove it.
        """

        base = ctx.config.policy.loss_fraction_q
        if not self.adaptive_q or self._q_estimate is None:
            return base
        return min(self.adaptive_q_max, max(base, self._q_estimate))

    def _ramp_vcpu(self, ctx: DecisionContext) -> float:
        """Observed upward slope times the time new capacity needs to land.

        Capacity ordered now is ready after ``leadTime``; the earliest correction
        after that lands one tick later. Only rising demand adds a buffer.
        """

        window = self.ramp_window_minutes
        if len(self._recent) <= window:
            return 0.0
        slope_per_minute = (self._recent[-1] - self._recent[-1 - window]) / window
        if slope_per_minute <= 0:
            return 0.0
        policy = ctx.config.policy
        land_minutes = (policy.lead_time_seconds + policy.tick_seconds) / 60.0
        return self.ramp_gain * slope_per_minute * land_minutes

    def _drain_headroom(self, ctx: DecisionContext) -> float:
        """Spare capacity that lets a node drain without a capacity dip.

        Static (P3): ``drainHeadroomVcpu``. Dynamic: zero when a replacement
        ordered at the notice lands before the drain must start, otherwise one
        node of the held shape (the largest single node a drain removes).
        """

        policy = ctx.config.policy
        if not self.dynamic_drain_headroom:
            return policy.drain_headroom_vcpu
        react = policy.tick_seconds + policy.lead_time_seconds + policy.drain_seconds
        if policy.notice_seconds >= react:
            return 0.0
        name = self._instance_name
        if name is None:
            name = min(
                ctx.catalogue.values(),
                key=lambda i: (abs(i.vcpu - self._shape_target(ctx)), i.vcpu, i.name),
            ).name
        return ctx.catalogue[name].allocatable_vcpu

    # ------------------------------------------------------------------ state

    def state(self) -> dict[str, Any]:
        """Everything ``decide`` reads besides the context, for decision replay."""

        return {
            "instanceName": self._instance_name,
            "topupName": self._topup_name,
            "spotInstanceName": self._spot_instance_name,
            "lastDown": self._last_down,
            "lastUp": self._last_up,
            "recentDemand": list(self._recent),
            "qEstimate": self._q_estimate,
            "prevDeficit": self._prev_deficit,
            "prevSpot": self._prev_spot,
            "issued": {str(k): list(v) for k, v in self._issued.items()},
            "errors": list(self._errors),
            "seen": list(self._seen),
            "margin": self._margin,
        }

    def load_state(self, state: dict[str, Any]) -> None:
        self._instance_name = state.get("instanceName")
        self._topup_name = state.get("topupName")
        self._spot_instance_name = state.get("spotInstanceName")
        self._last_down = float(state.get("lastDown", -1e9))
        self._last_up = float(state.get("lastUp", -1e9))
        self._recent = deque(state.get("recentDemand", []), maxlen=self._recent.maxlen)
        self._q_estimate = state.get("qEstimate")
        self._prev_deficit = float(state.get("prevDeficit", 0.0))
        self._prev_spot = float(state.get("prevSpot", 0.0))
        self._issued = {int(k): tuple(v) for k, v in (state.get("issued") or {}).items()}
        self._errors = deque(state.get("errors", []), maxlen=self.conformal_window)
        self._seen = deque(state.get("seen", []), maxlen=self._seen.maxlen)
        self._margin = state.get("margin")

    # ------------------------------------------------------------------ helpers

    def _shape_target(self, ctx: DecisionContext) -> int:
        return self.base_vcpu if self.mixed_shapes else ctx.config.policy.shape_vcpu

    def _choose_shape(self, ctx: DecisionContext, total_target: float, od_target: float) -> str:
        """Pick one node shape and hold it for the run.

        Shape stability is a correctness requirement, not a tuning choice: a
        shape optimiser that re-packs every tick drained and relaunched the whole
        cluster whenever rounding changed (180,000 launches, 93 % availability).
        A 4-vCPU default is the best compromise measured against the MILP over
        random scenarios (mean 1.14x, worst 1.24x of the optimum). With
        ``mixed_shapes`` the held shape carries the bulk and only the remainder
        uses the smallest shape, so a larger base shape stops costing rounding.
        """

        return self._closest_shape(ctx, self._shape_target(ctx))

    @staticmethod
    def _closest_shape(ctx: DecisionContext, target: int) -> str:
        return min(
            ctx.catalogue.values(),
            key=lambda i: (abs(i.vcpu - target), i.vcpu, i.name),
        ).name

    @staticmethod
    def _ceil(capacity: float, allocatable: float) -> int:
        if capacity <= 0:
            return 0
        return math.ceil(capacity / allocatable)

    @staticmethod
    def _capacity_of(ctx: DecisionContext) -> float:
        total = 0.0
        for (_, name), count in ctx.node_counts.items():
            instance = ctx.catalogue.get(name)
            if instance is not None:
                total += instance.allocatable_vcpu * count
        return total

    def _keep_current(self, ctx: DecisionContext, effective: float, floor: float, q: float):
        """Return the current mix if it still satisfies every constraint."""

        counts = {key: value for key, value in ctx.node_counts.items() if value > 0}
        if not counts:
            return None
        cap_od = 0.0
        cap_spot = 0.0
        for (pool, name), count in counts.items():
            instance = ctx.catalogue.get(name)
            if instance is None:
                return None
            if pool is Pool.ON_DEMAND:
                cap_od += instance.allocatable_vcpu * count
            else:
                cap_spot += instance.allocatable_vcpu * count
        if cap_od + cap_spot < effective - 1e-9:
            return None
        if cap_od + (1.0 - q) * cap_spot < effective - 1e-9:
            return None
        if cap_od < floor - 1e-9:
            return None
        stress = getattr(self, "_stress_demand", None)
        if stress is not None:
            qs = max(q, float(self.stress_q))
            if cap_od + (1.0 - qs) * cap_spot < stress - 1e-9:
                return None
        return counts


def build_hedged(options: dict[str, Any] | None = None) -> HedgedPolicy:
    return HedgedPolicy(**(options or {}))


def build_hedged_plus(options: dict[str, Any] | None = None) -> HedgedPolicy:
    return HedgedPolicy(**{**P3_PLUS_OPTIONS, **(options or {})})


def build_hedged_plus_v2(options: dict[str, Any] | None = None) -> HedgedPolicy:
    return HedgedPolicy(**{**P3_PLUS_V2_OPTIONS, **(options or {})})
