"""Prometheus exporter for the controller (feeds the Grafana dashboards).

``DecisionExporter.observe(record)`` turns each decision record into gauges and
counters; ``serve(port)`` exposes them at ``/metrics`` in the Prometheus text
format with the standard library only (no client dependency in the controller
image). Metric names are documented in docs/06-observability.md section 5 and
used by ``deploy/observability/dashboards/*.json``.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PREFIX = "spothedge"


class DecisionExporter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._help: dict[str, tuple[str, str]] = {}

    # ----------------------------------------------------------- recording

    def _set(self, name, value, help_text, labels=None, kind="gauge") -> None:
        if value is None:
            return
        key = (f"{PREFIX}_{name}", tuple(sorted((labels or {}).items())))
        self._help[key[0]] = (help_text, kind)
        target = self._gauges if kind == "gauge" else self._counters
        if kind == "counter":
            target[key] = target.get(key, 0.0) + float(value)
        else:
            target[key] = float(value)

    def observe(self, record: dict[str, Any]) -> None:
        inputs, constraints, plan = record["inputs"], record["constraints"], record["plan"]
        with self._lock:
            self._set("decisions", 1, "Decisions taken.", kind="counter")
            self._set("demand_vcpu", inputs.get("demandVcpu"), "Observed demand (vCPU).")
            self._set(
                "forecast_demand_vcpu",
                constraints.get("forecastDemandVcpu"),
                "Forecast demand D used by Eq. (1) (vCPU).",
            )
            for pool, value in (inputs.get("capacityByPool") or {}).items():
                self._set("capacity_vcpu", value, "Ready capacity by pool (vCPU).", {"pool": pool})
            for key, count in (plan.get("nodes") or {}).items():
                pool, shape = key.split("/", 1)
                self._set("planned_nodes", count, "Planned nodes.", {"pool": pool, "shape": shape})
            self._set(
                "survival_slack_vcpu",
                constraints.get("survivalSlack"),
                "Eq. (1) slack C_od + (1 - q) C_s - D (1 + h) of the plan (vCPU).",
            )
            self._set("loss_fraction_q", constraints.get("lossFractionQ"), "Assumed q.")
            self._set("headroom_h", constraints.get("headroomH"), "Headroom h.")
            self._set(
                "spot_price_usd_per_vcpu_hour",
                constraints.get("spotPriceUsdPerVcpuHour"),
                "Current spot price.",
            )
            self._set("spot_discount", constraints.get("spotDiscount"), "Spot discount.")
            self._set(
                "break_even_discount", constraints.get("breakEvenDiscount"), "Break-even discount."
            )
            self._set(
                "predicted_cost_usd_per_hour",
                plan.get("predictedCostPerHour"),
                "Hourly cost of the plan (USD).",
            )
            self._set(
                "spot_share", (plan.get("nodeMix") or {}).get("spotShare"), "Spot share of plan."
            )
            self._set(
                "reclaim_deficit_vcpu",
                inputs.get("reclaimDeficitVcpu"),
                "Capacity under reclaim notice (vCPU).",
            )
            self._set(
                "override_force_on_demand",
                1.0 if (record.get("override") or {}).get("forceOnDemand") else 0.0,
                "1 while the manual on-demand override is active.",
            )
            action = record.get("action") or {}
            self._set(
                "nodes_launched", len(action.get("launched", [])), "Nodes launched.", kind="counter"
            )
            self._set(
                "nodes_drained", len(action.get("drained", [])), "Nodes drained.", kind="counter"
            )
            self._set(
                "decisions_by_reason",
                1,
                "Decisions by reason.",
                {"reason": record.get("reason", "")},
                kind="counter",
            )

    def observe_reclaim(self, pool: str, count: int = 1) -> None:
        with self._lock:
            self._set(
                "reclaim_notices", count, "Reclaim notices seen.", {"pool": pool}, kind="counter"
            )

    # ----------------------------------------------------------- rendering

    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            series = {**self._gauges, **{k: v for k, v in self._counters.items()}}
            names = sorted({name for name, _ in series})
            for name in names:
                help_text, kind = self._help[name]
                metric = f"{name}_total" if kind == "counter" else name
                lines.append(f"# HELP {metric} {help_text}")
                lines.append(f"# TYPE {metric} {kind}")
                for (series_name, labels), value in sorted(series.items()):
                    if series_name != name:
                        continue
                    label_text = ",".join(f'{k}="{v}"' for k, v in labels)
                    label_text = f"{{{label_text}}}" if label_text else ""
                    lines.append(f"{metric}{label_text} {value:g}")
        return "\n".join(lines) + "\n"

    def serve(self, port: int, host: str = "0.0.0.0") -> ThreadingHTTPServer:
        exporter = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - http.server API
                if self.path.rstrip("/") not in {"/metrics", ""}:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = exporter.render().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):  # silence per-scrape logging
                return

        server = ThreadingHTTPServer((host, port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
