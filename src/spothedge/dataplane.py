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
    kill_time: float | None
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


def _as_failures(items: Iterable[RequestFailure | Mapping]) -> list[RequestFailure]:
    return [i if isinstance(i, RequestFailure) else RequestFailure(**i) for i in items]


def connection_was_accepted(kind: str) -> bool:
    """True when the failure broke a connection the server had accepted.

    ``urllib`` wraps every error raised while connecting or sending in
    ``URLError`` (refused, connect timeout, unreachable): the server never
    processed that request, so it was not in flight. Errors raised while
    waiting for the response (``RemoteDisconnected``, ``ConnectionResetError``,
    a read ``TimeoutError``) are not wrapped: the request was accepted and then
    lost. HTTP statuses ("503") are answers, not losses.
    """

    return not (kind.startswith("URLError") or kind.isdigit())


def infer_death_time(
    failures: Iterable[RequestFailure | Mapping],
    victim_targets: Sequence[str],
    not_before: float,
) -> float | None:
    """When the victim actually died, read from the failures themselves.

    When a pod or node dies, every accepted connection open to it breaks at
    once, so the earliest such break on a victim at or after ``not_before`` (the
    moment the kill was issued, minus the clock uncertainty) marks the death.
    This uses only the load generator's own clock, so host/pod clock skew and
    the latency of the kill command drop out. ``None`` means nothing open was
    broken - the expected outcome of a graceful drain.

    Measured on kind (2026-11-14): ``docker kill`` of a node returned 1.2-4 s
    after it was issued, but the node died well inside that window; a forced pod
    delete died 1.1 s in. A host-side timestamp misclassifies both.
    """

    victims = set(victim_targets)
    ends = [
        f.ended
        for f in _as_failures(failures)
        if f.target in victims and f.ended >= not_before and connection_was_accepted(f.kind)
    ]
    return min(ends) if ends else None


def split_abrupt_loss(
    failures: Iterable[RequestFailure | Mapping],
    kill_time: float | None,
    victim_targets: Sequence[str],
    rate_per_victim: float | None = None,
    mean_latency_seconds: float | None = None,
    grace_seconds: float = 0.0,
    not_before: float | None = None,
) -> AbruptLossResult:
    """Classify failures on and off the victim around its death at ``kill_time``.

    * **in-flight lost**: on a victim, an accepted connection that broke, open at
      the death (started before it, ended at or after it);
    * **stale / rejected**: on a victim, never accepted (``URLError``) and sent
      after the kill was issued (``not_before``) - refused by a terminating pod
      or sent to a dead IP before the worker re-pinned. Reported, not loss;
    * **other**: everything else (other pods, HTTP errors, earlier failures).

    ``kill_time`` is ``None`` when no accepted connection broke; then nothing is
    in flight by definition.
    """

    victims = set(victim_targets)
    in_flight = stale = other = 0
    for failure in _as_failures(failures):
        if failure.target not in victims:
            other += 1
        elif (
            kill_time is not None
            and connection_was_accepted(failure.kind)
            and failure.started <= kill_time + grace_seconds
            and failure.ended >= kill_time
        ):
            in_flight += 1
        elif (
            not connection_was_accepted(failure.kind)
            and not failure.kind.isdigit()
            and (not_before is None or failure.started >= not_before)
        ):
            stale += 1
        else:
            other += 1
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
