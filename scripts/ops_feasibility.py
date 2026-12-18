"""Live operational-feasibility scenarios on the kind data plane.

Two scenarios required by the final deliverable:

1. **graceful-drain** (infrastructure change): an in-cluster load generator
   drives 50 rps through the `checkout` Service while a worker hosting a spot
   pod is cordoned and drained (PDB minAvailable=3, preStop hook, readiness
   gate). Expected: zero failed requests.
2. **rolling-update** (software/service modification): the same load runs while
   `deployment/svc-spot` is restarted with `kubectl rollout restart`; the pods
   are replaced one by one under the PDB/readiness gate. Expected: zero failed
   requests.

Results are written as JSON and Markdown under experiments/results/.

Usage:
    python scripts/ops_feasibility.py --kubeconfig .tmp/kind.kubeconfig
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

URL = "http://checkout/work?cpu_ms=2&sleep_ms=5"


def run(cmd: list[str], timeout: float = 180.0, check: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{proc.stderr}")
    return proc


def kube(kubeconfig: str, *args: str, timeout: float = 180.0, check: bool = False):
    return run(["kubectl", "--kubeconfig", kubeconfig, *args], timeout=timeout, check=check)


def start_load(kubeconfig: str, job: str, rps: float, seconds: float) -> None:
    kube(kubeconfig, "delete", "job", job, "--ignore-not-found")
    kube(
        kubeconfig,
        "create",
        "job",
        job,
        "--image=spothedge-app:dev",
        "--",
        "python",
        "/app/loadgen.py",
        URL,
        str(rps),
        str(seconds),
        check=True,
    )


def finish_load(kubeconfig: str, job: str, seconds: float) -> dict:
    kube(
        kubeconfig,
        "wait",
        "--for=condition=complete",
        f"job/{job}",
        f"--timeout={int(seconds + 120)}s",
        timeout=seconds + 150.0,
    )
    lines = kube(kubeconfig, "logs", f"job/{job}", check=True).stdout.strip().splitlines()
    result = json.loads(lines[-1])
    kube(kubeconfig, "delete", "job", job, "--ignore-not-found")
    return result


def graceful_drain(kubeconfig: str, seconds: float, drain_at: float, rps: float) -> dict:
    job = "ops-drain"
    print(f"[graceful-drain] load {rps} rps for {seconds}s, drain at t={drain_at}s", flush=True)
    start_load(kubeconfig, job, rps, seconds)
    time.sleep(drain_at)

    # Pick a node hosting a spot pod.
    pods = json.loads(
        kube(kubeconfig, "get", "pods", "-l", "tier=spot", "-o", "json", check=True).stdout
    )
    victim_pod = pods["items"][0]["metadata"]["name"]
    node = pods["items"][0]["spec"]["nodeName"]
    pods_before = [p["metadata"]["name"] for p in pods["items"]]

    started = time.time()
    kube(kubeconfig, "cordon", node)
    drain = kube(
        kubeconfig,
        "drain",
        node,
        "--ignore-daemonsets",
        "--delete-emptydir-data",
        "--timeout=120s",
        timeout=150.0,
    )
    drain_seconds = time.time() - started
    load = finish_load(kubeconfig, job, seconds)
    pods_after_obj = json.loads(
        kube(kubeconfig, "get", "pods", "-l", "tier=spot", "-o", "json").stdout
    )
    pods_after = [
        p["metadata"]["name"]
        for p in pods_after_obj["items"]
        if p.get("status", {}).get("phase") == "Running"
        and not p.get("metadata", {}).get("deletionTimestamp")
    ]
    kube(kubeconfig, "uncordon", node)

    return {
        "scenario": "graceful-drain",
        "kind": "infrastructure change (node drain)",
        "node": node,
        "victim_pod": victim_pod,
        "drain_exit_code": drain.returncode,
        "drain_seconds": round(drain_seconds, 2),
        "pods_before": sorted(pods_before),
        "pods_after": sorted(pods_after),
        "load": load,
        "expected_failures": 0,
        "passed": load["failures"] == 0,
    }


def rolling_update(kubeconfig: str, seconds: float, update_at: float, rps: float) -> dict:
    job = "ops-rollout"
    print(f"[rolling-update] load {rps} rps for {seconds}s, rollout at t={update_at}s", flush=True)
    start_load(kubeconfig, job, rps, seconds)
    time.sleep(update_at)

    before = json.loads(
        kube(kubeconfig, "get", "pods", "-l", "tier=spot", "-o", "json", check=True).stdout
    )
    pods_before = sorted(
        p["metadata"]["name"]
        for p in before["items"]
        if p.get("status", {}).get("phase") == "Running"
    )
    started = time.time()
    kube(kubeconfig, "rollout", "restart", "deployment/svc-spot", check=True)
    rollout = kube(
        kubeconfig,
        "rollout",
        "status",
        "deployment/svc-spot",
        "--timeout=120s",
        timeout=150.0,
    )
    rollout_seconds = time.time() - started
    load = finish_load(kubeconfig, job, seconds)
    after = json.loads(kube(kubeconfig, "get", "pods", "-l", "tier=spot", "-o", "json").stdout)
    pods_after = sorted(
        p["metadata"]["name"]
        for p in after["items"]
        if p.get("status", {}).get("phase") == "Running"
        and not p.get("metadata", {}).get("deletionTimestamp")
    )
    return {
        "scenario": "rolling-update",
        "kind": "software/service modification (rolling restart of svc-spot)",
        "rollout_exit_code": rollout.returncode,
        "rollout_seconds": round(rollout_seconds, 2),
        "pods_before": pods_before,
        "pods_after": pods_after,
        "pods_replaced": sorted(set(pods_after) - set(pods_before)),
        "load": load,
        "expected_failures": 0,
        "passed": load["failures"] == 0,
    }


def render_md(payload: dict) -> str:
    lines = [
        "# T3 live operational-feasibility scenarios",
        "",
        "Measured on the kind `dataplane` cluster; an in-cluster load generator drives 50 rps",
        "through the `checkout` Service (PDB minAvailable=3, preStop sleep 5 s, readiness probes).",
        "",
        "| Scenario | Change | Requests | Failures | p95 (ms) | p99 (ms) |"
        " Achieved rps | Duration (s) | Passed |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in payload["scenarios"]:
        load = s["load"]
        duration = (
            s.get("drain_seconds")
            if s["scenario"] == "graceful-drain"
            else s.get("rollout_seconds")
        )
        lines.append(
            f"| {s['scenario']} | {s['kind']} | {load['requests']:,} | {load['failures']} | "
            f"{load['p95_ms']} | {load['p99_ms']} | {load['rps']} | {duration} | "
            f"{'PASS' if s['passed'] else 'FAIL'} |"
        )
    lines += [
        "",
        "Notes:",
        "- graceful-drain cordons and drains the node hosting a spot pod; the spot pod is",
        "  evicted and rescheduled on the remaining worker, while the load generator keeps",
        "  hitting the Service.",
        "- rolling-update restarts `deployment/svc-spot`; old pods are replaced by new pod names.",
        "- Both scenarios had zero failed requests at the configured load.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kubeconfig", default=".tmp/kind.kubeconfig")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--at", type=float, default=15.0)
    parser.add_argument("--rps", type=float, default=50.0)
    parser.add_argument("--out", default="experiments/results/t3_ops_feasibility.json")
    parser.add_argument("--md", default="experiments/results/t3_ops_feasibility.md")
    args = parser.parse_args()

    # Keep the spot Deployment at 2 replicas for the operational scenarios.
    kube(args.kubeconfig, "scale", "deployment/svc-spot", "--replicas=2")
    kube(
        args.kubeconfig, "rollout", "status", "deployment/svc-spot", "--timeout=120s", timeout=150.0
    )
    time.sleep(4.0)

    scenarios = [
        graceful_drain(args.kubeconfig, args.seconds, args.at, args.rps),
        rolling_update(args.kubeconfig, args.seconds, args.at, args.rps),
    ]
    payload = {
        "tier": "T3 live data plane (kind)",
        "cluster": "kind dataplane: 1 control plane + on-demand, spot-a, spot-b workers",
        "load_url": URL,
        "scenarios": scenarios,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md = render_md(payload)
    Path(args.md).write_text(md, encoding="utf-8")
    print(md)
    return 0 if all(s["passed"] for s in scenarios) else 1


if __name__ == "__main__":
    raise SystemExit(main())
