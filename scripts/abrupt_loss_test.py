"""Abrupt-loss test with per-pod pinning (H4 / A4, the 0 s-notice case).

Closes the M4 follow-up recorded on 2026-11-13: through the Service, the killed
pod held too few connections for any loss to be observed. Here the load
generator runs **inside the cluster**, on the on-demand node, and pins each
worker to one pod IP from the headless Service. Mid-run the victim is killed,
and failures are split into in-flight loss (started before the kill) and
stale-endpoint errors (sent after it) by ``spothedge.dataplane.split_abrupt_loss``.
The in-flight loss is compared with Little's law, ``L = lambda_pod x W``.

Two kill methods, and why the default is the node:

* ``node-kill`` (default): ``docker kill`` on the kind node container hosting a
  spot pod. The node vanishes with no SIGTERM, no drain and no TCP reset - the
  honest emulation of a spot VM reclaimed with 0 s notice.
* ``pod-delete``: ``kubectl delete --grace-period=0 --force``. Measured on
  2026-11-14, this is **not** abrupt: the API object goes at once, but the
  kubelet still sends SIGTERM and allows a short grace period (the container
  lived ~1.1 s after the command), so uvicorn stops accepting and finishes its
  in-flight requests. It measures a fast graceful shutdown, not a reclaim, and
  is kept only to document that difference.
* ``drain``: ``kubectl drain`` of the victim's node (30 s grace, preStop hook,
  PDB) - the planned-reclaim case. Same pinned load, so it is the paired
  control for H4: in-flight loss is expected to be zero.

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

from spothedge.dataplane import infer_death_time, split_abrupt_loss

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
    """One Ready pod of the given tier, on a Ready node: name, IP and node.

    A pod on a node that was just killed can still report Running for ~40 s
    (until the node controller marks the node NotReady), so readiness of both
    the pod and its node is required.
    """

    nodes = json.loads(kubectl("get", "nodes", "-o", "json", check=True).stdout)["items"]
    ready_nodes = {
        n["metadata"]["name"]
        for n in nodes
        if any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"]["conditions"])
    }
    pods = json.loads(
        kubectl("get", "pods", "-l", f"app=checkout,tier={tier}", "-o", "json", check=True).stdout
    )["items"]
    running = [
        p
        for p in pods
        if p["status"].get("podIP")
        and p["spec"].get("nodeName") in ready_nodes
        and any(
            c["type"] == "Ready" and c["status"] == "True"
            for c in p["status"].get("conditions", [])
        )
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


def check_spread(tier: str) -> None:
    """Refuse to run unless each pod of the tier is on its own node.

    The spot Deployment's topology spread is soft (ScheduleAnyway), so after a
    node kill both spot pods can land on one node. Killing or draining that node
    then takes out two pods at once, which is a different experiment; on
    2026-11-14 two such runs were silently contaminated before this check.
    """

    pods = json.loads(
        kubectl("get", "pods", "-l", f"app=checkout,tier={tier}", "-o", "json", check=True).stdout
    )["items"]
    nodes = [p["spec"].get("nodeName") for p in pods]
    if len(set(nodes)) != len(nodes):
        raise SystemExit(
            f"{tier} pods are co-located ({sorted(nodes)}); rebalance first, e.g. "
            f"`kubectl delete pod <one of them>` so the scheduler spreads the replacement"
        )


def pod_ips_on_node(node: str) -> list[str]:
    pods = json.loads(
        kubectl(
            "get",
            "pods",
            "-l",
            "app=checkout",
            "--field-selector",
            f"spec.nodeName={node}",
            "-o",
            "json",
            check=True,
        ).stdout
    )["items"]
    return [p["status"]["podIP"] for p in pods if p["status"].get("podIP")]


def clock_offset(samples: int = 3) -> tuple[float, float]:
    """Pod clock minus host clock, and its uncertainty (half the best round trip).

    The estimate assumes the pod read its clock at the midpoint of the
    ``kubectl exec`` round trip, so it can be wrong by up to half that trip.
    """

    best: tuple[float, float] | None = None
    for _ in range(samples):
        before = time.time()
        output = kubectl(
            "exec",
            LOADGEN_POD,
            "--",
            "python",
            "-c",
            "import time; print(time.time())",
            check=True,
        ).stdout
        after = time.time()
        rtt = after - before
        offset = float(output.strip()) - (before + after) / 2.0
        if best is None or rtt < best[0]:
            best = (rtt, offset)
    return best[1], best[0] / 2.0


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
    parser.add_argument(
        "--method", choices=["node-kill", "pod-delete", "drain"], default="node-kill"
    )
    parser.add_argument(
        "--restore",
        action="store_true",
        help="restart (node-kill) or uncordon (drain) the node afterwards",
    )
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--out", default="experiments/results/raw/drain_abrupt_pinned.json")
    args = parser.parse_args()

    global KUBECONFIG
    KUBECONFIG = args.kubeconfig

    check_spread(args.tier)
    victim = pick_victim(args.tier)
    print(f"victim {victim['name']} ({victim['ip']}) on {victim['node']}")
    start_loadgen(args)
    # Failure timestamps come from the pod's clock, the kill time from the host's.
    # Measure the offset so both are on the pod clock.
    offset, uncertainty = clock_offset()
    print(f"pod clock - host clock = {offset:+.3f} s (+/- {uncertainty:.3f} s)")
    victim_ips = [victim["ip"]]
    if args.method in {"node-kill", "drain"}:
        # Every checkout pod on that node goes with it.
        victim_ips = sorted(set(pod_ips_on_node(victim["node"])) | {victim["ip"]})
    time.sleep(max(0.0, args.kill_at - 2.0))
    issued = time.time()
    try:
        if args.method == "node-kill":
            subprocess.run(["docker", "kill", victim["node"]], capture_output=True, check=True)
        elif args.method == "drain":
            kubectl(
                "drain",
                victim["node"],
                "--ignore-daemonsets",
                "--delete-emptydir-data",
                "--timeout=120s",
                check=True,
            )
        else:
            kubectl("delete", "pod", victim["name"], "--grace-period=0", "--force")
        returned = time.time()
        print(
            f"{args.method} of "
            f"{victim['name'] if args.method == 'pod-delete' else victim['node']} "
            f"took {returned - issued:.2f} s; waiting for the load generator"
        )
        result = wait_for_result(timeout=args.seconds + 120)
    finally:
        # Always bring the node back, even if the run fails, so the next run
        # does not start against a dead node.
        if args.restore and args.method == "node-kill":
            subprocess.run(["docker", "start", victim["node"]], capture_output=True)
        elif args.restore and args.method == "drain":
            kubectl("uncordon", victim["node"])
    issued_pod_clock = issued + offset
    victim_requests = sum(
        result["per_target"].get(ip, {"requests": 0})["requests"] for ip in victim_ips
    )
    # Rate each victim pod carried (mostly before the kill), and the mean latency.
    rate_per_victim = victim_requests / len(victim_ips) / max(args.kill_at, 1e-9)
    mean_latency_s = (result.get("mean_ms") or 0.0) / 1000.0
    # The kill command's timing is not the death time (docker kill returned 4 s
    # after the node died ~1 s in), so read the death from the failures.
    # Widen the cut-off by the offset's uncertainty: run 2 of 2026-11-14 had all
    # ten connections break 25 ms "before" the command on the estimated clock.
    death = infer_death_time(
        result["failure_records"], victim_ips, not_before=issued_pod_clock - uncertainty
    )
    kill_time = death if death is not None else issued_pod_clock
    split = split_abrupt_loss(
        result["failure_records"],
        kill_time=kill_time,
        victim_targets=victim_ips,
        rate_per_victim=rate_per_victim,
        mean_latency_seconds=mean_latency_s,
        grace_seconds=0.0,
        not_before=issued_pod_clock - uncertainty,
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
        "method": args.method,
        "victim_ips": victim_ips,
        "kill_command_s": round(returned - issued, 3),
        "death_after_command_s": None if death is None else round(death - issued_pod_clock, 3),
        "clock_offset_s": offset,
        "clock_uncertainty_s": uncertainty,
        "issued_pod_clock": issued_pod_clock,
        "analysis": split.to_dict(),
        # Raw evidence: every failed request, pod clock.
        "failure_records": result["failure_records"],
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
    # H4: loss expected with 0 s notice, none with a planned drain.
    if args.method == "drain":
        return 0 if analysis["in_flight_lost"] == 0 else 2
    return 0 if analysis["in_flight_lost"] > 0 else 2


if __name__ == "__main__":
    sys.exit(main())
