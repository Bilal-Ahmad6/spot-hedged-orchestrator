"""OpenCost response parsing and the ledger cross-check.

OpenCost exposes two views and the distinction matters for a fair comparison:

* ``/allocation`` attributes cost to **workloads** (pods). It excludes idle node
  capacity unless ``includeIdle=true``, in which case idle appears as a
  synthetic ``__idle__`` row.
* ``/assets`` reports what each **node** cost, including idle capacity.

Our simulator's ledger bills whole nodes from launch to termination, so the
cross-check compares the ledger against ``/assets`` Node rows, grouped by
capacity pool. ``/allocation`` is used for efficiency (how much of the bill the
service actually used), not for the cost claim.

Both endpoints wrap results as ``{"code": 200, "data": [ {name: row, ...}, ... ]}``
where each element of ``data`` is one accumulation window. Some versions return a
single mapping instead of a list; both are accepted. Missing numeric fields
default to 0 so that an older OpenCost that omits, say, ``pvCost`` does not fail
the parse, but a missing ``totalCost`` with no components is reported as 0 and
shows up in the cross-check rather than being silently invented.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

IDLE_KEY = "__idle__"
UNALLOCATED_KEY = "__unallocated__"
POOL_LABEL = "spothedge.io/pool"
# Prometheus-sanitised form of the same label, as OpenCost often reports it.
POOL_LABEL_SANITISED = "label_spothedge_io_pool"
COST_COMPONENTS = (
    "cpuCost",
    "gpuCost",
    "ramCost",
    "pvCost",
    "networkCost",
    "loadBalancerCost",
    "sharedCost",
    "externalCost",
)


def _num(row: Mapping[str, Any], key: str) -> float:
    value = row.get(key, 0.0)
    if value is None:
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if math.isnan(number) else number


def _windows(payload: Mapping[str, Any] | str) -> list[Mapping[str, Any]]:
    if isinstance(payload, str):
        payload = json.loads(payload)
    code = payload.get("code", 200)
    if code != 200:
        raise ValueError(f"opencost error {code}: {payload.get('message', 'no message')}")
    data = payload.get("data")
    if data is None:
        return []
    if isinstance(data, Mapping):
        return [data]
    return [window or {} for window in data]


def _total_cost(row: Mapping[str, Any]) -> float:
    if "totalCost" in row and row["totalCost"] is not None:
        return _num(row, "totalCost")
    return sum(_num(row, key) for key in COST_COMPONENTS) + _num(row, "cpuCostAdjustment")


@dataclass(frozen=True, slots=True)
class AllocationRow:
    """One workload's cost over one window."""

    name: str
    namespace: str | None
    node: str | None
    pod: str | None
    controller: str | None
    minutes: float
    cpu_core_hours: float
    cpu_request_avg: float
    cpu_usage_avg: float
    cpu_cost: float
    ram_cost: float
    total_cost: float
    labels: Mapping[str, str] = field(default_factory=dict)

    @property
    def is_idle(self) -> bool:
        return self.name == IDLE_KEY or self.name.endswith(f"/{IDLE_KEY}")

    @property
    def cpu_efficiency(self) -> float | None:
        if self.cpu_request_avg <= 0:
            return None
        return self.cpu_usage_avg / self.cpu_request_avg


def parse_allocation(payload: Mapping[str, Any] | str) -> list[AllocationRow]:
    """Flatten an ``/allocation`` response into rows (all windows, all workloads)."""

    rows: list[AllocationRow] = []
    for window in _windows(payload):
        for name, row in window.items():
            if not isinstance(row, Mapping):
                continue
            properties = row.get("properties") or {}
            rows.append(
                AllocationRow(
                    name=str(row.get("name", name)),
                    namespace=properties.get("namespace"),
                    node=properties.get("node"),
                    pod=properties.get("pod"),
                    controller=properties.get("controller"),
                    minutes=_num(row, "minutes"),
                    cpu_core_hours=_num(row, "cpuCoreHours"),
                    cpu_request_avg=_num(row, "cpuCoreRequestAverage"),
                    cpu_usage_avg=_num(row, "cpuCoreUsageAverage"),
                    cpu_cost=_num(row, "cpuCost") + _num(row, "cpuCostAdjustment"),
                    ram_cost=_num(row, "ramCost") + _num(row, "ramCostAdjustment"),
                    total_cost=_total_cost(row),
                    labels=dict(properties.get("labels") or {}),
                )
            )
    return rows


