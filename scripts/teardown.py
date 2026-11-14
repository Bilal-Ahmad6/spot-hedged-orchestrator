"""Local teardown and final spend report (objective 5, acceptance criterion A8).

Implements the proposal's exit workflow (Assignment 1, section 5.2):

1. **stop new requests** - delete load-generator pods/jobs;
2. **export** experiment and configuration data - cluster objects, recorded
   results and configs, each file hashed in a manifest. This runs *before* the
   drain so the snapshot shows the serving state;
3. **drain replicas** - scale the checkout Deployments to zero, which honours
   the preStop hook and termination grace period (no forced kills);
4. **delete cluster resources** - ``kind delete cluster`` / ``kwokctl delete
   cluster`` for each cluster named with ``--cluster``;
5. **final spend report** - ``experiments/results/spend_report.{json,md}``.

Safety: steps 1, 3 and 4 change or destroy state, so they run only with
``--yes``; without it they are printed as a plan. Only clusters passed
explicitly with ``--cluster`` are ever deleted. The spend report (step 5) is
read-only and is always written.

Usage:
    python scripts/teardown.py                                   # plan + spend report
    python scripts/teardown.py --cluster kind:dataplane --yes    # full teardown
    python scripts/teardown.py --cloud-spend-usd 12.40 --cloud-note "T4, 2x2h, AWS bill"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from spothedge.config import load_config
from spothedge.lifecycle import (
    modelled_cluster_spend,
    parse_kubectl_nodes,
    render_spend_markdown,
    simulated_spend,
    spend_report,
)

DEPLOYMENTS = ("svc-od", "svc-spot")
LOADGEN_PODS = ("abrupt-loadgen",)
EXPORT_KINDS = "nodes,deployments,services,poddisruptionbudgets,pods"


def run(command: list[str], execute: bool, label: str) -> subprocess.CompletedProcess | None:
    """Run a mutating command only when ``execute``; otherwise print it as a plan."""

    if not execute:
        print(f"  [plan] {label}: {' '.join(command)}")
        return None
    print(f"  [run]  {label}: {' '.join(command)}")
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"         ! {result.stderr.strip()[:300]}")
    return result


def read(command: list[str]) -> str | None:
    """Run a read-only command; ``None`` if the tool or cluster is unavailable."""

    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def export(export_dir: Path, kubectl: list[str]) -> dict:
    """Snapshot cluster objects and copy recorded results/configs, with hashes."""

    export_dir.mkdir(parents=True, exist_ok=True)
    snapshot = read([*kubectl, "get", EXPORT_KINDS, "-A", "-o", "json"])
    if snapshot is not None:
        (export_dir / "cluster_objects.json").write_text(snapshot, encoding="utf-8")
    crs = read([*kubectl, "get", "hedgedservices", "-A", "-o", "json"])
    if crs is not None:
        (export_dir / "hedgedservices.json").write_text(crs, encoding="utf-8")
    for source in ("configs", "experiments/configs", "experiments/results"):
        if Path(source).exists():
            shutil.copytree(source, export_dir / source.replace("/", "__"), dirs_exist_ok=True)
    manifest = {
        str(path.relative_to(export_dir)).replace("\\", "/"): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(export_dir.rglob("*"))
        if path.is_file()
    }
    (export_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {
        "dir": str(export_dir),
        "files": len(manifest),
        "cluster_snapshot": snapshot is not None,
    }


def delete_command(cluster: str) -> list[str]:
    tool, _, name = cluster.partition(":")
    if tool not in {"kind", "kwok"} or not name:
        raise SystemExit(f"--cluster must be kind:<name> or kwok:<name>, got {cluster!r}")
    binary = "kind" if tool == "kind" else "kwokctl"
    return [binary, "delete", "cluster", "--name", name]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cluster", action="append", default=[], help="kind:<name> | kwok:<name>")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--config", default="configs/base.yaml")
    parser.add_argument("--export-dir", default=None)
    parser.add_argument("--cloud-spend-usd", type=float, default=0.0)
    parser.add_argument("--cloud-note", default="no live-cloud run (laptop tiers only)")
    parser.add_argument("--out", default="experiments/results/spend_report")
    parser.add_argument("--yes", action="store_true", help="actually change/delete resources")
    args = parser.parse_args()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    kubectl = ["kubectl", *(["--kubeconfig", args.kubeconfig] if args.kubeconfig else [])]
    for cluster in args.cluster:
        delete_command(cluster)  # validate early, before anything runs
    mode = "EXECUTE" if args.yes else "PLAN ONLY (pass --yes to execute)"
    print(f"teardown {stamp} - {mode}")

    print("1. stop new requests")
    for pod in LOADGEN_PODS:
        run([*kubectl, "delete", "pod", pod, "--ignore-not-found"], args.yes, "load generator")

    print("2. export experiment and configuration data")
    export_dir = Path(args.export_dir or f"experiments/exports/{stamp}")
    exported = export(export_dir, kubectl) if args.yes else None
    if exported:
        print(f"  exported {exported['files']} files -> {exported['dir']}")
    else:
        print(f"  [plan] export cluster objects, configs and results -> {export_dir}")

    # Read node lifetimes now: after deletion there is nothing left to price.
    nodes_json = read([*kubectl, "get", "nodes", "-o", "json"])

    print("3. drain replicas (graceful: preStop hook + grace period)")
    for deployment in DEPLOYMENTS:
        run([*kubectl, "scale", f"deployment/{deployment}", "--replicas=0"], args.yes, "scale")
        run(
            [*kubectl, "rollout", "status", f"deployment/{deployment}", "--timeout=120s"],
            args.yes,
            "wait",
        )

    print("4. delete cluster resources")
    if not args.cluster:
        print("  nothing to delete (no --cluster given)")
    for cluster in args.cluster:
        run(delete_command(cluster), args.yes, f"delete {cluster}")

    print("5. final spend report")
    prices = load_config(args.config).price_table()
    cluster_spend = None
    if nodes_json:
        nodes = parse_kubectl_nodes(nodes_json)
        cluster_spend = modelled_cluster_spend(nodes, datetime.now(UTC), prices)
    else:
        print("  no reachable cluster: modelled cluster spend omitted")
    report = spend_report(
        cluster_spend,
        simulated_spend(Path("experiments/results")),
        cloud_spend_usd=args.cloud_spend_usd,
        cloud_note=args.cloud_note,
    )
    if exported:
        report["export"] = exported
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(render_spend_markdown(report), encoding="utf-8")
    print(f"  actual spend ${report['actual_spend_usd']['total']:.2f} -> {out}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
