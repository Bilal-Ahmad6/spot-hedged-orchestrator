"""How far is the closed-form packing from the MILP optimum? (docs/07 section 5)

    python scripts/milp_gap.py --scenarios 300   # -> experiments/results/milp_gap.json

For random (demand, assumed q, discount) scenarios with the same constraints the
MILP solves (survival, floor, spot-share cap, pool diversity), the hourly cost
of each packing is divided by the MILP optimum:

* ``single-4``: P3's packing, one 4-vCPU shape for every pool;
* ``mixed-8+2``: 8-vCPU nodes for the bulk, 2-vCPU nodes for the remainder.

Both use P3's capacity targets (same floor, same q) so the ratio isolates the
packing; the stress floor of P3+ is a different constraint set and is not
compared here.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from test_milp_agreement import build  # noqa: E402  (same scenario builder as the test)

from spothedge.policy.hedged import HedgedPolicy  # noqa: E402
from spothedge.policy.hedged_milp import solve_milp  # noqa: E402

PACKINGS = {
    "single-4": {},
    "mixed-8+2": {"mixed_shapes": True, "base_vcpu": 8},
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261115)
    parser.add_argument("--out", default="experiments/results/milp_gap.json")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    ratios: dict[str, list[float]] = {name: [] for name in PACKINGS}
    for _ in range(args.scenarios):
        demand = rng.uniform(30.0, 160.0)
        q = rng.choice([1.0 / 6.0, 1.0 / 3.0])
        discount = rng.choice([0.4, 0.5, 0.65, 0.75, 0.8])
        _, ctx, effective, floor = build(demand, q, discount)
        milp = solve_milp(ctx, effective, floor, q, discount > q)
        if milp.status != "Optimal":
            continue
        for name, options in PACKINGS.items():
            plan = HedgedPolicy(**options).decide(ctx)
            ratios[name].append(plan.predicted_cost_per_hour / milp.cost_per_hour)

    summary = {
        "scenarios": args.scenarios,
        "seed": args.seed,
        "packings": {
            name: {
                "mean_ratio": round(statistics.fmean(values), 4),
                "median_ratio": round(statistics.median(values), 4),
                "p95_ratio": round(sorted(values)[int(0.95 * (len(values) - 1))], 4),
                "worst_ratio": round(max(values), 4),
                "n": len(values),
            }
            for name, values in ratios.items()
        },
    }
    Path(args.out).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for name, row in summary["packings"].items():
        print(
            f"{name:<10} mean {row['mean_ratio']:.3f}x  median {row['median_ratio']:.3f}x  "
            f"p95 {row['p95_ratio']:.3f}x  worst {row['worst_ratio']:.3f}x  (n={row['n']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
