"""End-to-end reproducibility check (acceptance criterion A1, docs/03 section 12).

``spothedge verify`` answers one question: *if someone clones the repository,
do they get our numbers?* It runs four groups of checks and exits non-zero if
any fails:

1. **Trace integrity** - the demand CSV hashes to the value recorded when it was
   built, and its envelope matches the reference workload (40 vCPU min, 70 vCPU
   mean, 160 vCPU peak, 43,200 one-minute rows, >= 20 steep ramps).
2. **Fairness** - P1, P2 and P3 are run on the *same* trace, seed, price table,
   headroom and interruption model (docs/03 section 8); the check reads these
   back from each run rather than trusting the call site.
3. **Determinism** - the hedged cell is run twice and must be bit-identical.
4. **Regression** - headline metrics of each cell are diffed against
   ``experiments/expected/verify_cells.json``. ``--full`` additionally re-runs
   the 30-day baselines and diffs them against the recorded results quoted in
   docs/PROGRESS.md.

The short cells (3 days, correlated interruptions so the reclaim path is
exercised) take ~15 s, which is cheap enough for CI on every push.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from spothedge.config import Config, load_config
from spothedge.simulate.interruptions import InterruptionConfig
from spothedge.simulate.runner import git_sha, load_demand, sha256_file, simulate

#: Metrics diffed between runs. Wall time and per-event lists are excluded.
HEADLINE_METRICS = (
    "cost_usd",
    "availability",
    "violation_seconds",
    "lost_in_flight",
    "node_launches",
    "node_drains",
    "interruption_count",
    "p95_p95_ms",
    "mean_capacity_vcpu",
)

#: Relative tolerance for float metrics. Results are deterministic on one
#: platform; this only absorbs last-bit libm differences between OSes.
REL_TOL = 1e-6

#: The three compared policies (proposal objective 6). P0 is a reference, not a
#: competitor, so it is not part of the fairness check.
VERIFY_POLICIES = ("p1", "p2", "p3")

#: Recorded 30-day results checked by ``--full`` (seed 7, I1, 65 % discount).
RECORDED_RESULTS = {
    "p1": "experiments/results/baseline_p1.json",
    "p2": "experiments/results/baseline_p2.json",
    "p3": "experiments/results/hedged_p3.json",
}


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class VerifyCell:
    """One fixed simulation cell."""

    policy: str
    seed: int = 1
    days: int = 3
    discount: float = 0.65
    model: str = "correlated"
    q: float = 1.0 / 6.0
    correlated_prob_per_hour: float = 0.25  # high, so 3 days contain reclaims
    notice_seconds: int = 120

    @property
    def key(self) -> str:
        return f"{self.policy}-seed{self.seed}-{self.days}d-{self.model}"


# --------------------------------------------------------------------- checks


def check_trace(demand_csv: Path, meta_path: Path | None = None) -> CheckResult:
    """Hash and envelope checks from docs/03 section 3."""

    detail: dict[str, Any] = {"path": str(demand_csv)}
    if not demand_csv.exists():
        return CheckResult("trace", False, {**detail, "error": "demand CSV missing"})

    values = load_demand(demand_csv)
    digest = sha256_file(demand_csv)
    ramps = int(np.sum(np.diff(values) > 2.0))
    detail.update(
        {
            "sha256": digest,
            "rows": int(len(values)),
            "min": round(float(values.min()), 3),
            "mean": round(float(values.mean()), 3),
            "max": round(float(values.max()), 3),
            "ramp_minutes_over_2vcpu": ramps,
        }
    )
    problems: list[str] = []
    if len(values) != 43_200:
        problems.append(f"expected 43200 rows, got {len(values)}")
    if np.any(values < 0):
        problems.append("negative demand")
    if not 39.0 <= values.min() <= 41.0:
        problems.append(f"min {values.min():.2f} outside 40 +/- 1")
    if not 67.0 <= values.mean() <= 73.0:
        problems.append(f"mean {values.mean():.2f} outside 70 +/- 3")
    if not 155.0 <= values.max() <= 160.0 + 1e-6:
        problems.append(f"max {values.max():.2f} outside [155, 160]")
    if ramps < 20:
        problems.append(f"only {ramps} ramp minutes with slope > 2 vCPU/min")

    meta_path = meta_path or demand_csv.with_suffix(".meta.json")
    if meta_path.exists():
        recorded = json.loads(meta_path.read_text(encoding="utf-8")).get("sha256")
        detail["recorded_sha256"] = recorded
        if recorded and recorded != digest:
            problems.append("trace hash differs from the value recorded at build time")
    else:
        problems.append(f"no build metadata at {meta_path}")

    detail["problems"] = problems
    return CheckResult("trace", not problems, detail)


def _cell_config(base: Config, cell: VerifyCell) -> Config:
    return replace(base, price=replace(base.price, spot_discount=cell.discount))


def _interruptions(cell: VerifyCell) -> InterruptionConfig:
    return InterruptionConfig(
        model=cell.model,
        correlated_q=cell.q,
        correlated_prob_per_hour=cell.correlated_prob_per_hour,
        notice_seconds=cell.notice_seconds,
    )


def run_cell(base: Config, demand: np.ndarray, demand_sha: str, cell: VerifyCell) -> dict:
    """Run one cell and return its headline metrics plus the inputs it actually used."""

    config = _cell_config(base, cell)
    interruptions = _interruptions(cell)
    result, _ = simulate(
        config,
        demand[: cell.days * 1440],
        policy_name=cell.policy,
        interruptions=interruptions,
        seed=cell.seed,
    )
    row = result.to_dict()
    return {
        "cell": asdict(cell),
        "metrics": {name: row[name] for name in HEADLINE_METRICS},
        "inputs": {
            "demand_sha256": demand_sha,
            "seed": cell.seed,
            "price": asdict(config.price),
            "headroom_h": config.policy.headroom_h,
            "interruptions": asdict(interruptions),
        },
    }


def check_fairness(runs: dict[str, dict]) -> CheckResult:
    """Every compared policy must have seen identical inputs."""

    reference = next(iter(runs.values()))["inputs"]
    mismatches = {
        key: [name for name, value in run["inputs"].items() if value != reference[name]]
        for key, run in runs.items()
    }
    mismatches = {key: names for key, names in mismatches.items() if names}
    return CheckResult(
        "fairness",
        not mismatches,
        {"shared_inputs": sorted(reference), "mismatches": mismatches},
    )


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float):
        if math.isnan(a) or math.isnan(b):
            return math.isnan(a) and math.isnan(b)
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-9)
    return a == b


def diff_metrics(expected: dict, actual: dict) -> dict[str, dict]:
    """Return ``{metric: {expected, actual}}`` for every metric that differs."""

    diffs: dict[str, dict] = {}
    for name in sorted(set(expected) | set(actual)):
        if not _close(expected.get(name), actual.get(name)):
            diffs[name] = {"expected": expected.get(name), "actual": actual.get(name)}
    return diffs


def check_determinism(base: Config, demand: np.ndarray, demand_sha: str) -> CheckResult:
    cell = VerifyCell(policy="p3")
    first = run_cell(base, demand, demand_sha, cell)["metrics"]
    second = run_cell(base, demand, demand_sha, cell)["metrics"]
    identical = first == second  # exact, not approximate
    return CheckResult(
        "determinism",
        identical,
        {"cell": cell.key, "diff": {} if identical else diff_metrics(first, second)},
    )


def check_regression(runs: dict[str, dict], expected_path: Path) -> CheckResult:
    if not expected_path.exists():
        return CheckResult(
            "regression",
            False,
            {
                "error": f"{expected_path} missing; run `spothedge verify --update` "
                "once on a trusted commit and commit the file"
            },
        )
    expected = json.loads(expected_path.read_text(encoding="utf-8"))["cells"]
    diffs: dict[str, Any] = {}
    for key, run in runs.items():
        if key not in expected:
            diffs[key] = "no expected values for this cell"
            continue
        cell_diff = diff_metrics(expected[key]["metrics"], run["metrics"])
        if cell_diff:
            diffs[key] = cell_diff
    return CheckResult("regression", not diffs, {"expected": str(expected_path), "diffs": diffs})


def check_recorded(base: Config, demand: np.ndarray) -> CheckResult:
    """Re-run the 30-day baselines and diff against the recorded results files."""

    diffs: dict[str, Any] = {}
    for policy, path in RECORDED_RESULTS.items():
        recorded = json.loads(Path(path).read_text(encoding="utf-8"))
        settings = recorded["interruptions"]
        interruptions = InterruptionConfig(
            **{k: v for k, v in settings.items() if k in InterruptionConfig.__dataclass_fields__}
        )
        config = replace(
            base,
            price=replace(base.price, spot_discount=recorded["price"]["spot_discount"]),
        )
        result, _ = simulate(
            config, demand, policy_name=policy, interruptions=interruptions, seed=base.workload.seed
        )
        actual = {name: result.to_dict()[name] for name in HEADLINE_METRICS}
        expected = {name: recorded[name] for name in HEADLINE_METRICS if name in recorded}
        cell_diff = diff_metrics(expected, {k: actual[k] for k in expected})
        if cell_diff:
            diffs[policy] = cell_diff
    return CheckResult("recorded-30d", not diffs, {"files": RECORDED_RESULTS, "diffs": diffs})


# ----------------------------------------------------------------------- main


def verify(
    config_path: Path = Path("configs/base.yaml"),
    expected_path: Path = Path("experiments/expected/verify_cells.json"),
    out_dir: Path = Path("experiments/runs/verify"),
    update: bool = False,
    full: bool = False,
) -> int:
    """Run every check, print a table, write ``verify.json``; return an exit code."""

    base = load_config(config_path)
    demand_path = Path(base.workload.demand_csv)
    checks: list[CheckResult] = [check_trace(demand_path)]

    demand = load_demand(demand_path)
    demand_sha = sha256_file(demand_path)
    cells = [VerifyCell(policy=policy) for policy in VERIFY_POLICIES]
    runs = {cell.key: run_cell(base, demand, demand_sha, cell) for cell in cells}

    checks.append(check_fairness(runs))
    checks.append(check_determinism(base, demand, demand_sha))

    if update:
        expected_path.parent.mkdir(parents=True, exist_ok=True)
        expected_path.write_text(
            json.dumps(
                {
                    "generated_at_commit": git_sha(),
                    "config": str(config_path),
                    "demand_sha256": demand_sha,
                    "tolerance": {"relative": REL_TOL},
                    "cells": runs,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"wrote {expected_path}")
    checks.append(check_regression(runs, expected_path))

    if full:
        checks.append(check_recorded(base, demand))

    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "git_sha": git_sha(),
        "ok": all(check.ok for check in checks),
        "checks": [asdict(check) for check in checks],
        "cells": runs,
    }
    (out_dir / "verify.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    width = max(len(check.name) for check in checks)
    for check in checks:
        status = "PASS" if check.ok else "FAIL"
        print(f"  {check.name:<{width}}  {status}")
        if not check.ok:
            print("    " + json.dumps(check.detail, default=str)[:2000])
    for key, run in runs.items():
        metrics = run["metrics"]
        print(
            f"  {key:<28} cost ${metrics['cost_usd']:9.2f}  "
            f"avail {metrics['availability'] * 100:8.4f} %  "
            f"viol {metrics['violation_seconds'] / 60:6.0f} min  "
            f"reclaims {metrics['interruption_count']}"
        )
    print(f"verify: {'PASSED' if report['ok'] else 'FAILED'}  ({out_dir / 'verify.json'})")
    return 0 if report["ok"] else 1
