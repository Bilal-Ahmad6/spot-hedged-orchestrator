"""Abrupt-loss accounting for the data-plane drain test (H4 / A4).

Why per-pod pinning: the first abrupt test (docs/PROGRESS, 2026-11-13) killed a
pod while the load generator went through the Service. kube-proxy spread ~20
in-flight requests over four pods and dropped the dead endpoint quickly, so the
killed pod held a handful of connections and the test saw zero failures - a
measurement of the harness, not of the system.

With pinning, every load-generator worker sends to one pod IP (from the
headless Service), so the victim pod carries a known share of the load at the
moment it dies. Failures are then split in two, because they mean different
things:

* **in-flight loss** - requests that had *started* before the kill and failed:
  this is the quantity H4 predicts with Little's law, ``L = lambda_pod x W``;
* **stale-endpoint errors** - requests sent to the dead IP *after* the kill,
  before the worker re-resolved. These are an artefact of pinning (a real
  client behind kube-proxy would not send them) and are reported separately,
  never added to the loss.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RequestFailure:
    target: str  # pod IP the request was pinned to
    started: float  # wall-clock seconds
    ended: float
    kind: str  # exception name or HTTP status


@dataclass(frozen=True, slots=True)
class AbruptLossResult:
    victim_targets: tuple[str, ...]
    kill_time: float
    in_flight_lost: int
    stale_endpoint_errors: int
    other_failures: int
    predicted_in_flight: float | None

    @property
    def prediction_error(self) -> float | None:
        if self.predicted_in_flight in (None, 0):
            return None
        return (self.in_flight_lost - self.predicted_in_flight) / self.predicted_in_flight

    def to_dict(self) -> dict:
        return {
            "victim_targets": list(self.victim_targets),
            "kill_time": self.kill_time,
            "in_flight_lost": self.in_flight_lost,
            "stale_endpoint_errors": self.stale_endpoint_errors,
            "other_failures": self.other_failures,
            "predicted_in_flight_littles_law": self.predicted_in_flight,
            "prediction_error": self.prediction_error,
        }


def littles_law_in_flight(rate_per_second: float, mean_latency_seconds: float) -> float:
    """Expected requests open on one pod: ``L = lambda x W``."""

    if rate_per_second < 0 or mean_latency_seconds < 0:
        raise ValueError("rate and latency must be non-negative")
    return rate_per_second * mean_latency_seconds


def split_abrupt_loss(
    failures: Iterable[RequestFailure | Mapping],
    kill_time: float,
    victim_targets: Sequence[str],
    rate_per_victim: float | None = None,
    mean_latency_seconds: float | None = None,
    grace_seconds: float = 0.0,
) -> AbruptLossResult:
    """Classify failures around an abrupt pod kill at ``kill_time``.

    ``grace_seconds`` widens the "started before the kill" window to absorb
    clock skew between the host that issued the kill and the load-generator pod
    (both are on one machine for kind, so 0 is the default).
    """

    victims = set(victim_targets)
    in_flight = stale = other = 0
    for item in failures:
        failure = item if isinstance(item, RequestFailure) else RequestFailure(**item)
        if failure.target not in victims:
            other += 1
        elif failure.started <= kill_time + grace_seconds and failure.ended >= kill_time:
            in_flight += 1
        elif failure.started > kill_time + grace_seconds:
            stale += 1
        else:
            other += 1  # failed on the victim before it was killed: unrelated
    predicted = None
    if rate_per_victim is not None and mean_latency_seconds is not None:
        predicted = littles_law_in_flight(rate_per_victim, mean_latency_seconds) * len(victims)
    return AbruptLossResult(
        victim_targets=tuple(sorted(victims)),
        kill_time=kill_time,
        in_flight_lost=in_flight,
        stale_endpoint_errors=stale,
        other_failures=other,
        predicted_in_flight=predicted,
    )
