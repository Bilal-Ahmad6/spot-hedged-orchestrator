"""Abrupt-loss test with per-pod pinning (H4 / A4, the 0 s-notice case).

Closes the M4 follow-up recorded on 2026-11-13: through the Service, the killed
pod held too few connections for any loss to be observed. Here the load
generator runs **inside the cluster**, on the on-demand node, and pins each
worker to one pod IP from the headless Service. A spot pod is then force-deleted
(SIGKILL, no grace period) mid-run, and failures are split into in-flight loss
(started before the kill) and stale-endpoint errors (sent after it) by
``spothedge.dataplane.split_abrupt_loss``. The in-flight loss is compared with
Little's law, ``L = lambda_pod x W``.

Prerequisites: the kind cluster from deploy/kind/cluster.yaml, the
spothedge-app:dev image loaded, and deploy/kind/app.yaml applied.

Usage:
    python scripts/abrupt_loss_test.py --rps 200 --seconds 60 --kill-at 25 \
        --cpu-ms 2 --sleep-ms 150
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from spothedge.dataplane import split_abrupt_loss

KUBECONFIG: str | None = None
LOADGEN_POD = "abrupt-loadgen"


def kubectl(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    command = ["kubectl"]
    if KUBECONFIG:
        command += ["--kubeconfig", KUBECONFIG]
    result = subprocess.run([*command, *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise SystemExit(f"kubectl {' '.join(args)} failed: {result.stderr.strip()}")
    return result


def pick_victim(tier: str) -> dict:
    """One running pod of the given tier: name, IP and node."""

    pods = json.loads(
        kubectl("get", "pods", "-l", f"app=checkout,tier={tier}", "-o", "json", check=True).stdout
    )["items"]
    running = [
        p for p in pods if p["status"].get("phase") == "Running" and p["status"].get("podIP")
    ]
    if not running:
        raise SystemExit(f"no running checkout pods with tier={tier}")
    pod = running[0]
    return {
        "name": pod["metadata"]["name"],
        "ip": pod["status"]["podIP"],
        "node": pod["spec"]["nodeName"],
    }


def start_loadgen(args: argparse.Namespace) -> None:
    kubectl("delete", "pod", LOADGEN_POD, "--ignore-not-found", "--wait=true")
    url = f"http://checkout-headless/work?cpu_ms={args.cpu_ms}&sleep_ms={args.sleep_ms}"
    overrides = {
        "spec": {
            "nodeSelector": {"spothedge.io/pool": "on-demand"},  # never on the victim's node
        }
    }
    kubectl(
        "run",
        LOADGEN_POD,
        "--image=spothedge-app:dev",
        "--image-pull-policy=IfNotPresent",
        "--restart=Never",
        "--env=PIN_HOST=checkout-headless",
        f"--env=WORKERS={args.workers}",
        f"--overrides={json.dumps(overrides)}",
        "--command",
        "--",
        "python",
        "/app/loadgen.py",
        url,
        str(args.rps),
        str(args.seconds),
        check=True,
    )
    kubectl("wait", "--for=condition=Ready", f"pod/{LOADGEN_POD}", "--timeout=60s", check=True)


def wait_for_result(timeout: float) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        phase = kubectl("get", "pod", LOADGEN_POD, "-o", "jsonpath={.status.phase}").stdout
        if phase in {"Succeeded", "Failed"}:
            break
        time.sleep(2)
    logs = kubectl("logs", LOADGEN_POD, check=True).stdout.strip().splitlines()
    return json.loads(logs[-1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rps", type=float, default=200.0)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--kill-at", type=float, default=25.0, help="seconds after load starts")
    parser.add_argument("--workers", type=int, default=40)
    parser.add_argument("--cpu-ms", type=int, default=2)
    parser.add_argument(
        "--sleep-ms", type=int, default=150, help="longer requests => more in flight"
    )
    parser.add_argument("--tier", default="spot")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--out", default="experiments/results/raw/drain_abrupt_pinned.json")
    args = parser.parse_args()

    global KUBECONFIG
    KUBECONFIG = args.kubeconfig

    victim = pick_victim(args.tier)
    print(f"victim {victim['name']} ({victim['ip']}) on {victim['node']}")
    start_loadgen(args)
    time.sleep(args.kill_at)
    kill_time = time.time()
    kubectl("delete", "pod", victim["name"], "--grace-period=0", "--force")
    print(f"killed at t={args.kill_at:.0f}s; waiting for the load generator")

    result = wait_for_result(timeout=args.seconds + 120)
    victim_stats = result["per_target"].get(victim["ip"], {"requests": 0})
    # Rate the victim carried before the kill, and the mean latency seen overall.
    rate_per_victim = victim_stats["requests"] / max(args.kill_at, 1e-9)
    mean_latency_s = (result.get("mean_ms") or 0.0) / 1000.0
    split = split_abrupt_loss(
        result["failure_records"],
        kill_time=kill_time,
        victim_targets=[victim["ip"]],
        rate_per_victim=rate_per_victim,
        mean_latency_seconds=mean_latency_s,
        grace_seconds=0.5,
    )

    summary = {
        "test": "abrupt pod kill with per-pod pinning (0 s notice)",
        "victim": victim,
        "load": {
            k: result[k]
            for k in ("mode", "requests", "failures", "rps", "p95_ms", "mean_ms", "workers")
        },
        "settings": vars(args),
        "per_target": result["per_target"],
        "analysis": split.to_dict(),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    kubectl("delete", "pod", LOADGEN_POD, "--ignore-not-found", "--wait=false")

    analysis = split.to_dict()
    print(
        f"in-flight lost {analysis['in_flight_lost']} "
        f"(Little's law predicts {analysis['predicted_in_flight_littles_law']:.1f}); "
        f"stale-endpoint errors {analysis['stale_endpoint_errors']} (reported, not loss); "
        f"-> {out}"
    )
    # H4 expects non-zero loss with 0 s notice; zero means the harness missed it.
    return 0 if analysis["in_flight_lost"] > 0 else 2


if __name__ == "__main__":
    sys.exit(main())
