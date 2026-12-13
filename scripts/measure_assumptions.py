"""Measure cluster and workload assumptions on kind (Phase 2C).

Records:
1. Memory per pod (``kubectl top pods`` under load).
2. Request / response payload sizes (~100 HTTP requests).
3. Container image size (``docker image inspect``).
4. Start-up delay (scale request -> pod Ready).

Outputs a JSON file and a Markdown table comparing measured values against
assumed values from ``configs/base.yaml`` and (if present)
``experiments/configs/a2_economics.yaml``. Never modifies config files.
"""

from __future__ import annotations

import argparse
import http.client
import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml


@dataclass(frozen=True)
class AssumptionRow:
    metric: str
    unit: str
    assumed: str
    measured: str
    notes: str


def parse_k8s_memory_mib(raw: str) -> float:
    """Parse Kubernetes memory quantity (e.g. ``64Mi``, ``1Gi``, ``512Ki``) to MiB."""

    text = raw.strip()
    units = {
        "Ki": 1.0 / 1024.0,
        "Mi": 1.0,
        "Gi": 1024.0,
        "Ti": 1024.0 * 1024.0,
        "K": 1000.0 / (1024.0 * 1024.0),
        "M": (1000.0 * 1000.0) / (1024.0 * 1024.0),
        "G": (1000.0**3) / (1024.0 * 1024.0),
    }
    for suffix, mult in units.items():
        if text.endswith(suffix):
            return float(text[: -len(suffix)]) * mult
    return float(text) / (1024.0 * 1024.0)


def parse_kubectl_top_pods(stdout: str) -> list[dict[str, Any]]:
    """Parse ``kubectl top pods --no-headers`` lines into pod CPU/memory dicts."""

    pods: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        name, cpu_raw, mem_raw = parts[0], parts[1], parts[2]
        pods.append(
            {
                "pod": name,
                "cpu_raw": cpu_raw,
                "memory_raw": mem_raw,
                "memory_mib": round(parse_k8s_memory_mib(mem_raw), 2),
            }
        )
    return pods


def measure_http_sizes(url: str, count: int = 100, timeout: float = 5.0) -> dict[str, Any]:
    """Send ``count`` HTTP GET requests and measure wire request/response byte sizes."""

    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    req_wire = f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n"
    req_bytes = len(req_wire.encode("ascii"))

    resp_total_bytes: list[int] = []
    resp_body_bytes: list[int] = []
    failures = 0

    conn_cls = (
        http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    )
    for _ in range(count):
        conn = conn_cls(host, port, timeout=timeout)
        try:
            conn.request("GET", path, headers={"Host": f"{host}:{port}", "Connection": "close"})
            resp = conn.getresponse()
            body = resp.read()
            header_bytes = sum(len(f"{k}: {v}\r\n".encode("latin-1")) for k, v in resp.getheaders())
            status_bytes = len(f"HTTP/1.1 {resp.status} {resp.reason}\r\n\r\n".encode("latin-1"))
            resp_body_bytes.append(len(body))
            resp_total_bytes.append(status_bytes + header_bytes + len(body))
            if resp.status >= 400:
                failures += 1
        except OSError:
            failures += 1
        finally:
            conn.close()

    return {
        "requests": count,
        "failures": failures,
        "request_bytes_mean": float(req_bytes),
        "response_wire_bytes_mean": (
            round(sum(resp_total_bytes) / len(resp_total_bytes), 2) if resp_total_bytes else None
        ),
        "response_body_bytes_mean": (
            round(sum(resp_body_bytes) / len(resp_body_bytes), 2) if resp_body_bytes else None
        ),
    }


def _run_cmd(cmd: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def measure_pod_memory(
    selector: str = "app=checkout",
    namespace: str = "default",
    kubeconfig: str | None = None,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _run_cmd,
) -> dict[str, Any]:
    cmd = ["kubectl", "-n", namespace, "top", "pods", "-l", selector, "--no-headers"]
    if kubeconfig:
        cmd.extend(["--kubeconfig", kubeconfig])
    proc = runner(cmd)
    if proc.returncode != 0:
        return {"error": proc.stderr.strip() or f"kubectl top exited {proc.returncode}", "pods": []}
    pods = parse_kubectl_top_pods(proc.stdout)
    mibs = [p["memory_mib"] for p in pods]
    return {
        "pods": pods,
        "mean_mib": round(sum(mibs) / len(mibs), 2) if mibs else None,
        "max_mib": round(max(mibs), 2) if mibs else None,
    }


def measure_image_size(
    image: str = "spothedge-app:dev",
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _run_cmd,
) -> dict[str, Any]:
    proc = runner(["docker", "image", "inspect", image, "--format", "{{.Size}}"])
    if proc.returncode != 0:
        return {"image": image, "error": proc.stderr.strip() or f"docker exited {proc.returncode}"}
    size_bytes = int(proc.stdout.strip())
    return {
        "image": image,
        "bytes": size_bytes,
        "mib": round(size_bytes / (1024.0 * 1024.0), 2),
        "mb": round(size_bytes / 1_000_000.0, 2),
    }


def measure_startup_delay(
    deployment: str = "svc-spot",
    namespace: str = "default",
    kubeconfig: str | None = None,
    timeout_seconds: float = 120.0,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] = _run_cmd,
) -> dict[str, Any]:
    base = ["kubectl", "-n", namespace]
    if kubeconfig:
        base.extend(["--kubeconfig", kubeconfig])

    cur = runner([*base, "get", "deployment", deployment, "-o", "jsonpath={.spec.replicas}"])
    if cur.returncode != 0:
        return {"error": cur.stderr.strip() or f"kubectl get exited {cur.returncode}"}
    orig_replicas = int((cur.stdout or "1").strip())
    target_replicas = orig_replicas + 1

    started = time.perf_counter()
    scale_up = runner([*base, "scale", f"deployment/{deployment}", f"--replicas={target_replicas}"])
    if scale_up.returncode != 0:
        return {"error": scale_up.stderr.strip() or "kubectl scale failed"}

    ready_seconds: float | None = None
    try:
        rollout = runner(
            [
                *base,
                "rollout",
                "status",
                f"deployment/{deployment}",
                f"--timeout={int(timeout_seconds)}s",
            ]
        )
        if rollout.returncode == 0:
            ready_seconds = round(time.perf_counter() - started, 3)
        else:
            return {"error": rollout.stderr.strip() or "rollout status timed out"}
    finally:
        runner([*base, "scale", f"deployment/{deployment}", f"--replicas={orig_replicas}"])

    return {
        "deployment": deployment,
        "original_replicas": orig_replicas,
        "scaled_replicas": target_replicas,
        "startup_seconds": ready_seconds,
    }


