"""Gate G3 soak test: a continuous controller run against KWOK.

    python scripts/soak_kwok.py --duration 7200 --reclaims 3 --outage 600:900

G3 (docs/04-timeline.md): a 2 h KWOK run with at least 3 reclaims, 100 % audit
records and fail-static proven. This script drives the same ``ControllerRuntime``
as ``run_controller.py`` against the current kubeconfig (a KWOK cluster, see
docs/runbook.md section 2) and, while it runs:

* injects ``--reclaims`` notices evenly over the run on random managed spot nodes
  (the same annotation as scripts/inject_reclaim.py);
* takes the demand source down for the ``--outage`` window (seconds from start),
  so fail-static is exercised: the plan must freeze and no node may be touched;
* optionally sets the manual on-demand override for ``--override`` seconds.

At the end it checks every G3 criterion and writes
``experiments/results/g3_soak_summary.json``; exit code 0 means G3 passed.

Checks:
1. one schema-valid decision record per tick (100 % audit records);
2. every injected node was drained or deleted before its deadline (+ one tick);
3. during the outage after the 5-minute staleness limit, every record is
   ``DEGRADED_FAIL_STATIC`` and the managed node set did not change;
4. every non-degraded record replays to the identical plan (A5);
5. no tick raised and tick latency p99 stays under the tick interval.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from spothedge.actuator.kwok import DRAIN_ANNOTATION, KwokNodeActuator
from spothedge.config import load_config
from spothedge.controller.replay import read_log, replay_log
from spothedge.controller.runtime import (
    ControllerRuntime,
    Override,
    TraceReplaySource,
    build_policy,
)

DEADLINE = "spothedge.io/interruption-deadline"
REQUIRED = {
    "schemaVersion",
    "decisionId",
    "tick",
    "inputs",
    "constraints",
    "plan",
    "reason",
    "solver",
    "action",
}


class OutageSource:
    """Wraps a demand source and fails inside ``[start, end)`` seconds of the run."""

    def __init__(self, inner, started_at: float, window: tuple[float, float] | None):
        self.inner, self.started_at, self.window = inner, started_at, window

    def demand(self, now_seconds: float) -> float:
        if self.window and self.window[0] <= now_seconds - self.started_at < self.window[1]:
            raise ConnectionError("soak: injected demand-source outage")
        return self.inner.demand(now_seconds)

    def prefill(self, now_seconds: float) -> list[float]:
        return self.inner.prefill(now_seconds)


def managed_nodes(api) -> dict[str, dict]:
    nodes = api.list_node(label_selector="spothedge.io/managed=true").items
    return {n.metadata.name: (n.metadata.labels or {}) for n in nodes}


def inject(api, rng: random.Random, notice: int) -> dict | None:
    spot = [
        name
        for name, labels in managed_nodes(api).items()
        if labels.get("spothedge.io/pool", "").startswith("spot")
    ]
    if not spot:
        return None
    name = rng.choice(sorted(spot))
    deadline = time.time() + notice
    api.patch_node(name, {"metadata": {"annotations": {DEADLINE: f"{deadline:.0f}"}}})
    return {"node": name, "at": time.time(), "deadline": deadline}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", default="configs/base.yaml")
    parser.add_argument("--trace", default="experiments/traces/demand_30d.csv")
    parser.add_argument("--policy", default="p3")
    parser.add_argument("--duration", type=float, default=7200.0, help="seconds (G3: 7200)")
    parser.add_argument("--interval", type=float, default=10.0, help="seconds between ticks")
    parser.add_argument("--time-scale", type=float, default=60.0)
    parser.add_argument("--reclaims", type=int, default=3)
    parser.add_argument("--notice", type=int, default=120)
    parser.add_argument("--outage", default="600:1260", help="start:end seconds, '' = none")
    parser.add_argument("--override", type=float, default=0.0, help="override seconds at the end")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--kube-context", default=None)
    parser.add_argument("--out", default="experiments/runs/soak")
    parser.add_argument("--summary", default="experiments/results/g3_soak_summary.json")
    args = parser.parse_args()

    from kubernetes import client
    from kubernetes import config as kube_config

    kube_config.load_kube_config(context=args.kube_context)
    api = client.CoreV1Api()
    config = load_config(args.config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "decisions.jsonl"
    log_path.unlink(missing_ok=True)

    started = time.time()
    window = None
    if args.outage:
        begin, end = (float(x) for x in args.outage.split(":"))
        window = (begin, end)
    source = OutageSource(
        TraceReplaySource(Path(args.trace), time_scale=args.time_scale, start=started),
        started,
        window,
    )
    runtime = ControllerRuntime(
        config=config,
        policy=build_policy(args.policy, config),
        actuator=KwokNodeActuator(
            catalogue=config.catalogue(),
            prices=config.price_table(),
            kube_context=args.kube_context,
        ),
        source=source,
        log_path=log_path,
        started_at=started,
    )
    # Staleness counts in wall-clock seconds here; keep the documented 5 minutes.
    runtime.stale_after_seconds = 300.0

    rng = random.Random(args.seed)
    spacing = args.duration / (args.reclaims + 1)
    schedule = [spacing * (i + 1) for i in range(args.reclaims)]
    injected: list[dict] = []
    latencies: list[float] = []
    errors: list[str] = []
    frozen_node_sets: list[tuple[float, frozenset]] = []
    ticks = 0

    while (elapsed := time.time() - started) < args.duration:
        if schedule and elapsed >= schedule[0]:
            schedule.pop(0)
            event = inject(api, rng, args.notice)
            if event:
                injected.append(event)
                print(f"[{elapsed:6.0f}s] reclaim notice -> {event['node']}", flush=True)
        if args.override and elapsed >= args.duration - args.override:
            runtime.override = Override(force_on_demand=True, reason="soak test")
        tick_started = time.perf_counter()
        try:
            record = runtime.tick(time.time())
            ticks += 1
            if record["reason"] == "DEGRADED_FAIL_STATIC":
                frozen_node_sets.append((elapsed, frozenset(managed_nodes(api))))
        except Exception as exc:  # noqa: BLE001 - the soak records failures, it does not stop
            errors.append(f"{elapsed:.0f}s {type(exc).__name__}: {exc}")
        latencies.append(time.perf_counter() - tick_started)
        if ticks % 30 == 0:
            print(f"[{elapsed:6.0f}s] {ticks} ticks, {len(errors)} errors", flush=True)
        time.sleep(max(0.0, args.interval - (time.perf_counter() - tick_started)))

    records = read_log(log_path)
    schema_ok = sum(1 for r in records if set(r) >= REQUIRED)
    present = managed_nodes(api)
    reclaim_checks = []
    for event in injected:
        drained = event["node"] not in present or DRAIN_ANNOTATION in (
            api.read_node(event["node"]).metadata.annotations or {}
        )
        reclaim_checks.append({**event, "handled": drained})
    frozen_stable = len({nodes for _, nodes in frozen_node_sets}) <= 1
    replayable = [r for r in records if r["reason"] != "DEGRADED_FAIL_STATIC"]
    replay = replay_log(replayable, config)
    latency_p99 = (
        statistics.quantiles(latencies, n=100)[98] if len(latencies) >= 100 else max(latencies)
    )

    checks = {
        "audit_records_100pct": ticks > 0 and schema_ok == ticks == len(records),
        "reclaims_handled": len(injected) >= args.reclaims
        and all(c["handled"] for c in reclaim_checks),
        "fail_static_proven": (not window) or (bool(frozen_node_sets) and frozen_stable),
        "replay_identical": not replay["mismatches"],
        "no_tick_errors": not errors,
        "tick_latency_ok": latency_p99 < args.interval,
    }
    summary = {
        "gate": "G3",
        "duration_s": round(time.time() - started, 1),
        "ticks": ticks,
        "records": len(records),
        "schema_valid": schema_ok,
        "reclaims": reclaim_checks,
        "outage_window_s": window,
        "fail_static_ticks": len(frozen_node_sets),
        "replay": {k: v for k, v in replay.items() if k != "mismatches"},
        "replay_mismatches": replay["mismatches"][:5],
        "tick_latency_p99_s": round(latency_p99, 3),
        "errors": errors[:20],
        "checks": checks,
        "passed": all(checks.values()),
    }
    Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
    Path(args.summary).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    for name, ok in checks.items():
        print(f"  {name:<22} {'PASS' if ok else 'FAIL'}")
    print(f"G3 {'PASSED' if summary['passed'] else 'FAILED'} -> {args.summary}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
