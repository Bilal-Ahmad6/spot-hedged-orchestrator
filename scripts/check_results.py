"""Independent check of the Deliverable 3 simulator numbers.

Copy this file into the project folder (next to README.md) and run:
    .venv\\Scripts\\python.exe check_results.py
It only reads the project and prints results. It changes no files. Takes 1-2 minutes.
"""
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, "src")
from spothedge.config import load_config
from spothedge.simulate.engine import Simulation
from spothedge.simulate.interruptions import InterruptionConfig
from spothedge.simulate.runner import build_policy, load_demand

cfg = load_config(Path("configs/base.yaml"))
demand = load_demand(Path(cfg.workload.demand_csv))
MONTH = 730 / 720  # 30-day run -> 730-hour month
bad = 0


def show(name, got, report, tol):
    global bad
    ok = abs(got - report) <= tol
    bad += not ok
    print(f"  {'MATCH   ' if ok else 'MISMATCH'} {name:<46} computed {got:>10,.2f}   report {report:>10,.2f}")


class Swap:
    """Run policy a, then switch to policy b at time `at`."""

    def __init__(self, a, b, at):
        self.a, self.b, self.at, self.name = a, b, at, "swap"

    def decide(self, ctx):
        return (self.b if ctx.now_seconds >= self.at else self.a).decide(ctx)

    def __getattr__(self, key):
        return getattr(self.a, key)


def run(policy, config=cfg, model="independent", q=None):
    ic = InterruptionConfig(
        model=model,
        correlated_q=config.policy.loss_fraction_q if q is None else q,
        notice_seconds=config.policy.notice_seconds,
    )
    sim = Simulation(config=config, policy=policy, demand=demand, interruptions=ic, seed=7, timeseries=True)
    ledger, cost = sim._ledger, []
    original = ledger.accrue

    def accrue(nodes, t, dt):
        before = ledger.total_usd
        original(nodes, t, dt)
        cost.append((ledger.total_usd - before) * 60)

    ledger.accrue = accrue
    result = sim.run()
    frame = sim.timeseries_frame()
    frame["usd_h"] = cost
    frame["ready"] = frame.capacity_on_demand_vcpu + frame.capacity_spot_vcpu
    return result, frame, sim


try:
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
except FileNotFoundError:
    sha = "unknown"
print(f"commit {sha or 'unknown'} | Python {sys.version.split()[0]} | {sys.platform}")

print("\n1. Monthly totals (seed 7)")
r1, f1, _ = run(build_policy("p1", cfg))
r3, f3, _ = run(build_policy("p3", cfg))
show("P1 cost, $/month", r1.cost_usd * MONTH, 2667.01, 0.01)
show("P3 cost, $/month", r3.cost_usd * MONTH, 1969.17, 0.01)
show("Saving, %", 100 * (1 - r3.cost_usd / r1.cost_usd), 26.2, 0.05)
show("P3 availability, %", 100 * r3.availability, 99.978, 0.0006)
show("P3 violation minutes", r3.violation_seconds / 60, 59, 0)
show("P1 violation minutes", r1.violation_seconds / 60, 1224, 0)
show("P3 node launches", r3.node_launches, 11499, 0)
show("P1 node launches", r1.node_launches, 2735, 0)

print("\n2. Load levels (Table 5)")
expect = {"low": (1.90, 2.34, 46.1, 52.1), "normal": (2.70, 3.66, 47.0, 117.2), "peak": (4.82, 7.13, 48.2, 52.6)}
masks = {"low": demand <= 50, "normal": (demand >= 60) & (demand <= 80), "peak": demand >= 140}
for level, m in masks.items():
    c3, c1, p3, p1 = expect[level]
    show(f"{level}: P3 $/hour", f3.usd_h[m].mean(), c3, 0.0051)
    show(f"{level}: P1 $/hour", f1.usd_h[m].mean(), c1, 0.0051)
    show(f"{level}: P3 mean p95 ms (capped at 1 s)", f3.p95_ms[m].clip(upper=1000).mean(), p3, 0.051)
    show(f"{level}: P1 mean p95 ms (capped at 1 s)", f1.p95_ms[m].clip(upper=1000).mean(), p1, 0.051)

print("\n3. Saving at published Azure prices")
az = replace(cfg, price=replace(cfg.price, on_demand_usd_per_vcpu_hour=0.048, spot_discount=0.7889))
a1 = run(build_policy("p1", az), az)[0].cost_usd * MONTH
a3 = run(build_policy("p3", az), az)[0].cost_usd * MONTH
show("P1 cost, $/month", a1, 3200.41, 0.01)
show("Saving, %", 100 * (1 - a3 / a1), 42.2, 0.051)

print("\n4. Policy update at day 14.5")
at = 14.5 * 86400
i = int(at // 60)
_, g, _ = run(Swap(build_policy("p3", cfg), build_policy("p3plus2", cfg), at))
day, base = g.loc[i : i + 1439], f3.loc[i : i + 1439]
show("Next 24 h with update, $/hour", day.usd_h.mean(), 2.30, 0.0051)
show("Next 24 h without update, $/hour", base.usd_h.mean(), 2.42, 0.0051)
show("Mean spot share after update, %", 100 * (day.capacity_spot_vcpu / day.ready).mean(), 84.4, 0.051)
show("Violation minutes, next 24 h", day.violation.sum(), 0, 0)
print("  Ready vCPU, minute -1 to +3:", [round(float(v), 1) for v in g.ready[i - 1 : i + 4]])
print("  On-demand vCPU, same minutes:", [round(float(v), 1) for v in g.capacity_on_demand_vcpu[i - 1 : i + 4]])
print("  -> one-minute capacity dip, as described in Section 5.2 of the report")

print("\n5. Spot failover, correlated reclaims (loss fraction q = 1/3)")
rc, h, s = run(build_policy("p3", cfg), model="correlated", q=1 / 3)
e = max(s._events, key=lambda x: x.lost_vcpu)
j = int(e.started // 60)
w = h.loc[j : j + 30]
show("Nodes reclaimed in largest event", len(e.node_ids), 15, 0)
show("vCPU reclaimed", e.lost_vcpu, 55.5, 0.01)
show("Ready vCPU before", h.ready[j - 1], 210.9, 0.051)
show("Lowest ready vCPU", w.ready.min(), 155.4, 0.051)
show("Recovered after, seconds", e.recovered_at - e.started, 120, 0)
show("Worst p95 in window, ms", w.p95_ms.max(), 47.6, 0.051)
show("Interruptions in the month", rc.interruption_count, 143, 0)
show("P3 violation minutes", rc.violation_seconds / 60, 59, 0)
show("Recovery median, seconds", np.median(s._recovery_seconds), 120, 0)
show("Recovery p95, seconds", np.percentile(s._recovery_seconds, 95), 300, 0)
r2 = run(build_policy("p2", cfg), model="correlated", q=1 / 3)[0]
show("P2 cost, $/month", r2.cost_usd * MONTH, 1534, 0.51)
show("P2 violation minutes", r2.violation_seconds / 60, 301, 0)

print(f"\nMismatches: {bad}")
