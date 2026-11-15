"""Cost ledger: the authoritative money counter.

Billing runs from launch to termination (not from readiness), which is how cloud
providers charge and is the convention stated in the report. Idle and draining
capacity is billed on purpose: that is what makes a cost comparison honest.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from spothedge.model.types import InstanceType, Pool, PriceTable
from spothedge.simulate.nodes import SimNode


@dataclass
class CostLedger:
    prices: PriceTable
    catalogue: Mapping[str, InstanceType]
    total_usd: float = 0.0
    by_pool: dict[Pool, float] = field(default_factory=lambda: dict.fromkeys(Pool, 0.0))
    node_seconds: float = 0.0
    # Optional time-varying multiplier on spot prices (volatile-price slice).
    spot_multiplier: Callable[[float], float] | None = None

    _rates: dict[tuple[Pool, str], float] = field(default_factory=dict, repr=False)

    def _rate(self, pool: Pool, instance_type: str) -> float:
        """Hourly price of one node, memoised (prices are fixed for a run)."""

        key = (pool, instance_type)
        rate = self._rates.get(key)
        if rate is None:
            rate = self.prices.usd_per_hour(pool, self.catalogue[instance_type])
            self._rates[key] = rate
        return rate

    def accrue(self, nodes: Iterable[SimNode], t: float, dt: float) -> None:
        # Evaluate the multiplier at the interval midpoint: exact for a linear
        # price and within 0.1 % for a 6-hour sinusoid at 60 s ticks.
        spot_factor = self.spot_multiplier(t + dt / 2.0) if self.spot_multiplier else 1.0
        end = t + dt
        rates = self._rates
        by_pool = self.by_pool
        total = self.total_usd
        node_seconds = self.node_seconds
        # Same arithmetic, in the same order, as ``SimNode.billing_seconds``;
        # inlined because this loop runs once per node per tick.
        for node in nodes:
            begin = t if t > node.launched_at else node.launched_at
            complete = node.drain_complete_at
            finish = (end if end < complete else complete) if complete else end
            seconds = finish - begin
            if seconds <= 0:
                continue
            pool = node.pool
            rate = rates.get((pool, node.instance_type))
            if rate is None:
                rate = self._rate(pool, node.instance_type)
            if pool is not Pool.ON_DEMAND:
                rate *= spot_factor
            amount = rate * seconds / 3600.0
            total += amount
            by_pool[pool] += amount
            node_seconds += seconds
        self.total_usd = total
        self.node_seconds = node_seconds

    def node_hours(self) -> float:
        return self.node_seconds / 3600.0