@dataclass(frozen=True, slots=True)
class AssetNode:
    """One node's cost over one window, from ``/assets``."""

    name: str
    minutes: float
    cpu_cores: float
    cpu_cost: float
    ram_cost: float
    total_cost: float
    preemptible: bool
    labels: Mapping[str, str] = field(default_factory=dict)

    def pool(self, node_pools: Mapping[str, str] | None = None) -> str:
        """Resolve the capacity pool: explicit map, then node label, then preemptible flag."""

        if node_pools and self.name in node_pools:
            return node_pools[self.name]
        for key in (POOL_LABEL, POOL_LABEL_SANITISED):
            if key in self.labels:
                return str(self.labels[key])
        return "spot" if self.preemptible else "on-demand"


def parse_assets(payload: Mapping[str, Any] | str) -> list[AssetNode]:
    """Extract Node assets from an ``/assets`` response; other asset types are skipped."""

    nodes: list[AssetNode] = []
    for window in _windows(payload):
        for key, row in window.items():
            if not isinstance(row, Mapping) or row.get("type") != "Node":
                continue
            properties = row.get("properties") or {}
            nodes.append(
                AssetNode(
                    name=str(properties.get("name") or key.rsplit("/", 1)[-1]),
                    minutes=_num(row, "minutes"),
                    cpu_cores=_num(row, "cpuCores"),
                    cpu_cost=_num(row, "cpuCost"),
                    ram_cost=_num(row, "ramCost"),
                    total_cost=_total_cost(row),
                    preemptible=bool(_num(row, "preemptible")),
                    labels=dict(row.get("labels") or {}),
                )
            )
    return nodes


def cost_by_pool(
    nodes: Iterable[AssetNode], node_pools: Mapping[str, str] | None = None
) -> dict[str, float]:
    totals: dict[str, float] = {}
    for node in nodes:
        pool = node.pool(node_pools)
        totals[pool] = totals.get(pool, 0.0) + node.total_cost
    return totals


@dataclass(frozen=True, slots=True)
class CrossCheck:
    """Ledger vs OpenCost, per pool and in total."""

    ledger: Mapping[str, float]
    opencost: Mapping[str, float]
    tolerance: float

    @property
    def relative_error(self) -> dict[str, float | None]:
        errors: dict[str, float | None] = {}
        for pool in sorted(set(self.ledger) | set(self.opencost)):
            expected = self.ledger.get(pool, 0.0)
            observed = self.opencost.get(pool, 0.0)
            if expected == 0.0:
                errors[pool] = None if observed == 0.0 else math.inf
            else:
                errors[pool] = (observed - expected) / expected
        return errors

    @property
    def total_relative_error(self) -> float | None:
        expected = sum(self.ledger.values())
        if expected == 0:
            return None
        return (sum(self.opencost.values()) - expected) / expected

    @property
    def ok(self) -> bool:
        for error in self.relative_error.values():
            if error is not None and abs(error) > self.tolerance:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "ledger_usd": dict(self.ledger),
            "opencost_usd": dict(self.opencost),
            "relative_error": self.relative_error,
            "total_relative_error": self.total_relative_error,
            "tolerance": self.tolerance,
            "ok": self.ok,
        }


def cross_check_ledger(
    ledger_by_pool: Mapping[str, float],
    assets_payload: Mapping[str, Any] | str,
    node_pools: Mapping[str, str] | None = None,
    tolerance: float = 0.05,
) -> CrossCheck:
    """Compare ledger cost per pool with OpenCost node cost per pool.

    The default 5 % tolerance absorbs OpenCost's per-minute sampling and its RAM
    share of node price (our ledger prices vCPU only). A larger gap means one of
    the two cost models is wrong and must be explained in the report.
    """

    observed = cost_by_pool(parse_assets(assets_payload), node_pools)
    return CrossCheck(ledger=dict(ledger_by_pool), opencost=observed, tolerance=tolerance)
