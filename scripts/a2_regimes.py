"""Low / normal / peak regime figures for the Assignment 2 workload table (section 3.4).

    python scripts/a2_regimes.py            # -> experiments/results/a2_regimes.json

Runs P1, P3 and P3+ v2 over the 30-day trace at the primary setting (65 % discount,
independent interruptions, assumed q = 1/6, 120 s notice, seed 7 = the seed of the
committed baseline runs) and splits every simulated minute into three demand regimes:

* **low**: demand <= 50 vCPU (the trough; the trace minimum is 40)
* **normal**: 60 <= demand <= 80 vCPU (around the 70 vCPU mean)
* **peak**: demand >= 140 vCPU (the trace p95 is 142.9, the maximum 160)

The cost of each minute is exact: the engine calls ``CostLedger.accrue`` once per tick,
so the script records the ledger's running total around each call. Nothing in the
engine changes, and the 30-day totals are checked against the committed baselines
(``experiments/results/baseline_p1.json`` and ``hedged_p3.json``) before anything is
written.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spothedge.config import load_config  # noqa: E402
from spothedge.simulate.engine import Simulation  # noqa: E402
from spothedge.simulate.interruptions import InterruptionConfig  # noqa: E402
from spothedge.simulate.runner import build_policy, load_demand  # noqa: E402

REGIMES = {
    "low": (0.0, 50.0),
    "normal": (60.0, 80.0),
    "peak": (140.0, 1e9),
}
POLICIES = {"p1": "P1 on-demand HPA+CA", "p3": "P3 hedged", "p3plus2": "P3+ v2 (exploratory)"}
COMMITTED = {
    "p1": "experiments/results/baseline_p1.json",
    "p3": "experiments/results/hedged_p3.json",
}


def run_policy(config, demand, key: str, seed: int):
    interruptions = InterruptionConfig(
        model="independent",
        correlated_q=config.policy.loss_fraction_q,
        notice_seconds=config.policy.notice_seconds,
    )
    simulation = Simulation(
        config=config,
        policy=build_policy(key, config),
        demand=demand,
        interruptions=interruptions,
        seed=seed,
        timeseries=True,
    )
    ledger = simulation._ledger
    per_tick: list[float] = []
    original = ledger.accrue

    def accrue(nodes, t, dt):
        before = ledger.total_usd
        original(nodes, t, dt)
        per_tick.append(ledger.total_usd - before)

    ledger.accrue = accrue  # type: ignore[method-assign]
    result = simulation.run()
    frame = simulation.timeseries_frame()
    frame["cost_usd"] = per_tick
    return result, frame


def summarise(frame, requests_per_vcpu_s: float, tick_s: float) -> dict:
    out = {}
    for name, (lo, hi) in REGIMES.items():
        part = frame[(frame.demand_vcpu >= lo) & (frame.demand_vcpu <= hi)]
        minutes = len(part)
        hours = minutes * tick_s / 3600.0
        requests = float((part.demand_vcpu * requests_per_vcpu_s * tick_s).sum())
        served = float((part.demand_vcpu * part.served_fraction).sum() / part.demand_vcpu.sum())
        cost = float(part.cost_usd.sum())
        out[name] = {
            "minutes": minutes,
            "share_of_month": minutes / len(frame),
            "mean_demand_vcpu": float(part.demand_vcpu.mean()),
            "mean_requests_per_s": float(part.demand_vcpu.mean() * requests_per_vcpu_s),
            "mean_on_demand_vcpu": float(part.capacity_on_demand_vcpu.mean()),
            "mean_spot_vcpu": float(part.capacity_spot_vcpu.mean()),
            "spot_share_of_ready_capacity": float(
                part.capacity_spot_vcpu.sum()
                / (part.capacity_spot_vcpu.sum() + part.capacity_on_demand_vcpu.sum())
            ),
            "cost_per_hour_usd": cost / hours,
            "cost_per_million_requests_usd": cost / requests * 1e6,
            "p95_mean_ms": float(np.minimum(part.p95_ms, 1000.0).mean()),
            "p95_p95_ms": float(np.percentile(np.minimum(part.p95_ms, 1000.0), 95)),
            "availability": served,
            "violation_minutes": int(part.violation.sum()),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default=str(ROOT / "configs/base.yaml"))
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", default=str(ROOT / "experiments/results/a2_regimes.json"))
    args = parser.parse_args(argv)

    config = load_config(Path(args.config))
    demand = load_demand(ROOT / config.workload.demand_csv)
    rps = config.workload.requests_per_vcpu_second
    tick = float(config.policy.tick_seconds)

    payload: dict = {
        "description": "Assignment 2 section 3.4 regimes; see scripts/a2_regimes.py",
        "setting": {
            "discount": config.price.spot_discount,
            "on_demand_usd_per_vcpu_hour": config.price.on_demand_usd_per_vcpu_hour,
            "interruption": "independent",
            "assumed_q": config.policy.loss_fraction_q,
            "notice_seconds": config.policy.notice_seconds,
            "headroom_h": config.policy.headroom_h,
            "seed": args.seed,
            "requests_per_vcpu_second": rps,
            "regimes_vcpu": {k: [lo, min(hi, 160.0)] for k, (lo, hi) in REGIMES.items()},
        },
        "policies": {},
    }
    for key, label in POLICIES.items():
        result, frame = run_policy(config, demand, key, args.seed)
        if abs(frame.cost_usd.sum() - result.cost_usd) > 1e-6:
            raise SystemExit(f"{key}: per-tick costs do not add up to the ledger total")
        if key in COMMITTED:
            recorded = json.loads((ROOT / COMMITTED[key]).read_text())
            recorded_cost = recorded.get("cost_usd", recorded.get("metrics", {}).get("cost_usd"))
            if recorded_cost is not None and abs(recorded_cost - result.cost_usd) > 0.01:
                raise SystemExit(
                    f"{key}: 30-day cost {result.cost_usd:.2f} != committed {recorded_cost:.2f}"
                )
        payload["policies"][key] = {
            "label": label,
            "cost_30d_usd": result.cost_usd,
            "monthly_usd": result.cost_usd * 730.0 / 720.0,
            "cost_by_pool_30d_usd": result.cost_by_pool,
            "availability": result.availability,
            "violation_minutes": result.violation_seconds / 60.0,
            "total_requests": result.total_requests,
            "node_hours_30d": result.node_hours,
            "node_launches_30d": result.node_launches,
            "cost_per_million_requests_usd": result.cost_usd / result.total_requests * 1e6,
            "regimes": summarise(frame, rps, tick),
        }
        print(f"{label}: ${result.cost_usd:,.2f} / 30 d", file=sys.stderr)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
