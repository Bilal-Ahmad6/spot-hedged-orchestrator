"""Decision explainability: the structured record of docs/02 section 5.2.

``explain_decision`` turns one (context, plan, policy) triple into the
``inputs`` / ``constraints`` / ``plan`` sections of a decision record. It is
policy-agnostic: the survival terms of Eq. (1) are recomputed from the plan
itself, so a baseline that never thinks about ``q`` is still scored against it.
A policy that exposes ``last_explain`` (the hedge does) adds its own terms.

The ``inputs`` section is complete enough to *replay* the decision
(``spothedge.controller.replay``): it carries the full forecast, the node counts
the policy saw, the prices and the policy's internal state before the tick.
"""

from __future__ import annotations

from typing import Any

from spothedge.model.types import Pool
from spothedge.policy.base import DecisionContext

#: Bumped from 1.0: ``constraints`` is now populated and ``inputs`` replayable.
SCHEMA_VERSION = "1.1"


def _key(pool: Pool, name: str) -> str:
    return f"{pool.value}/{name}"


def _r(value: Any, digits: int = 4) -> Any:
    if isinstance(value, float):
        return round(value, digits)
    return value


def context_inputs(ctx: DecisionContext, policy_state: dict | None) -> dict[str, Any]:
    """Everything ``decide`` read, losslessly (floats are not rounded)."""

    forecast = None
    if ctx.forecast is not None:
        forecast = {
            "points": [[p.at_seconds, p.vcpu, p.vcpu_p90] for p in ctx.forecast.points],
            "degraded": ctx.forecast.degraded,
        }
    return {
        "nowSeconds": ctx.now_seconds,
        "demandVcpu": ctx.demand_vcpu,
        "forecast": forecast,
        "capacityByPool": {pool.value: value for pool, value in ctx.capacity_by_pool.items()},
        "nodeCounts": {_key(pool, name): n for (pool, name), n in ctx.node_counts.items()},
        "reclaimDeficitVcpu": ctx.reclaim_deficit_vcpu,
        "spotPriceMultiplier": ctx.spot_price_multiplier,
        "policyState": policy_state,
    }


def survival_terms(
    capacity_by_pool: dict[Pool, float], demand: float, q: float, h: float
) -> dict[str, float]:
    """Eq. (1): ``C_od + (1 - q) C_s >= D (1 + h)`` evaluated on given capacity."""

    on_demand = capacity_by_pool.get(Pool.ON_DEMAND, 0.0)
    spot = sum(v for pool, v in capacity_by_pool.items() if pool.is_spot)
    lhs = on_demand + (1.0 - q) * spot
    rhs = demand * (1.0 + h)
    return {"lhs": lhs, "rhs": rhs, "slack": lhs - rhs, "onDemand": on_demand, "spot": spot}


def explain_decision(ctx: DecisionContext, plan, policy) -> dict[str, Any]:
    """Return ``{"constraints": ..., "plan": ..., "reason": ...}`` for a record."""

    config = ctx.config.policy
    detail = dict(getattr(policy, "last_explain", {}) or {})
    q = float(detail.get("lossFractionQ", config.loss_fraction_q))
    h = config.headroom_h
    if "forecastDemandVcpu" in detail:
        demand = float(detail["forecastDemandVcpu"])
    elif ctx.forecast is not None:
        demand = ctx.forecast.at(config.lead_time_seconds).vcpu_p90
    else:
        demand = ctx.demand_vcpu

    planned = plan.capacity_vcpu_by_pool(ctx.catalogue)
    planned_terms = survival_terms(planned, demand, q, h)
    current_terms = survival_terms(dict(ctx.capacity_by_pool), demand, q, h)

    od_price = ctx.prices.usd_per_vcpu_hour(Pool.ON_DEMAND)
    spot_price = ctx.prices.usd_per_vcpu_hour(Pool.SPOT_A) * ctx.spot_price_multiplier
    spot_pools = [planned.get(pool, 0.0) for pool in (Pool.SPOT_A, Pool.SPOT_B)]
    spot_total = sum(spot_pools)
    total = planned_terms["onDemand"] + spot_total

    constraints = {
        "forecastDemandVcpu": _r(demand),
        "headroomH": h,
        "lossFractionQ": _r(q, 6),
        "onDemandPriceUsdPerVcpuHour": _r(od_price, 6),
        "spotPriceUsdPerVcpuHour": _r(spot_price, 6),
        "spotDiscount": _r(1.0 - spot_price / od_price, 6),
        # Marginal break-even of Eq. (1): swapping x vCPU of on-demand for spot
        # needs x / (1 - q) spot, so spot pays only while the discount exceeds q.
        "breakEvenDiscount": _r(q, 6),
        "survivalLhs": _r(planned_terms["lhs"]),
        "survivalRhs": _r(planned_terms["rhs"]),
        "survivalSlack": _r(planned_terms["slack"]),
        "survivalSlackCurrent": _r(current_terms["slack"]),
        "drainSlackVcpu": _r(float(detail.get("drainHeadroomVcpu", config.drain_headroom_vcpu))),
        "diversityMaxPoolShare": _r(max(spot_pools) / spot_total) if spot_total else None,
        "status": "SATISFIED" if planned_terms["slack"] >= -1e-9 else "VIOLATED",
    }
    for name in (
        "effectiveDemandVcpu",
        "rampBufferVcpu",
        "reclaimDeficitVcpu",
        "onDemandFloorVcpu",
        "onDemandTargetVcpu",
        "spotTargetVcpu",
        "useSpot",
        "branch",
    ):
        if name in detail:
            constraints[name] = _r(detail[name])

    plan_section = {
        "nodes": {_key(pool, name): count for (pool, name), count in plan.nodes.items()},
        "nodeMix": {
            "onDemandVcpu": _r(planned_terms["onDemand"]),
            "spotVcpu": _r(spot_total),
            "spotShare": _r(spot_total / total) if total else 0.0,
        },
        "predictedCostPerHour": round(plan.predicted_cost_per_hour, 4),
        "solverStatus": plan.solver_status,
    }
    reason = "COST_MIN_SUBJECT_TO_SURVIVAL"
    if detail.get("branch") == "keep-current":
        reason = "HOLD_WITHIN_BAND"
    elif detail and not detail.get("useSpot", True):
        reason = "SPOT_BELOW_BREAK_EVEN"
    elif not detail:
        reason = "POLICY_DECISION"
    return {"constraints": constraints, "plan": plan_section, "reason": reason}
