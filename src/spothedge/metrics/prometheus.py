"""Minimal Prometheus HTTP API client and response parser (stdlib only).

Why not a client library: the controller image must stay small, and the two
endpoints we need (``/api/v1/query`` and ``/api/v1/query_range``) return a stable,
documented JSON shape. Parsing is separated from transport so it can be tested
against recorded responses without a running Prometheus.

The PromQL in :data:`QUERIES` implements the metric definitions in
docs/06-observability.md. ``violation_minutes`` applies the *same* SLO rule as the
simulator (p95 above threshold **or** per-minute availability below target), so
a cluster minute and a simulated minute are counted identically.
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: PromQL for each observable metric. ``{selector}`` is replaced by a label
#: selector such as ``app="checkout"`` so the same queries work in any namespace.
QUERIES: dict[str, str] = {
    # Requests per second over a 1-minute window.
    "request_rate": "sum(rate(http_requests_total{{{selector}}}[1m]))",
    # Non-2xx/3xx responses per second (5xx and client-observed resets are
    # exported by the service as status="5xx"/"reset").
    "error_rate": 'sum(rate(http_requests_total{{{selector},status!~"2..|3.."}}[1m]))',
    # 1-minute p95 latency from the service histogram, in seconds.
    "p95_latency_s": (
        "histogram_quantile(0.95, sum by (le) "
        "(rate(http_request_duration_seconds_bucket{{{selector}}}[1m])))"
    ),
    # CPU actually used by the service, in cores (cAdvisor).
    "cpu_usage_cores": (
        'sum(rate(container_cpu_usage_seconds_total{{{selector},container!=""}}[1m]))'
    ),
    # Allocatable CPU per capacity pool (kube-state-metrics + node labels).
    "allocatable_cores_by_pool": (
        "sum by (label_spothedge_io_pool) ("
        'kube_node_status_allocatable{{resource="cpu"}} '
        "* on (node) group_left(label_spothedge_io_pool) kube_node_labels)"
    ),
}


@dataclass(frozen=True, slots=True)
class Sample:
    timestamp: float
    value: float


@dataclass(frozen=True, slots=True)
class Series:
    """One labelled time series (a vector result is a series with one sample)."""

    labels: Mapping[str, str]
    samples: tuple[Sample, ...] = field(default_factory=tuple)

    @property
    def last(self) -> float | None:
        return self.samples[-1].value if self.samples else None


def _to_float(raw: Any) -> float:
    """Prometheus encodes sample values as strings, including NaN and +Inf."""

    if isinstance(raw, int | float):
        return float(raw)
    text = str(raw).strip()
    lowered = text.lower()
    if lowered == "nan":
        return math.nan
    if lowered in {"+inf", "inf"}:
        return math.inf
    if lowered == "-inf":
        return -math.inf
    return float(text)


def parse_query_response(payload: Mapping[str, Any] | str) -> list[Series]:
    """Parse an ``/api/v1/query`` or ``/api/v1/query_range`` response.

    Supports the ``vector``, ``matrix`` and ``scalar`` result types. Raises
    ``ValueError`` on an error response, so a broken query is never mistaken for
    "no data".
    """

    if isinstance(payload, str):
        payload = json.loads(payload)
    status = payload.get("status")
    if status != "success":
        raise ValueError(
            f"prometheus error: {payload.get('errorType', 'unknown')}: "
            f"{payload.get('error', 'no message')}"
        )
    data = payload.get("data") or {}
    result_type = data.get("resultType")
    result = data.get("result")

    if result_type == "scalar":
        timestamp, value = result
        return [Series(labels={}, samples=(Sample(float(timestamp), _to_float(value)),))]

    if result_type not in {"vector", "matrix"}:
        raise ValueError(f"unsupported resultType {result_type!r}")

    series: list[Series] = []
    for item in result or []:
        labels = dict(item.get("metric") or {})
        if result_type == "vector":
            timestamp, value = item["value"]
            samples = (Sample(float(timestamp), _to_float(value)),)
        else:
            samples = tuple(
                Sample(float(timestamp), _to_float(value)) for timestamp, value in item["values"]
            )
        series.append(Series(labels=labels, samples=samples))
    return series


@dataclass
class PrometheusClient:
    """Thin read-only client. ``base_url`` is e.g. ``http://localhost:9090``."""

    base_url: str
    timeout_seconds: float = 10.0

    def _get(self, path: str, params: Mapping[str, Any]) -> list[Series]:
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{self.base_url.rstrip('/')}{path}?{query}"
        with urllib.request.urlopen(url, timeout=self.timeout_seconds) as response:  # noqa: S310
            return parse_query_response(json.loads(response.read().decode("utf-8")))

    def query(self, promql: str, at: float | None = None) -> list[Series]:
        return self._get("/api/v1/query", {"query": promql, "time": at})

    def query_range(self, promql: str, start: float, end: float, step: float = 60.0):
        return self._get(
            "/api/v1/query_range",
            {"query": promql, "start": start, "end": end, "step": step},
        )

    def metric(self, name: str, selector: str = 'app="checkout"', **kwargs) -> list[Series]:
        """Run one of the named :data:`QUERIES` (instant, or range if start/end given)."""

        promql = QUERIES[name].format(selector=selector)
        if "start" in kwargs and "end" in kwargs:
            return self.query_range(promql, **kwargs)
        return self.query(promql, at=kwargs.get("at"))


def violation_minutes(
    p95_ms: Sequence[float],
    availability: Sequence[float],
    p95_threshold_ms: float = 150.0,
    min_availability: float = 0.999,
) -> int:
    """Count SLO-violation minutes with the simulator's rule.

    A minute violates the SLO when its p95 exceeds the threshold **or** its
    availability falls below the target. A missing p95 (NaN: no traffic) is not a
    violation; an infinite p95 (no capacity) is.
    """

    if len(p95_ms) != len(availability):
        raise ValueError("p95 and availability series must be aligned per minute")
    count = 0
    for latency, avail in zip(p95_ms, availability, strict=True):
        slow = not math.isnan(latency) and latency > p95_threshold_ms
        failing = not math.isnan(avail) and avail < min_availability
        if slow or failing:
            count += 1
    return count


def per_minute_availability(requests: Iterable[float], errors: Iterable[float]) -> list[float]:
    """``1 - errors/requests`` per minute; NaN where there was no traffic."""

    values: list[float] = []
    for total, failed in zip(requests, errors, strict=True):
        values.append(math.nan if total <= 0 else max(0.0, 1.0 - failed / total))
    return values
