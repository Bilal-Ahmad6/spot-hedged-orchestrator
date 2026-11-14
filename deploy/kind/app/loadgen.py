"""In-cluster load generator (stdlib only, so it runs in the app image).

Two modes, both printing one JSON line:

* **service** (default): hits the Service DNS name, so kube-proxy load-balances
  across pods and endpoint updates during a drain are exercised. This is the
  mode for the graceful-drain test (G4).
* **pinned**: ``PIN_HOST=<headless-service>`` resolves every pod IP behind a
  headless Service and pins each worker to one pod. This is the mode for the
  abrupt-loss test: the victim pod carries a known share of the load when it is
  killed, so in-flight loss is measurable (the Service mode spread too few
  connections onto the victim to observe any, see docs/PROGRESS 2026-11-13).
  After a connection error a pinned worker re-resolves and moves to a live pod.

Usage: ``python loadgen.py URL RPS SECONDS`` with optional env PIN_HOST,
PIN_PORT (default 8080) and WORKERS (default 20). URL's path and query are
kept in pinned mode; only the host is replaced by the pod IP.
"""

import json
import os
import socket
import statistics
import sys
import threading
import time
import urllib.parse
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://checkout/work"
RPS = float(sys.argv[2]) if len(sys.argv) > 2 else 50.0
SECONDS = float(sys.argv[3]) if len(sys.argv) > 3 else 60.0
WORKERS = int(os.environ.get("WORKERS", "20"))
PIN_HOST = os.environ.get("PIN_HOST")
PIN_PORT = int(os.environ.get("PIN_PORT", "8080"))
MAX_FAILURE_RECORDS = 20_000

latencies = []
failures = []  # (target, started_epoch, ended_epoch, kind)
per_target = {}
lock = threading.Lock()
stop_at = time.perf_counter() + SECONDS


def resolve_pods():
    """Pod IPs behind the headless Service (sorted for a deterministic pin order)."""

    infos = socket.getaddrinfo(PIN_HOST, PIN_PORT, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


def target_url(ip):
    parsed = urllib.parse.urlsplit(URL)
    return urllib.parse.urlunsplit(
        (parsed.scheme, f"{ip}:{PIN_PORT}", parsed.path, parsed.query, "")
    )


def record(target, started_epoch, ok, kind=None, latency_ms=None):
    with lock:
        stats = per_target.setdefault(target, {"requests": 0, "failures": 0})
        stats["requests"] += 1
        if latency_ms is not None:
            latencies.append(latency_ms)
        if not ok:
            stats["failures"] += 1
            if len(failures) < MAX_FAILURE_RECORDS:
                failures.append((target, started_epoch, time.time(), kind))


def worker(index, rate):
    interval = 1.0 / rate
    next_at = time.perf_counter()
    pods = resolve_pods() if PIN_HOST else []
    target = pods[index % len(pods)] if pods else "service"
    url = target_url(target) if pods else URL
    while time.perf_counter() < stop_at:
        started = time.perf_counter()
        started_epoch = time.time()
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                response.read()
                ok = response.status < 300
                kind = None if ok else str(response.status)
        except Exception as exc:  # noqa: BLE001
            ok, kind = False, type(exc).__name__
        record(target, started_epoch, ok, kind, (time.perf_counter() - started) * 1000.0)
        if not ok and PIN_HOST:
            # Re-pin to a live pod; the dead IP disappears from headless DNS
            # once its endpoint is removed.
            live = [ip for ip in resolve_pods() if ip != target] or [target]
            target = live[index % len(live)]
            url = target_url(target)
        next_at += interval
        delay = next_at - time.perf_counter()
        if delay > 0:
            time.sleep(delay)


threads = [threading.Thread(target=worker, args=(i, RPS / WORKERS)) for i in range(WORKERS)]
started_at = time.time()
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()

ordered = sorted(latencies)
total = len(ordered)
print(
    json.dumps(
        {
            "mode": "pinned" if PIN_HOST else "service",
            "requests": total,
            "failures": sum(s["failures"] for s in per_target.values()),
            "failure_kinds": sorted({f[3] for f in failures})[:10],
            "seconds": round(time.time() - started_at, 2),
            "rps": round(total / max(0.001, time.time() - started_at), 2),
            "p95_ms": round(ordered[min(total - 1, int(total * 0.95))], 2) if total else None,
            "p99_ms": round(ordered[min(total - 1, int(total * 0.99))], 2) if total else None,
            "mean_ms": round(statistics.fmean(ordered), 2) if total else None,
            "workers": WORKERS,
            "per_target": per_target,
            "failure_records": [
                {"target": t, "started": s, "ended": e, "kind": k} for t, s, e, k in failures
            ],
        }
    )
)
