"""Cross-check the project's cost model against OpenCost (T3 cost instrument).

Prices every node of the live cluster with the project price table for the
query window (the "ledger" side), asks OpenCost's ``/assets`` endpoint what the
same nodes cost, and compares per pool with ``spothedge.metrics.cross_check_ledger``.

For the two sides to be comparable OpenCost must use the same prices: configure
its custom pricing with CPU = 0.04 USD/vCPU-hour, spot CPU = 0.04 x (1 - discount)
and RAM = 0 (our ledger prices vCPU only). Any remaining gap is then a
disagreement about *node-hours*, which is exactly what the check is for.

Usage (OpenCost port-forwarded to 9003):
    python scripts/opencost_crosscheck.py --opencost http://localhost:9003 --window 1h
Offline, against a saved response:
    python scripts/opencost_crosscheck.py --assets-file assets.json --nodes-file nodes.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

from spothedge.config import load_config
from spothedge.lifecycle import NodeLifetime, modelled_cluster_spend, parse_kubectl_nodes
from spothedge.metrics import cross_check_ledger

WINDOW_UNITS = {"m": "minutes", "h": "hours", "d": "days"}


def parse_window(window: str) -> timedelta:
    value, unit = window[:-1], window[-1]
    if unit not in WINDOW_UNITS:
        raise SystemExit(f"window must end in m, h or d: {window!r}")
    return timedelta(**{WINDOW_UNITS[unit]: float(value)})


def ledger_by_pool(nodes: list[NodeLifetime], window: timedelta, config_path: str) -> dict:
    """Price each node from max(created, now - window) to now."""

    now = datetime.now(UTC)
    start = now - window
    clipped = [NodeLifetime(n.name, n.pool, n.vcpu, max(n.created, start)) for n in nodes]
    spend = modelled_cluster_spend(clipped, now, load_config(config_path).price_table())
    return {pool: entry["usd"] for pool, entry in spend["by_pool"].items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--opencost", default=None, help="OpenCost base URL")
    parser.add_argument("--assets-file", default=None, help="saved /assets JSON")
    parser.add_argument("--nodes-file", default=None, help="saved `kubectl get nodes -o json`")
    parser.add_argument("--window", default="1h")
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--config", default="configs/base.yaml")
    parser.add_argument("--out", default="experiments/results/opencost_crosscheck.json")
    args = parser.parse_args()

    if args.assets_file:
        assets = json.loads(Path(args.assets_file).read_text(encoding="utf-8"))
    elif args.opencost:
        query = urllib.parse.urlencode({"window": args.window, "accumulate": "true"})
        with urllib.request.urlopen(f"{args.opencost.rstrip('/')}/assets?{query}") as response:
            assets = json.loads(response.read().decode("utf-8"))
    else:
        raise SystemExit("give --opencost URL or --assets-file")

    if args.nodes_file:
        nodes_json = Path(args.nodes_file).read_text(encoding="utf-8")
    else:
        nodes_json = subprocess.run(
            ["kubectl", "get", "nodes", "-o", "json"], capture_output=True, text=True, check=True
        ).stdout
    nodes = parse_kubectl_nodes(nodes_json)
    node_pools = {node.name: node.pool for node in nodes}

    check = cross_check_ledger(
        ledger_by_pool(nodes, parse_window(args.window), args.config),
        assets,
        node_pools=node_pools,
        tolerance=args.tolerance,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"window": args.window, **check.to_dict()}, indent=2), encoding="utf-8"
    )
    for pool, error in check.relative_error.items():
        shown = "n/a" if error is None else f"{error * 100:+.1f} %"
        print(
            f"  {pool:<14} ledger ${check.ledger.get(pool, 0):8.4f}  "
            f"opencost ${check.opencost.get(pool, 0):8.4f}  {shown}"
        )
    print(
        f"cross-check {'OK' if check.ok else 'MISMATCH'} (tolerance {args.tolerance:.0%}) -> {out}"
    )
    return 0 if check.ok else 1


if __name__ == "__main__":
    sys.exit(main())
