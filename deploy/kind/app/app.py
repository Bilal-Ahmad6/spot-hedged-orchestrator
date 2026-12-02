"""Reference service for the data-plane tier.

`/work` burns a configurable amount of CPU and sleeps for a configurable time, so
the same image can produce a realistic latency distribution and a measurable CPU
utilisation. `/healthz` is the readiness gate; on SIGTERM uvicorn stops accepting
new connections, which is what makes a zero-lost-request drain possible.

`/metrics` exposes the two series the SLO queries in
``spothedge.metrics.prometheus`` read - ``http_requests_total{status}`` and the
``http_request_duration_seconds`` histogram - in the Prometheus text format,
without a client library so the image stays two pip packages.
"""

from __future__ import annotations

import os
import threading
import time
from bisect import bisect_left

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import PlainTextResponse

app = FastAPI()
STARTED = time.time()

# Bucket bounds (seconds) bracket the 150 ms SLO finely, so the p95 from
# histogram_quantile() is interpolated inside a narrow bucket.
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.125, 0.15, 0.2, 0.3, 0.5, 1.0, 2.5)
_LOCK = threading.Lock()
_REQUESTS: dict[tuple[str, str], int] = {}
_BUCKETS: dict[str, list[int]] = {}
_SUM: dict[str, float] = {}
POD = os.environ.get("POD_NAME", os.environ.get("HOSTNAME", "local"))


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    path = request.url.path
    if path in {"/metrics", "/healthz", "/readyz"}:
        return await call_next(request)
    started = time.perf_counter()
    status = "500"
    try:
        response = await call_next(request)
        status = str(response.status_code)
        return response
    finally:
        elapsed = time.perf_counter() - started
        with _LOCK:
            _REQUESTS[(path, status)] = _REQUESTS.get((path, status), 0) + 1
            counts = _BUCKETS.setdefault(path, [0] * (len(BUCKETS) + 1))
            counts[bisect_left(BUCKETS, elapsed)] += 1
            _SUM[path] = _SUM.get(path, 0.0) + elapsed


@app.get("/metrics", response_class=PlainTextResponse)
def metrics() -> str:
    lines = [
        "# HELP http_requests_total Requests served, by path and status.",
        "# TYPE http_requests_total counter",
    ]
    with _LOCK:
        for (path, status), count in sorted(_REQUESTS.items()):
            lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {count}')
        lines += [
            "# HELP http_request_duration_seconds Request latency.",
            "# TYPE http_request_duration_seconds histogram",
        ]
        for path, counts in sorted(_BUCKETS.items()):
            cumulative = 0
            for bound, count in zip((*BUCKETS, float("inf")), counts, strict=True):
                cumulative += count
                le = "+Inf" if bound == float("inf") else f"{bound:g}"
                lines.append(
                    f'http_request_duration_seconds_bucket{{path="{path}",le="{le}"}} {cumulative}'
                )
            lines.append(f'http_request_duration_seconds_sum{{path="{path}"}} {_SUM[path]:.6f}')
            lines.append(f'http_request_duration_seconds_count{{path="{path}"}} {cumulative}')
    return "\n".join(lines) + "\n"


def burn(ms: int) -> None:
    """Busy-wait for roughly `ms` milliseconds of CPU."""
    deadline = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < deadline:
        pass


@app.get("/healthz", response_class=PlainTextResponse)
def healthz() -> str:
    return "ok"


@app.get("/readyz", response_class=PlainTextResponse)
def readyz() -> str:
    return "ok"


@app.get("/work")
def work(
    cpu_ms: int = Query(default=2, ge=0, le=200),
    sleep_ms: int = Query(default=5, ge=0, le=200),
) -> Response:
    burn(cpu_ms)
    if sleep_ms:
        time.sleep(sleep_ms / 1000.0)
    return Response(content="ok", media_type="text/plain")


@app.get("/stats")
def stats() -> dict:
    return {"uptime_s": time.time() - STARTED, "pid": os.getpid()}
