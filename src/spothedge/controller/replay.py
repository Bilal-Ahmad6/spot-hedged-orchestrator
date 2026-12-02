"""Deterministic decision replay (H5 / A5).

A decision record carries the policy's identity and parameters, its internal
state before the tick and every input it read. ``replay_record`` rebuilds that
exact ``DecisionContext``, builds a fresh policy from the record, restores its
state, calls ``decide`` again and returns the plan. ``replay_log`` does that for
every line of a JSONL log and lists any record whose replayed node counts differ
from the recorded ones.

Replay needs the config the controller ran with; the record stores its hash so a
replay against a different config is refused rather than silently "passing".
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from spothedge.config import Config
from spothedge.model.types import Forecast, ForecastPoint, Plan, Pool
from spothedge.policy.base import DecisionContext
from spothedge.policy.baselines import FixedRatio, OnDemandHpa, StaticPeak
from spothedge.policy.hedged import HedgedPolicy

POLICY_CLASSES = {cls.__name__: cls for cls in (HedgedPolicy, StaticPeak, OnDemandHpa, FixedRatio)}


def config_digest(config: Config) -> str:
    """Stable hash of a resolved config (field order is fixed by the dataclasses)."""

    payload = json.dumps(dataclasses.asdict(config), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def policy_identity(policy) -> dict[str, Any]:
    """Class name and public constructor parameters of a policy dataclass."""

    params = {}
    if dataclasses.is_dataclass(policy):
        for item in dataclasses.fields(policy):
            if item.name.startswith("_") or not item.init or item.name == "last_explain":
                continue
            value = getattr(policy, item.name)
            if isinstance(value, (bool, int, float, str)) or value is None:
                params[item.name] = value
    return {"class": type(policy).__name__, "params": params}


def policy_state(policy) -> dict[str, Any] | None:
    getter = getattr(policy, "state", None)
    return getter() if callable(getter) else None


def _parse_key(key: str) -> tuple[Pool, str]:
    pool, name = key.split("/", 1)
    return Pool(pool), name


def build_context(record: dict[str, Any], config: Config) -> DecisionContext:
    inputs = record["inputs"]
    forecast = None
    if inputs.get("forecast"):
        forecast = Forecast(
            points=tuple(
                ForecastPoint(at_seconds=int(at), vcpu=float(v), vcpu_p90=float(p))
                for at, v, p in inputs["forecast"]["points"]
            ),
            degraded=bool(inputs["forecast"].get("degraded", False)),
        )
    return DecisionContext(
        now_seconds=float(inputs["nowSeconds"]),
        demand_vcpu=float(inputs["demandVcpu"]),
        forecast=forecast,
        capacity_by_pool={Pool(k): float(v) for k, v in inputs["capacityByPool"].items()},
        node_counts={_parse_key(k): int(v) for k, v in inputs["nodeCounts"].items()},
        config=config,
        catalogue=config.catalogue(),
        prices=config.price_table(),
        reclaim_deficit_vcpu=float(inputs.get("reclaimDeficitVcpu", 0.0)),
        spot_price_multiplier=float(inputs.get("spotPriceMultiplier", 1.0)),
    )


def build_policy_from_record(record: dict[str, Any]):
    identity = record["policy"]
    cls = POLICY_CLASSES[identity["class"]]
    policy = cls(**identity.get("params", {}))
    state = record["inputs"].get("policyState")
    if state is not None:
        policy.load_state(state)
    return policy


def replay_record(record: dict[str, Any], config: Config) -> Plan:
    expected = record.get("configDigest")
    if expected and expected != config_digest(config):
        raise ValueError(
            f"record {record.get('decisionId')} was made with config {expected}, "
            f"not {config_digest(config)}"
        )
    policy = build_policy_from_record(record)
    return policy.decide(build_context(record, config))


def plan_nodes(plan: Plan) -> dict[str, int]:
    return {f"{pool.value}/{name}": count for (pool, name), count in plan.nodes.items()}


def replay_log(records: Iterable[dict[str, Any]], config: Config) -> dict[str, Any]:
    """Replay every record; report the ones whose plan differs."""

    total = 0
    mismatches: list[dict[str, Any]] = []
    for record in records:
        if record.get("reason", "").startswith("MANUAL_OVERRIDE"):
            # The override replaces the policy's plan; the policy plan is kept
            # under ``plan.policyNodes`` and is what replay reproduces.
            recorded = record["plan"].get("policyNodes", {})
        else:
            recorded = record["plan"]["nodes"]
        total += 1
        replayed = plan_nodes(replay_record(record, config))
        if replayed != recorded:
            mismatches.append(
                {
                    "decisionId": record.get("decisionId"),
                    "tick": record.get("tick"),
                    "recorded": recorded,
                    "replayed": replayed,
                }
            )
    return {"records": total, "identical": total - len(mismatches), "mismatches": mismatches}


def read_log(path: Path) -> list[dict[str, Any]]:
    with Path(path).open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
