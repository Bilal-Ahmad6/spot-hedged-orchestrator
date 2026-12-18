"""Live workload-and-elasticity experiment on the kind data plane.

Runs three load scenarios (low / normal / peak) against the reference service
through the Kubernetes Service, manually scales the spot Deployment to match the
scenario, and records the metrics the final deliverable asks for:

* load-generator workers and requests processed;
* achieved throughput and response time (mean / p95 / p99) and failures;
* node-container CPU and memory (docker stats on the kind workers);
* per-pod memory (VmRSS from /proc/1/status);
* pod / node counts and an estimated hourly cost from published list prices.

The kind nodes are local containers, so the *actual* spend is $0; the cost
column is explicitly modelled with the project's price table (US$0.04 per
on-demand vCPU-hour, 65 % spot discount, EKS control plane US$0.10/hour).

Usage:
    python scripts/elasticity_experiment.py --kubeconfig .tmp/kind.kubeconfig
"""

from __future__ import annotations

import argparse
import contextlib
import json
import statistics
import subprocess
import threading
import time
from pathlib import Path

KUBECTL = "kubectl"
NODE_CONTAINERS = ("dataplane-worker", "dataplane-worker2", "dataplane-worker3")

# Published-price model used only for the "estimated operating cost" column.
ON_DEMAND_USD_PER_VCPU_HOUR = 0.04
SPOT_DISCOUNT = 0.65
NODE_VCPU = 4.0
EKS_USD_PER_HOUR = 0.10

SCENARIOS = (
    # name, rps, seconds, spot replicas (on-demand replicas stay at 2)
    ("low", 20.0, 30.0, 1),
    ("normal", 100.0, 30.0, 2),
    ("peak", 250.0, 30.0, 4),
)

URL = "http://checkout/work?cpu_ms=2&sleep_ms=5"


