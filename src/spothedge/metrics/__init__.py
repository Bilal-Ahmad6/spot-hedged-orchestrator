"""Observability adapters: Prometheus queries and the OpenCost cost cross-check.

These are read-only clients. They never act on the cluster; they turn what the
cluster reports into the same metric definitions the simulator uses
(docs/06-observability.md), so T1 and T3 numbers are directly comparable.
"""

from spothedge.metrics.opencost import (
    AllocationRow,
    AssetNode,
    CrossCheck,
    cross_check_ledger,
    parse_allocation,
    parse_assets,
)
from spothedge.metrics.prometheus import (
    PrometheusClient,
    Sample,
    Series,
    parse_query_response,
    violation_minutes,
)

__all__ = [
    "AllocationRow",
    "AssetNode",
    "CrossCheck",
    "PrometheusClient",
    "Sample",
    "Series",
    "cross_check_ledger",
    "parse_allocation",
    "parse_assets",
    "parse_query_response",
    "violation_minutes",
]
