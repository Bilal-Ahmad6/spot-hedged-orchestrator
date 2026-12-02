"""Run the controller loop without kopf.

Used for the T2 demo and for local experiments: it drives the exact same
``ControllerRuntime`` that the kopf operator wraps, against whatever kubeconfig is
current. The kopf path is the deployment path; this is the "run it now" path.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from spothedge.actuator.kwok import KwokNodeActuator
from spothedge.config import load_config
from spothedge.controller.runtime import (
    ControllerRuntime,
    Override,
    TraceReplaySource,
    build_policy,
)


def read_override(path: Path | None, forced: bool, reason: str) -> Override:
    """The flag wins; otherwise an override file containing JSON
    ``{"forceOnDemand": true, "reason": "..."}`` is re-read every tick, so an
    operator can fail over without restarting the loop (docs/runbook.md)."""

    if forced:
        return Override(force_on_demand=True, reason=reason or "--force-on-demand")
    if path is None or not path.exists():
        return Override()
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError:
        return Override()
    return Override(
        force_on_demand=bool(data.get("forceOnDemand", False)),
        reason=str(data.get("reason", "")),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/base.yaml")
    parser.add_argument("--trace", default="experiments/traces/demand_30d.csv")
    parser.add_argument("--policy", default="p3")
    parser.add_argument("--time-scale", type=float, default=60.0)
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument("--ticks", type=int, default=0, help="0 = run forever")
    parser.add_argument("--log", default="experiments/runs/controller/decisions.jsonl")
    parser.add_argument("--kube-context", default=None)
    parser.add_argument(
        "--force-on-demand", action="store_true", help="manual override: all on-demand"
    )
    parser.add_argument("--override-reason", default="")
    parser.add_argument(
        "--metrics-port", type=int, default=0, help="serve Prometheus /metrics (0 = off)"
    )
    parser.add_argument(
        "--override-file",
        default="experiments/runs/controller/override.json",
        help="JSON {forceOnDemand, reason}, re-read every tick",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    actuator = KwokNodeActuator(
        catalogue=config.catalogue(),
        prices=config.price_table(),
        kube_context=args.kube_context,
    )
    runtime = ControllerRuntime(
        config=config,
        policy=build_policy(args.policy, config),
        actuator=actuator,
        source=TraceReplaySource(Path(args.trace), time_scale=args.time_scale),
        log_path=Path(args.log),
    )

    ticks = 0
    if args.metrics_port:
        from spothedge.metrics.exporter import DecisionExporter

        runtime.exporter = DecisionExporter()
        runtime.exporter.serve(args.metrics_port)
        print(f"metrics on :{args.metrics_port}/metrics", flush=True)
    override_path = Path(args.override_file) if args.override_file else None
    while True:
        runtime.override = read_override(override_path, args.force_on_demand, args.override_reason)
        record = runtime.tick(time.time())
        capacity = sum(record["inputs"]["capacityByPool"].values())
        print(
            f"tick {record['tick']:4d} | demand {record['inputs']['demandVcpu']:6.1f} "
            f"| capacity {capacity:6.1f} | nodes {sum(record['plan']['nodes'].values()):3d} "
            f"| launched {len(record['action']['launched']):2d} "
            f"| drained {len(record['action']['drained']):2d} "
            f"| slack {record['constraints'].get('survivalSlack', 0):6.1f} "
            f"| {record['reason']}",
            flush=True,
        )
        ticks += 1
        if args.ticks and ticks >= args.ticks:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
