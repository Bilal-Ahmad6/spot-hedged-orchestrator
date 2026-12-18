"""Deliverable 3 evidence harness: fresh, timestamped runs of the real code.

    python scripts/d3_evidence.py                 # -> evidence/d3_<UTC stamp>/

Nothing in the engine, the policies or the controller changes; this script only
drives them and records what they do. It produces four experiments:

1. ``elasticity_regimes.json`` - Low / Normal / Peak demand regimes over the 30-day
   Azure-derived trace for P1 (on-demand autoscaling), P3 (hedged) and P3+ v2
   (exploratory). Per regime: requests processed, throughput, CPU utilisation of
   ready capacity, derived memory utilisation, spot vs on-demand node counts,
   modelled p95, availability and cost. Node counts are exact: the cost ledger's
   ``accrue`` hook sees every billed node at every tick.
2. ``failover_timeline.json`` - the largest correlated spot-reclaim event (I2,
   q = 1/3 of spot lost at once, 120 s notice) for P3 and for the un-hedged P2
   fixed-ratio baseline on the same seed, minute by minute, plus the engine's own
   reclaim -> rescheduled -> recovered timestamps.
3. ``policy_update_timeline.json`` - a live policy update: the controller policy
   is hot-swapped from P3 to P3+ v2 at a fixed instant mid-run, under load,
   compared with an un-swapped P3 run on the same seed (counterfactual).
4. ``controller_ops.jsonl`` + ``controller_ops_summary.json`` - the real
   ``ControllerRuntime`` (the code the kopf operator wraps) against an in-memory
   actuator: steady state, a spot reclaim notice, an operator failover to
   on-demand via the override (runbook path) and its release.

Every run is logged with a UTC timestamp to ``run.log``; ``manifest.json`` records
the git commit, the Python version and the SHA-256 of each output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spothedge.config import load_config  # noqa: E402
from spothedge.controller.runtime import ControllerRuntime, Override  # noqa: E402
from spothedge.model.types import ClusterState, Pool  # noqa: E402
from spothedge.simulate.engine import Simulation  # noqa: E402
from spothedge.simulate.interruptions import InterruptionConfig  # noqa: E402
from spothedge.simulate.runner import build_policy, load_demand  # noqa: E402

REGIMES = {"low": (0.0, 50.0), "normal": (60.0, 80.0), "peak": (140.0, 1e9)}
POLICIES = {"p1": "P1 on-demand HPA+CA", "p3": "P3 hedged", "p3plus2": "P3+ v2 (exploratory)"}
# Published AWS c6i shape: 2 GiB of memory per vCPU (c6i.xlarge = 4 vCPU / 8 GiB).
GIB_PER_VCPU = 2.0
# Measured on the live kind data plane (experiments/results/t3_elasticity.json).
MEASURED_POD_RSS_MIB = 43.6
POD_CPU_VCPU = 0.5  # configs/base.yaml podCpuRequestMilli

LOG: list[str] = []


def log(message: str) -> None:
    line = f"{datetime.now(UTC).isoformat(timespec='milliseconds')} {message}"
    LOG.append(line)
    print(line, flush=True)


# --------------------------------------------------------------------------- sim


class NodeCounter:
    """Wraps ``CostLedger.accrue`` to record cost and node counts per tick."""

    def __init__(self, ledger) -> None:
        self.ledger = ledger
        self.original = ledger.accrue
        self.cost: list[float] = []
        self.od_nodes: list[int] = []
        self.spot_nodes: list[int] = []
        self.od_ready: list[int] = []
        self.spot_ready: list[int] = []
        self.node_vcpu: list[float] = []
        ledger.accrue = self.accrue  # type: ignore[method-assign]

    def accrue(self, nodes, t, dt):
        nodes = list(nodes)
        before = self.ledger.total_usd
        self.original(nodes, t, dt)
        self.cost.append(self.ledger.total_usd - before)
        od = spot = od_ready = spot_ready = 0
        vcpu = 0.0
        for node in nodes:
            if node.launched_at > t or (
                node.drain_complete_at is not None and node.drain_complete_at <= t
            ):
                continue
            vcpu += node.vcpu
            if node.pool is Pool.ON_DEMAND:
                od += 1
                od_ready += node.is_ready(t)
            else:
                spot += 1
                spot_ready += node.is_ready(t)
        self.od_nodes.append(od)
        self.spot_nodes.append(spot)
        self.od_ready.append(od_ready)
        self.spot_ready.append(spot_ready)
        self.node_vcpu.append(vcpu)


class SwitchingPolicy:
    """A policy update under load: ``before`` until ``switch_at`` seconds, then ``after``."""

    def __init__(self, before, after, switch_at: float) -> None:
        self.before, self.after, self.switch_at = before, after, switch_at
        self.switched_at: float | None = None

    @property
    def active(self):
        return self.after if self.switched_at is not None else self.before

    @property
    def name(self) -> str:
        return self.active.name

    def decide(self, ctx):
        if self.switched_at is None and ctx.now_seconds >= self.switch_at:
            self.switched_at = ctx.now_seconds
            log(
                f"policy update: {self.before.name} -> {self.after.name} "
                f"at t={ctx.now_seconds:.0f}s"
            )
        return self.active.decide(ctx)

    def __getattr__(self, item):  # state()/load_state() etc. go to the active policy
        return getattr(self.active, item)


def simulate(config, demand, policy, interruptions, seed):
    sim = Simulation(
        config=config,
        policy=policy,
        demand=demand,
        interruptions=interruptions,
        seed=seed,
        timeseries=True,
    )
    counter = NodeCounter(sim._ledger)
    result = sim.run()
    frame = sim.timeseries_frame()
    for column in ("cost", "od_nodes", "spot_nodes", "od_ready", "spot_ready", "node_vcpu"):
        frame[column] = getattr(counter, column)
    frame = frame.rename(columns={"cost": "cost_usd"})
    if abs(frame.cost_usd.sum() - result.cost_usd) > 1e-6:
        raise SystemExit("per-tick costs do not add up to the ledger total")
    return sim, result, frame


def regime_summary(frame, rps_per_vcpu: float, tick_s: float) -> dict:
    out = {}
    for name, (lo, hi) in REGIMES.items():
        part = frame[(frame.demand_vcpu >= lo) & (frame.demand_vcpu <= hi)]
        hours = len(part) * tick_s / 3600.0
        offered = part.demand_vcpu * rps_per_vcpu * tick_s
        served = offered * part.served_fraction
        ready = part.capacity_on_demand_vcpu + part.capacity_spot_vcpu
        pods = np.ceil(part.demand_vcpu / POD_CPU_VCPU)
        node_mem_gib = part.node_vcpu * GIB_PER_VCPU
        cost = float(part.cost_usd.sum())
        out[name] = {
            "minutes": int(len(part)),
            "share_of_month": len(part) / len(frame),
            "demand_band_vcpu": [lo, min(hi, 160.0)],
            "mean_demand_vcpu": float(part.demand_vcpu.mean()),
            "requests_offered": float(offered.sum()),
            "requests_processed": float(served.sum()),
            "throughput_rps_mean": float((served / tick_s).mean()),
            "throughput_rps_max": float((served / tick_s).max()),
            "cpu_utilisation_of_ready_pct": float((part.demand_vcpu / ready).mean() * 100.0),
            "memory_utilisation_derived_pct": float(
                (pods * MEASURED_POD_RSS_MIB / 1024.0 / node_mem_gib).mean() * 100.0
            ),
            "pods_mean": float(pods.mean()),
            "od_nodes_mean": float(part.od_nodes.mean()),
            "spot_nodes_mean": float(part.spot_nodes.mean()),
            "od_nodes_max": int(part.od_nodes.max()),
            "spot_nodes_max": int(part.spot_nodes.max()),
            "nodes_mean": float((part.od_nodes + part.spot_nodes).mean()),
            "on_demand_vcpu_mean": float(part.capacity_on_demand_vcpu.mean()),
            "spot_vcpu_mean": float(part.capacity_spot_vcpu.mean()),
            "spot_share_of_ready_capacity": float(part.capacity_spot_vcpu.sum() / ready.sum()),
            "p95_mean_ms": float(np.minimum(part.p95_ms, 1000.0).mean()),
            "p95_p95_ms": float(np.percentile(np.minimum(part.p95_ms, 1000.0), 95)),
            "availability": float(served.sum() / offered.sum()),
            "violation_minutes": int(part.violation.sum()),
            "cost_per_hour_usd": cost / hours,
            "cost_per_million_requests_usd": cost / float(served.sum()) * 1e6,
        }
    return out


def series_rows(frame, lo: float, hi: float) -> list[dict]:
    cols = [
        "t",
        "demand_vcpu",
        "capacity_on_demand_vcpu",
        "capacity_spot_vcpu",
        "capacity_pending_vcpu",
        "p95_ms",
        "served_fraction",
        "survival_slack_vcpu",
        "reclaims",
        "violation",
        "od_nodes",
        "spot_nodes",
        "od_ready",
        "spot_ready",
        "cost_usd",
    ]
    part = frame[(frame.t >= lo) & (frame.t <= hi)][cols]
    rows = []
    for record in part.to_dict(orient="records"):
        rows.append(
            {k: (round(float(v), 4) if isinstance(v, float) else int(v)) for k, v in record.items()}
        )
    return rows


def experiment_regimes(config, demand, seed: int) -> dict:
    rps = config.workload.requests_per_vcpu_second
    tick = float(config.policy.tick_seconds)
    payload = {
        "experiment": "workload & elasticity, low / normal / peak (T1 simulator, 30-day trace)",
        "setting": {
            "trace": config.workload.demand_csv,
            "discount": config.price.spot_discount,
            "on_demand_usd_per_vcpu_hour": config.price.on_demand_usd_per_vcpu_hour,
            "interruption_model": "independent (I1), 120 s notice",
            "seed": seed,
            "requests_per_vcpu_second": rps,
            "node_shape": "c6i.xlarge, 4 vCPU (3.7 allocatable), 8 GiB",
            "memory_note": (
                "memory utilisation is derived: pods x measured live pod RSS "
                f"({MEASURED_POD_RSS_MIB} MiB, kind) / billed node memory (2 GiB per vCPU)"
            ),
        },
        "policies": {},
    }
    for key, label in POLICIES.items():
        log(f"regimes: running {label} (30 days, 43,200 ticks)")
        _, result, frame = simulate(
            config,
            demand,
            build_policy(key, config),
            InterruptionConfig(
                model="independent",
                correlated_q=config.policy.loss_fraction_q,
                notice_seconds=config.policy.notice_seconds,
            ),
            seed,
        )
        payload["policies"][key] = {
            "label": label,
            "monthly_usd": result.cost_usd * 730.0 / 720.0,
            "cost_by_pool_30d_usd": result.cost_by_pool,
            "availability": result.availability,
            "violation_minutes": result.violation_seconds / 60.0,
            "interruptions": result.interruption_count,
            "node_launches": result.node_launches,
            "regimes": regime_summary(frame, rps, tick),
        }
        # Hourly profile of the first 3 days (for the scale-up / scale-down plot).
        hourly = frame[frame.t < 3 * 86400].copy()
        hourly["hour"] = (hourly.t // 3600).astype(int)
        grouped = hourly.groupby("hour").agg(
            demand_vcpu=("demand_vcpu", "mean"),
            od_vcpu=("capacity_on_demand_vcpu", "mean"),
            spot_vcpu=("capacity_spot_vcpu", "mean"),
            od_nodes=("od_nodes", "mean"),
            spot_nodes=("spot_nodes", "mean"),
            cost_usd=("cost_usd", "sum"),
        )
        payload["policies"][key]["hourly_first_72h"] = [
            {"hour": int(h), **{k: round(float(v), 3) for k, v in row.items()}}
            for h, row in grouped.iterrows()
        ]
        log(
            f"regimes: {label} ${result.cost_usd * 730 / 720:,.2f}/month, "
            f"availability {result.availability:.5f}, "
            f"violation {result.violation_seconds / 60:.0f} min"
        )
    return payload


def experiment_failover(config, demand, seed: int) -> dict:
    interruptions = InterruptionConfig(
        model="correlated", correlated_q=1.0 / 3.0, notice_seconds=config.policy.notice_seconds
    )
    log("failover: P3 under correlated reclaims (I2, q=1/3, 120 s notice)")
    sim, result, frame = simulate(config, demand, build_policy("p3", config), interruptions, seed)
    events = sorted(sim._events, key=lambda e: e.lost_vcpu, reverse=True)
    largest = events[0]
    log(
        f"failover: largest event at t={largest.started:.0f}s lost {largest.lost_vcpu:.1f} vCPU "
        f"({len(largest.node_ids)} nodes); "
        f"rescheduled +{(largest.rescheduled_at or math.nan) - largest.started:.0f}s, "
        f"recovered +{(largest.recovered_at or math.nan) - largest.started:.0f}s"
    )
    lo, hi = largest.started - 30 * 60, largest.started + 90 * 60
    log("failover: P2 fixed-ratio (un-hedged) on the same seed")
    _, result_p2, frame_p2 = simulate(
        config, demand, build_policy("p2", config), interruptions, seed
    )

    def stats(res):
        return {
            "monthly_usd": res.cost_usd * 730.0 / 720.0,
            "availability": res.availability,
            "violation_minutes": res.violation_seconds / 60.0,
            "interruptions": res.interruption_count,
            "recovery_seconds_median": float(np.median(res.recovery_seconds))
            if res.recovery_seconds
            else None,
            "recovery_seconds_p95": float(np.percentile(res.recovery_seconds, 95))
            if res.recovery_seconds
            else None,
            "reschedule_seconds_median": float(np.median(res.reschedule_seconds))
            if res.reschedule_seconds
            else None,
            "unrecovered_reclaims": res.unrecovered_reclaims,
        }

    return {
        "experiment": "spot interruption failover (T1 simulator, correlated reclaim I2)",
        "setting": {
            "interruption_model": (
                "correlated: with prob 0.02/h, q=1/3 of ready spot nodes reclaimed at once"
            ),
            "notice_seconds": config.policy.notice_seconds,
            "lead_time_seconds": config.policy.lead_time_seconds,
            "drain_seconds": config.policy.drain_seconds,
            "seed": seed,
        },
        "event": {
            "started_s": largest.started,
            "nodes_reclaimed": len(largest.node_ids),
            "lost_vcpu": largest.lost_vcpu,
            "ready_before_vcpu": largest.ready_before,
            "notice_deadline_s": largest.started + config.policy.notice_seconds,
            "rescheduled_at_s": largest.rescheduled_at,
            "recovered_at_s": largest.recovered_at,
            "reschedule_seconds": None
            if largest.rescheduled_at is None
            else largest.rescheduled_at - largest.started,
            "recovery_seconds": None
            if largest.recovered_at is None
            else largest.recovered_at - largest.started,
        },
        "p3": {"summary": stats(result), "window": series_rows(frame, lo, hi)},
        "p2": {"summary": stats(result_p2), "window": series_rows(frame_p2, lo, hi)},
    }


def experiment_policy_update(config, demand, seed: int, switch_day: float) -> dict:
    interruptions = InterruptionConfig(
        model="independent",
        correlated_q=config.policy.loss_fraction_q,
        notice_seconds=config.policy.notice_seconds,
    )
    switch_at = switch_day * 86400.0
    policy = SwitchingPolicy(build_policy("p3", config), build_policy("p3plus2", config), switch_at)
    log(f"policy update: P3 -> P3+ v2 scheduled at day {switch_day}")
    _, result, frame = simulate(config, demand, policy, interruptions, seed)
    log("policy update: counterfactual P3 run (no update), same seed")
    _, result_cf, frame_cf = simulate(
        config, demand, build_policy("p3", config), interruptions, seed
    )

    def window_stats(f, a, b):
        part = f[(f.t >= a) & (f.t < b)]
        hours = len(part) / 60.0
        return {
            "cost_per_hour_usd": float(part.cost_usd.sum() / hours),
            "violation_minutes": int(part.violation.sum()),
            "availability": float(
                (part.demand_vcpu * part.served_fraction).sum() / part.demand_vcpu.sum()
            ),
            "p95_mean_ms": float(part.p95_ms.mean()),
            "spot_share": float(
                part.capacity_spot_vcpu.sum()
                / (part.capacity_spot_vcpu.sum() + part.capacity_on_demand_vcpu.sum())
            ),
            "min_survival_slack_vcpu": float(part.survival_slack_vcpu.min()),
        }

    day = 86400.0
    return {
        "experiment": "live policy update under load (T1 simulator, controller policy hot-swap)",
        "setting": {
            "before": "P3 hedged",
            "after": "P3+ v2 (exploratory)",
            "switch_at_s": switch_at,
            "seed": seed,
        },
        "switched_at_s": policy.switched_at,
        "updated": {
            "before_24h": window_stats(frame, switch_at - day, switch_at),
            "after_24h": window_stats(frame, switch_at, switch_at + day),
            "rest_of_month": window_stats(frame, switch_at, frame.t.max() + 60),
            "window": series_rows(frame, switch_at - 6 * 3600, switch_at + 6 * 3600),
        },
        "counterfactual_p3": {
            "before_24h": window_stats(frame_cf, switch_at - day, switch_at),
            "after_24h": window_stats(frame_cf, switch_at, switch_at + day),
            "rest_of_month": window_stats(frame_cf, switch_at, frame_cf.t.max() + 60),
            "window": series_rows(frame_cf, switch_at - 6 * 3600, switch_at + 6 * 3600),
        },
        "month": {
            "updated_monthly_usd": result.cost_usd * 730.0 / 720.0,
            "counterfactual_monthly_usd": result_cf.cost_usd * 730.0 / 720.0,
            "updated_violation_minutes": result.violation_seconds / 60.0,
            "counterfactual_violation_minutes": result_cf.violation_seconds / 60.0,
        },
    }


# -------------------------------------------------------------------- controller


class InMemoryActuator:
    """Applies plans instantly and serves injected reclaim notices."""

    def __init__(self, catalogue) -> None:
        self.catalogue = catalogue
        self.nodes: dict = {}
        self.draining: list[str] = []
        self.notices: list[tuple[str, float, float]] = []

    def current(self) -> ClusterState:
        return ClusterState(nodes=dict(self.nodes), draining=tuple(self.draining))

    def ensure(self, plan, now_seconds):
        launched, drained = [], []
        for key in set(plan.nodes) | set(self.nodes):
            delta = plan.nodes.get(key, 0) - self.nodes.get(key, 0)
            pool, name = key
            if delta > 0:
                launched += [f"{pool.value}/{name}#{i}" for i in range(delta)]
            elif delta < 0:
                drained += [f"{pool.value}/{name}#{i}" for i in range(-delta)]
        self.nodes = {k: v for k, v in plan.nodes.items() if v}
        return {"launched": launched, "drained": drained}

    def drain(self, node_name, delete_after_seconds):
        self.draining.append(node_name)
        self.notices = [n for n in self.notices if n[0] != node_name]

    def reap(self, now_seconds):
        return []

    def pending_reclaims(self, now_seconds):
        return list(self.notices)


class StepSource:
    def __init__(self, value: float) -> None:
        self.value = value

    def demand(self, now_seconds):
        return self.value

    def prefill(self, now_seconds):
        return [self.value] * 1440


def experiment_controller(config, out_dir: Path) -> dict:
    log_path = out_dir / "controller_ops.jsonl"
    actuator = InMemoryActuator(config.catalogue())
    source = StepSource(70.0)
    t0 = time.time()
    runtime = ControllerRuntime(
        config=config,
        policy=build_policy("p3", config),
        actuator=actuator,
        source=source,
        log_path=log_path,
        started_at=t0,
    )
    timeline = []

    def summarise(record, phase):
        nodes = record["plan"]["nodes"]
        od = sum(v for k, v in nodes.items() if k.startswith("on-demand"))
        spot = sum(v for k, v in nodes.items() if not k.startswith("on-demand"))
        row = {
            "tick": record["tick"],
            "phase": phase,
            "now_s": round(record["inputs"]["nowSeconds"] - t0, 1),
            "demand_vcpu": record["inputs"]["demandVcpu"],
            "reclaim_deficit_vcpu": record["inputs"].get("reclaimDeficitVcpu", 0),
            "od_nodes": od,
            "spot_nodes": spot,
            "launched": len(record["action"]["launched"]),
            "drained": len(record["action"]["drained"]),
            "survival_slack": record["constraints"].get("survivalSlack"),
            "reason": record["reason"],
            "override": record["override"]["forceOnDemand"],
        }
        timeline.append(row)
        log(
            f"controller tick {row['tick']:2d} [{phase:<16}] demand {row['demand_vcpu']:5.1f} "
            f"OD {od:2d} spot {spot:2d} +{row['launched']}/-{row['drained']} {row['reason']}"
        )

    tick_s = 60.0
    now = t0
    phases = (
        [("steady", None)] * 4
        + [("reclaim-notice", "notice")]
        + [("reclaim-recovery", None)] * 3
        + [("demand-spike", "spike")]
        + [("spike-hold", None)] * 2
        + [("operator-failover", "override")]
        + [("failover-hold", None)] * 2
        + [("failover-release", "release")]
        + [("steady-after", None)] * 20
    )
    for phase, event in phases:
        now += tick_s
        if event == "notice":
            spot_keys = [k for k in actuator.nodes if k[0] is not Pool.ON_DEMAND]
            pool, name = spot_keys[0]
            alloc = actuator.catalogue[name].allocatable_vcpu
            count = max(1, round(actuator.nodes[(pool, name)] / 3))
            for i in range(count):
                actuator.notices.append((f"{pool.value}-{name}-{i}", alloc, now + 120.0))
            log(f"controller: injected 120 s reclaim notice on {count} node(s) of {pool.value}")
        elif event == "spike":
            source.value = 140.0
            log("controller: demand step 70 -> 140 vCPU (peak)")
        elif event == "override":
            runtime.override = Override(force_on_demand=True, reason="runbook: spot market unsafe")
            log("controller: operator override forceOnDemand=true (failover to on-demand)")
        elif event == "release":
            runtime.override = Override()
            source.value = 70.0
            log("controller: override released; demand back to 70 vCPU")
        summarise(runtime.tick(now), phase)

    return {
        "experiment": "controller runtime operations (ControllerRuntime + in-memory actuator)",
        "note": (
            "same runtime the kopf operator wraps; actuator applies plans instantly, "
            "so this shows decisions, not node boot time"
        ),
        "tick_seconds": tick_s,
        "timeline": timeline,
    }


# ----------------------------------------------------------------------- main


def git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default=str(ROOT / "configs/base.yaml"))
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--switch-day", type=float, default=14.5)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out) if args.out else ROOT / "evidence" / f"d3_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    log(
        f"d3 evidence run -> "
        f"{out_dir.relative_to(ROOT) if out_dir.is_relative_to(ROOT) else out_dir}"
    )
    log(f"git {git('rev-parse', 'HEAD')} ({git('describe', '--tags', '--always', '--dirty')})")

    config = load_config(Path(args.config))
    demand = load_demand(ROOT / config.workload.demand_csv)
    started = time.time()

    outputs = {
        "elasticity_regimes.json": experiment_regimes(config, demand, args.seed),
        "failover_timeline.json": experiment_failover(config, demand, args.seed),
        "policy_update_timeline.json": experiment_policy_update(
            config, demand, args.seed, args.switch_day
        ),
        "controller_ops_summary.json": experiment_controller(config, out_dir),
    }
    for name, payload in outputs.items():
        (out_dir / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        log(f"wrote {name}")
    log(f"done in {time.time() - started:.1f}s")
    (out_dir / "run.log").write_text("\n".join(LOG) + "\n", encoding="utf-8")

    files = sorted(p for p in out_dir.iterdir() if p.is_file() and p.name != "manifest.json")
    manifest = {
        "generated_utc": stamp,
        "git_commit": git("rev-parse", "HEAD"),
        "git_describe": git("describe", "--tags", "--always", "--dirty"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "command": "python scripts/d3_evidence.py " + " ".join(argv or sys.argv[1:]),
        "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