def load_assumed_values(base_config_path: Path, econ_config_path: Path) -> dict[str, Any]:
    assumed: dict[str, Any] = {}
    if base_config_path.is_file():
        cfg = yaml.safe_load(base_config_path.read_text(encoding="utf-8")) or {}
        assumed["lead_time_seconds"] = (cfg.get("policy") or {}).get("leadTimeSeconds")
        assumed["pod_cpu_request_milli"] = (cfg.get("capacity") or {}).get("podCpuRequestMilli")
    if econ_config_path.is_file():
        econ = yaml.safe_load(econ_config_path.read_text(encoding="utf-8")) or {}
        assumed["economics_config"] = econ
    return assumed


def build_comparison_rows(measured: dict[str, Any], assumed: dict[str, Any]) -> list[AssumptionRow]:
    econ = assumed.get("economics_config") or {}
    mem = measured.get("pod_memory") or {}
    http_sz = measured.get("http_sizes") or {}
    img = measured.get("image_size") or {}
    startup = measured.get("startup_delay") or {}

    return [
        AssumptionRow(
            metric="Memory per pod",
            unit="MiB",
            assumed=str(econ.get("pod_memory_mib", "not specified in configs")),
            measured=f"{mem['mean_mib']} (max {mem['max_mib']})"
            if mem.get("mean_mib") is not None
            else f"error: {mem.get('error', 'not measured')}",
            notes="kubectl top pods under load",
        ),
        AssumptionRow(
            metric="Request size (HTTP wire)",
            unit="bytes",
            assumed=str(econ.get("request_bytes", "not specified in configs")),
            measured=(
                str(http_sz["request_bytes_mean"])
                if http_sz.get("request_bytes_mean") is not None
                else f"error: {http_sz.get('error', 'not measured')}"
            ),
            notes=f"{http_sz.get('requests', 0)} requests",
        ),
        AssumptionRow(
            metric="Response size (HTTP wire / body)",
            unit="bytes",
            assumed=str(econ.get("response_bytes", "not specified in configs")),
            measured=(
                f"{http_sz['response_wire_bytes_mean']} / {http_sz['response_body_bytes_mean']}"
                if http_sz.get("response_wire_bytes_mean") is not None
                else f"error: {http_sz.get('error', 'not measured')}"
            ),
            notes="wire includes HTTP headers",
        ),
        AssumptionRow(
            metric="Container image size",
            unit="MiB",
            assumed=str(econ.get("image_size_mib", "not specified in configs")),
            measured=(
                f"{img['mib']} ({img['mb']} MB)"
                if img.get("mib") is not None
                else f"error: {img.get('error', 'not measured')}"
            ),
            notes=str(img.get("image", "")),
        ),
        AssumptionRow(
            metric="Node/pod start-up delay",
            unit="s",
            assumed=str(assumed.get("lead_time_seconds", "90")),
            measured=(
                str(startup["startup_seconds"])
                if startup.get("startup_seconds") is not None
                else f"error: {startup.get('error', 'not measured')}"
            ),
            notes="scale request -> deployment ready",
        ),
    ]


def format_markdown_table(rows: list[AssumptionRow]) -> str:
    lines = [
        "| Metric | Unit | Assumed | Measured | Notes |",
        "|---|---|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row.metric} | {row.unit} | {row.assumed} | {row.measured} | {row.notes} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8080/work")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--image", default="spothedge-app:dev")
    parser.add_argument("--selector", default="app=checkout")
    parser.add_argument("--deployment", default="svc-spot")
    parser.add_argument("--namespace", default="default")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--base-config", default="configs/base.yaml")
    parser.add_argument("--econ-config", default="experiments/configs/a2_economics.yaml")
    parser.add_argument("--skip-startup", action="store_true")
    parser.add_argument("--out-json", default="experiments/runs/assumptions/assumptions.json")
    parser.add_argument("--out-md", default="experiments/runs/assumptions/assumptions.md")
    args = parser.parse_args(argv)

    assumed = load_assumed_values(Path(args.base_config), Path(args.econ_config))
    measured: dict[str, Any] = {
        "pod_memory": measure_pod_memory(args.selector, args.namespace, args.kubeconfig),
        "http_sizes": measure_http_sizes(args.url, count=args.requests),
        "image_size": measure_image_size(args.image),
        "startup_delay": (
            {"skipped": True}
            if args.skip_startup
            else measure_startup_delay(args.deployment, args.namespace, args.kubeconfig)
        ),
    }

    rows = build_comparison_rows(measured, assumed)
    md = format_markdown_table(rows)
    payload = {
        "assumed": assumed,
        "measured": measured,
        "comparison": [asdict(r) for r in rows],
    }

    out_json = Path(args.out_json)
    out_md = Path(args.out_md)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
