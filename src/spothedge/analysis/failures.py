"""Run-level failure classification (docs/03 section 9, step 5).

The engine attributes every violating tick to one cause (see
``Simulation._classify_violation``). This module turns those per-run tallies
into a verdict and into the failure table of the report:

* a run **passes** when availability >= the target (99.9 %) *and* its
  violation minutes fit the error budget implied by that target over the run's
  horizon (43.2 min for 30 days);
* a failing run is labelled with its **dominant cause** - the cause with the
  most violation minutes - and keeps the full breakdown, because a run that
  fails "mostly by startup delay, partly by reclaim" is a different story from
  one that fails by reclaim alone.

Keeping the rule here (not in the report) means the report, the tests and any
notebook all classify runs identically.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from spothedge.simulate.engine import VIOLATION_CAUSES

#: Short descriptions used in the report's failure table.
CAUSE_DESCRIPTIONS: dict[str, str] = {
    "floor_exhausted": "spot loss while on-demand capacity alone < demand",
    "reclaim_loss": "spot loss absorbed slower than replacement",
    "infeasible_constraint": "plan hit the node quota (maxNodes)",
    "startup_delay": "ordered capacity still booting (node lead time)",
    "forecast_miss": "demand above the P90 forecast issued one lead time earlier",
    "under_provisioned": "policy's own plan below demand",
    "high_utilisation": "capacity >= demand but queueing p95 above threshold",
}


@dataclass(frozen=True)
class RunVerdict:
    status: str  # "pass" | "fail"
    dominant_cause: str | None
    cause_minutes: Mapping[str, float]
    reasons: tuple[str, ...] = ()
    budget_minutes: float = 0.0

    @property
    def failed(self) -> bool:
        return self.status == "fail"


def error_budget_minutes(horizon_hours: float, min_availability: float = 0.999) -> float:
    """Allowed violation minutes: (1 - target) x horizon. 43.2 min for 30 days."""

    return (1.0 - min_availability) * horizon_hours * 60.0


def classify_run(
    metrics: Mapping[str, Any],
    horizon_hours: float,
    min_availability: float = 0.999,
) -> RunVerdict:
    """Pass/fail verdict and dominant cause for one run's metrics."""

    budget = error_budget_minutes(horizon_hours, min_availability)
    violation_minutes = float(metrics.get("violation_seconds", 0.0)) / 60.0
    availability = float(metrics.get("availability", 1.0))
    causes = {
        cause: seconds / 60.0
        for cause, seconds in (metrics.get("violation_causes") or {}).items()
        if seconds
    }

    reasons: list[str] = []
    if availability < min_availability:
        reasons.append(f"availability {availability * 100:.3f} % < {min_availability * 100:g} %")
    if violation_minutes > budget + 1e-9:
        reasons.append(f"{violation_minutes:.0f} violation min > {budget:.1f} min budget")

    dominant = (
        max(causes, key=lambda c: (causes[c], -VIOLATION_CAUSES.index(c))) if causes else None
    )
    return RunVerdict(
        status="fail" if reasons else "pass",
        dominant_cause=dominant if reasons else None,
        cause_minutes=causes,
        reasons=tuple(reasons),
        budget_minutes=budget,
    )


@dataclass
class FailureGroup:
    """Aggregate of runs sharing a grouping key (e.g. slice x policy x scenario)."""

    key: tuple
    runs: int = 0
    failed: int = 0
    dominant: dict[str, int] = field(default_factory=dict)
    cause_minutes: dict[str, float] = field(default_factory=dict)

    @property
    def failure_rate(self) -> float:
        return self.failed / self.runs if self.runs else 0.0

    def to_dict(self, names: tuple[str, ...]) -> dict[str, Any]:
        mean_minutes = {
            cause: round(total / self.runs, 2)
            for cause, total in sorted(self.cause_minutes.items(), key=lambda kv: -kv[1])
        }
        return {
            **dict(zip(names, self.key, strict=True)),
            "runs": self.runs,
            "failed": self.failed,
            "failure_rate": round(self.failure_rate, 4),
            "dominant_cause_counts": dict(sorted(self.dominant.items(), key=lambda kv: -kv[1])),
            "mean_violation_minutes_by_cause": mean_minutes,
        }


def _lookup(row: Mapping[str, Any], name: str) -> Any:
    if name in row:
        return row[name]
    params = row.get("params") or {}
    return params.get(name)


def failure_table(
    rows: Iterable[Mapping[str, Any]],
    by: tuple[str, ...] = ("slice", "policy", "interruption"),
    min_availability: float = 0.999,
) -> list[dict[str, Any]]:
    """Group matrix rows and count failures and their causes per group."""

    groups: dict[tuple, FailureGroup] = {}
    for row in rows:
        key = tuple(_lookup(row, name) for name in by)
        group = groups.setdefault(key, FailureGroup(key=key))
        verdict = classify_run(row["metrics"], row.get("horizon_hours", 720.0), min_availability)
        group.runs += 1
        for cause, minutes in verdict.cause_minutes.items():
            group.cause_minutes[cause] = group.cause_minutes.get(cause, 0.0) + minutes
        if verdict.failed:
            group.failed += 1
            label = verdict.dominant_cause or "unattributed"
            group.dominant[label] = group.dominant.get(label, 0) + 1
    return [groups[key].to_dict(by) for key in sorted(groups, key=lambda k: tuple(map(str, k)))]