def run(cmd: list[str], timeout: float = 120.0, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")
    return proc


def kube(args: list[str], kubeconfig: str, **kwargs) -> subprocess.CompletedProcess:
    return run([KUBECTL, "--kubeconfig", kubeconfig, *args], **kwargs)


def parse_mib(text: str) -> float:
    value = text.strip().split("/")[0].strip()
    if value.endswith("GiB"):
        return float(value[:-3]) * 1024.0
    if value.endswith("MiB"):
        return float(value[:-3])
    if value.endswith("KiB"):
        return float(value[:-3]) / 1024.0
    if value.endswith("B"):
        return float(value[:-1]) / (1024.0 * 1024.0)
    return float(value)


def sample_node_stats() -> list[dict]:
    fmt = "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"
    proc = run(["docker", "stats", "--no-stream", "--format", fmt, *NODE_CONTAINERS], check=False)
    samples = []
    for line in proc.stdout.splitlines():
        parts = line.split("|")
        if len(parts) != 3:
            continue
        name, cpu, mem = parts
        try:
            samples.append(
                {
                    "container": name,
                    "cpu_percent": float(cpu.strip().rstrip("%")),
                    "mem_mib": parse_mib(mem),
                }
            )
        except ValueError:
            continue
    return samples


def sample_pod_memory(kubeconfig: str) -> dict[str, float]:
    out: dict[str, float] = {}
    proc = kube(["get", "pods", "-l", "app=checkout", "-o", "json"], kubeconfig, check=False)
    if proc.returncode != 0:
        return out
    try:
        items = json.loads(proc.stdout).get("items", [])
    except json.JSONDecodeError:
        return out
    for item in items:
        name = item["metadata"]["name"]
        if item.get("status", {}).get("phase") != "Running":
            continue
        res = kube(
            ["exec", name, "--", "cat", "/proc/1/status"], kubeconfig, timeout=10.0, check=False
        )
        for line in res.stdout.splitlines():
            if line.startswith("VmRSS:"):
                with contextlib.suppress(ValueError, IndexError):
                    out[name] = round(float(line.split()[1]) / 1024.0, 2)
                break
    return out


class Sampler(threading.Thread):
    def __init__(self, kubeconfig: str, interval: float = 2.0) -> None:
        super().__init__(daemon=True)
        self.kubeconfig = kubeconfig
        self.interval = interval
        self.stop_event = threading.Event()
        self.node_samples: list[dict] = []
        self.pod_samples: list[dict] = []

    def run(self) -> None:
        iteration = 0
        while not self.stop_event.is_set():
            node = sample_node_stats()
            if node:
                self.node_samples.append({"t": time.time(), "nodes": node})
            # kubectl exec is relatively heavy; sample pod RSS every third tick.
            if iteration % 3 == 0:
                pod = sample_pod_memory(self.kubeconfig)
                if pod:
                    self.pod_samples.append({"t": time.time(), "pods": pod})
            iteration += 1
            self.stop_event.wait(self.interval)

    def stop(self) -> None:
        self.stop_event.set()
        self.join(timeout=20.0)


def scenario_cost(achieved_rps: float) -> dict:
    on_demand_hour = NODE_VCPU * ON_DEMAND_USD_PER_VCPU_HOUR
    spot_hour = on_demand_hour * (1.0 - SPOT_DISCOUNT)
    workers_hour = on_demand_hour + 2.0 * spot_hour  # 1 on-demand + 2 spot workers
    cluster_hour = workers_hour + EKS_USD_PER_HOUR
    per_million = cluster_hour / max(achieved_rps * 3600.0, 1e-9) * 1_000_000.0
    return {
        "assumption": {
            "on_demand_usd_per_vcpu_hour": ON_DEMAND_USD_PER_VCPU_HOUR,
            "spot_discount": SPOT_DISCOUNT,
            "node_vcpu": NODE_VCPU,
            "eks_usd_per_hour": EKS_USD_PER_HOUR,
            "workers": "1 on-demand + 2 spot",
        },
        "workers_usd_per_hour": round(workers_hour, 4),
        "cluster_usd_per_hour": round(cluster_hour, 4),
        "cluster_usd_per_month_730h": round(cluster_hour * 730.0, 2),
        "usd_per_million_requests": round(per_million, 3),
        "actual_local_spend_usd": 0.0,
    }


def run_scenario(
    name: str, rps: float, seconds: float, spot_replicas: int, kubeconfig: str
) -> dict:
    print(f"[{name}] scaling svc-spot to {spot_replicas} replicas", flush=True)
    kube(["scale", "deployment/svc-spot", f"--replicas={spot_replicas}"], kubeconfig)
    kube(
        ["rollout", "status", "deployment/svc-spot", "--timeout=120s"],
        kubeconfig,
        timeout=150.0,
    )
    time.sleep(4.0)
    pods = json.loads(kube(["get", "pods", "-l", "app=checkout", "-o", "json"], kubeconfig).stdout)
    running = []
    for pod in pods["items"]:
        if pod.get("status", {}).get("phase") != "Running":
            continue
        if pod.get("metadata", {}).get("deletionTimestamp"):
            continue
        conditions = pod.get("status", {}).get("conditions", [])
        if any(c.get("type") == "Ready" and c.get("status") == "True" for c in conditions):
            running.append(pod)
    node_counts: dict[str, int] = {}
    for pod in running:
        node = pod.get("spec", {}).get("nodeName", "unknown")
        node_counts[node] = node_counts.get(node, 0) + 1

    job = f"elasticity-{name}"
    kube(["delete", "job", job, "--ignore-not-found"], kubeconfig, check=False)
    kube(
        [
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
        ],
        kubeconfig,
    )

    sampler = Sampler(kubeconfig)
    sampler.start()
    try:
        kube(
            ["wait", "--for=condition=complete", f"job/{job}", f"--timeout={int(seconds + 120)}s"],
            kubeconfig,
            timeout=seconds + 150.0,
        )
        log = kube(["logs", f"job/{job}"], kubeconfig).stdout.strip().splitlines()[-1]
    finally:
        sampler.stop()

    load = json.loads(log)
    kube(["delete", "job", job, "--ignore-not-found"], kubeconfig, check=False)

    cpu_by_node: dict[str, list[float]] = {}
    mem_by_node: dict[str, list[float]] = {}
    for sample in sampler.node_samples:
        for n in sample["nodes"]:
            cpu_by_node.setdefault(n["container"], []).append(n["cpu_percent"])
            mem_by_node.setdefault(n["container"], []).append(n["mem_mib"])

    pod_mem_values: dict[str, list[float]] = {}
    for sample in sampler.pod_samples:
        for pod_name, mib in sample["pods"].items():
            pod_mem_values.setdefault(pod_name, []).append(mib)

    total_cpu_percent = sum(statistics.fmean(v) for v in cpu_by_node.values())
    total_cpu_cores = total_cpu_percent / 100.0
    node_cpu_capacity_cores = 16.0 * len(NODE_CONTAINERS)
    pod_cpu_limit_cores = 0.5 * len(running)
    mean_pod_mem = (
        statistics.fmean([statistics.fmean(v) for v in pod_mem_values.values()])
        if pod_mem_values
        else None
    )
    total_pod_mem = (
        sum(statistics.fmean(v) for v in pod_mem_values.values()) if pod_mem_values else None
    )
    mean_worker_mem = (
        statistics.fmean([statistics.fmean(v) for v in mem_by_node.values()])
        if mem_by_node
        else None
    )

    achieved = float(load["rps"])
    mean_ms = float(load["mean_ms"])
    concurrency = achieved * (mean_ms / 1000.0)
    cost = scenario_cost(achieved)

    result = {
        "scenario": name,
        "target_rps": rps,
        "duration_seconds": seconds,
        "load_generator": {
            "url": URL,
            "workers": load.get("workers", 20),
            "requests": load["requests"],
            "failures": load["failures"],
            "failure_kinds": load.get("failure_kinds", []),
            "achieved_rps": achieved,
            "mean_ms": mean_ms,
            "p95_ms": load["p95_ms"],
            "p99_ms": load["p99_ms"],
            "little_law_concurrency": round(concurrency, 2),
        },
        "deployment": {
            "spot_replicas": spot_replicas,
            "on_demand_replicas": 2,
            "running_pods": len(running),
            "pods_by_node": node_counts,
            "kind_nodes": 4,
            "worker_nodes": len(NODE_CONTAINERS),
            "pod_cpu_limit_cores": pod_cpu_limit_cores,
        },
        "resources": {
            "node_cpu_percent_mean": round(total_cpu_percent, 2),
            "node_cpu_cores_mean": round(total_cpu_cores, 3),
            "node_cpu_utilization_pct_of_node_capacity": round(
                total_cpu_cores / node_cpu_capacity_cores * 100.0, 3
            ),
            "node_cpu_utilization_pct_of_pod_limit": round(
                total_cpu_cores / pod_cpu_limit_cores * 100.0, 2
            ),
            "node_memory_mib_mean_per_worker": round(mean_worker_mem, 1)
            if mean_worker_mem is not None
            else None,
            "pod_memory_rss_mib_mean": round(mean_pod_mem, 1) if mean_pod_mem is not None else None,
            "pod_memory_rss_mib_total": round(total_pod_mem, 1)
            if total_pod_mem is not None
            else None,
            "samples_node": len(sampler.node_samples),
            "samples_pod": len(sampler.pod_samples),
            "cpu_by_node_percent_mean": {
                k: round(statistics.fmean(v), 2) for k, v in cpu_by_node.items()
            },
            "memory_by_node_mib_mean": {
                k: round(statistics.fmean(v), 1) for k, v in mem_by_node.items()
            },
        },
        "cost_estimate": cost,
    }
    print(
        f"[{name}] rps={achieved} p95={load['p95_ms']}ms failures={load['failures']} "
        f"pods={len(running)} cpu_cores={total_cpu_cores:.2f} "
        f"pod_mem={mean_pod_mem}MiB cost/h=${cost['cluster_usd_per_hour']}",
        flush=True,
    )
    return result


def render_markdown(payload: dict) -> str:
    lines = [
        "# T3 live workload and elasticity experiment",
        "",
        "Measured on the kind `dataplane` cluster (1 control plane + 3 workers:",
        "on-demand, spot-a, spot-b) through the `checkout` Service. Each scenario runs for",
        "the stated duration while the spot Deployment is manually scaled; the load",
        "generator runs as an in-cluster Job.",
        "",
        "| Metric | Low demand | Normal demand | Peak demand |",
        "|---|---:|---:|---:|",
    ]
    by_name = {s["scenario"]: s for s in payload["scenarios"]}

    def row(label: str, fn) -> None:
        cells = []
        for name in ("low", "normal", "peak"):
            cells.append(str(fn(by_name[name])))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    row("Load-generator workers", lambda s: s["load_generator"]["workers"])
    row("Target request rate (req/s)", lambda s: s["target_rps"])
    row("Requests processed", lambda s: f"{s['load_generator']['requests']:,}")
    row("Throughput achieved (req/s)", lambda s: s["load_generator"]["achieved_rps"])
    row(
        "Concurrent requests (Little's law)",
        lambda s: s["load_generator"]["little_law_concurrency"],
    )
    row("Failures", lambda s: s["load_generator"]["failures"])
    row("Response time mean (ms)", lambda s: s["load_generator"]["mean_ms"])
    row("Response time p95 (ms)", lambda s: s["load_generator"]["p95_ms"])
    row("Response time p99 (ms)", lambda s: s["load_generator"]["p99_ms"])
    row("Running app pods", lambda s: s["deployment"]["running_pods"])
    row(
        "Worker nodes / kind nodes",
        lambda s: f"{s['deployment']['worker_nodes']} / {s['deployment']['kind_nodes']}",
    )
    row("Node CPU used (cores, mean)", lambda s: s["resources"]["node_cpu_cores_mean"])
    row(
        "CPU utilisation (% of pod CPU limit)",
        lambda s: s["resources"]["node_cpu_utilization_pct_of_pod_limit"],
    )
    row(
        "CPU utilisation (% of 3-worker node capacity)",
        lambda s: s["resources"]["node_cpu_utilization_pct_of_node_capacity"],
    )
    row(
        "Worker memory (MiB, mean per worker)",
        lambda s: s["resources"]["node_memory_mib_mean_per_worker"],
    )
    row("App pod RSS (MiB, mean per pod)", lambda s: s["resources"]["pod_memory_rss_mib_mean"])
    row("App pod RSS total (MiB)", lambda s: s["resources"]["pod_memory_rss_mib_total"])
    row(
        "Estimated cluster cost (USD/hour, modelled)",
        lambda s: s["cost_estimate"]["cluster_usd_per_hour"],
    )
    row(
        "Estimated cost per million requests (USD)",
        lambda s: s["cost_estimate"]["usd_per_million_requests"],
    )
    row("Actual local spend (USD)", lambda s: s["cost_estimate"]["actual_local_spend_usd"])
    lines += [
        "",
        "Notes:",
        "- Actual local spend is $0; the cost estimate uses published list prices from the",
        "  project's price table (US$0.04 per on-demand vCPU-hour, 65% spot discount,",
        "  US$0.10/hour EKS control plane) and the fixed 3-worker node topology of the local",
        "  kind cluster. Pods scale manually between scenarios; node-level automatic scaling",
        "  is shown by the KWOK controller run and the simulator matrix.",
        "- CPU utilisation is from `docker stats` on the kind worker containers",
        "  (CPU% / 100 = cores).",
        "- Pod memory is VmRSS from `/proc/1/status` inside each running app pod.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kubeconfig", default=".tmp/kind.kubeconfig")
    parser.add_argument("--out", default="experiments/results/t3_elasticity.json")
    parser.add_argument("--md", default="experiments/results/t3_elasticity.md")
    parser.add_argument("--quick", action="store_true", help="shorter durations for a smoke test")
    args = parser.parse_args()

    started = time.time()
    results = []
    for name, rps, seconds, replicas in SCENARIOS:
        if args.quick:
            seconds = 10.0
        results.append(run_scenario(name, rps, seconds, replicas, args.kubeconfig))

    # Release the manual scale-up after the experiment.
    kube(["scale", "deployment/svc-spot", "--replicas=2"], args.kubeconfig)
    kube(
        ["rollout", "status", "deployment/svc-spot", "--timeout=120s"],
        args.kubeconfig,
        timeout=150.0,
    )
    time.sleep(4.0)
    pods_after = json.loads(
        kube(["get", "pods", "-l", "app=checkout", "-o", "json"], args.kubeconfig).stdout
    )
    running_after = sum(
        1 for p in pods_after["items"] if p.get("status", {}).get("phase") == "Running"
    )

    payload = {
        "tier": "T3 live data plane (kind)",
        "cluster": "kind dataplane: 1 control plane + on-demand, spot-a, spot-b workers",
        "method": (
            "in-cluster loadgen Job -> Service checkout; manual scale of svc-spot; "
            "docker stats + pod /proc RSS"
        ),
        "scenarios": results,
        "cleanup": {
            "spot_replicas_after": 2,
            "running_pods_after": running_after,
            "note": "scale-up released after the peak scenario",
        },
        "wall_seconds": round(time.time() - started, 1),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    md = render_markdown(payload)
    Path(args.md).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
