"""Generate the three Grafana dashboards of Proposal Table 2.

    python scripts/build_dashboards.py      # writes deploy/observability/dashboards/*.json

The JSON is generated, not hand-edited, so every panel uses the metric names of
``spothedge.metrics.exporter`` (controller) and ``deploy/kind/app/app.py``
(service), and the SLO thresholds come from configs/base.yaml. Colours follow
the report figures: on-demand orange, spot blue, SLO limits red.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deploy" / "observability" / "dashboards"
BASE = yaml.safe_load((ROOT / "configs" / "base.yaml").read_text(encoding="utf-8"))
P95_S = BASE["slo"]["p95LatencyMs"] / 1000.0
MIN_AVAIL = BASE["slo"]["minAvailability"]
ON_DEMAND, SPOT, CRITICAL, NEUTRAL = "#eb6834", "#2a78d6", "#e34948", "#8a8985"
DS = {"type": "prometheus", "uid": "prometheus"}
SVC = 'app="checkout"'

P95 = (
    "histogram_quantile(0.95, sum by (le) "
    f"(rate(http_request_duration_seconds_bucket{{{SVC}}}[1m])))"
)
AVAIL = (
    f'1 - (sum(rate(http_requests_total{{{SVC},status=~"5.."}}[1m])) or vector(0)) '
    f"/ sum(rate(http_requests_total{{{SVC}}}[1m]))"
)
VIOLATING = f"(({P95}) > bool {P95_S}) or (({AVAIL}) < bool {MIN_AVAIL})"


class Board:
    def __init__(self, uid: str, title: str, description: str) -> None:
        self.uid, self.title, self.description = uid, title, description
        self.panels: list[dict] = []
        self._y = 0

    def _grid(self, w: int, h: int, x: int) -> dict:
        return {"x": x, "y": self._y, "w": w, "h": h}

    def row(self, *panels: dict, h: int = 8) -> None:
        x = 0
        width = 24 // len(panels)
        for panel in panels:
            panel["gridPos"] = self._grid(panel.pop("_w", width), h, x)
            panel["id"] = len(self.panels) + 1
            x += panel["gridPos"]["w"]
            self.panels.append(panel)
        self._y += h

    def to_json(self) -> dict:
        return {
            "uid": self.uid,
            "title": self.title,
            "description": self.description,
            "tags": ["spothedge"],
            "timezone": "utc",
            "schemaVersion": 39,
            "version": 1,
            "editable": False,
            "refresh": "30s",
            "time": {"from": "now-6h", "to": "now"},
            "panels": self.panels,
            "templating": {"list": []},
            "annotations": {
                "list": [
                    {
                        "name": "manual override",
                        "datasource": DS,
                        "enable": True,
                        "iconColor": CRITICAL,
                        "expr": "changes(spothedge_override_force_on_demand[2m]) > 0",
                        "titleFormat": "manual on-demand override toggled",
                    }
                ]
            },
        }


def target(expr: str, legend: str = "", ref: str = "A") -> dict:
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref}


def timeseries(
    title,
    targets,
    unit="short",
    description="",
    overrides=None,
    thresholds=None,
    stack=False,
    w=None,
) -> dict:
    panel = {
        "type": "timeseries",
        "title": title,
        "description": description,
        "datasource": DS,
        "targets": targets,
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "custom": {
                    "lineWidth": 2,
                    "fillOpacity": 10 if stack else 0,
                    "stacking": {"mode": "normal" if stack else "none"},
                    "thresholdsStyle": {"mode": "line" if thresholds else "off"},
                },
                "color": {"mode": "palette-classic"},
                "thresholds": {
                    "mode": "absolute",
                    "steps": [{"color": "transparent", "value": None}]
                    + [{"color": CRITICAL, "value": t} for t in (thresholds or [])],
                },
            },
            "overrides": overrides or [],
        },
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom"},
            "tooltip": {"mode": "multi"},
        },
    }
    if w:
        panel["_w"] = w
    return panel


def stat(title, expr, unit="short", description="", decimals=None, w=None, thresholds=None) -> dict:
    panel = {
        "type": "stat",
        "title": title,
        "description": description,
        "datasource": DS,
        "targets": [target(expr)],
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "decimals": decimals,
                "color": {"mode": "thresholds" if thresholds else "fixed", "fixedColor": NEUTRAL},
                "thresholds": thresholds
                or {"mode": "absolute", "steps": [{"color": NEUTRAL, "value": None}]},
            },
            "overrides": [],
        },
        "options": {"colorMode": "value", "graphMode": "area", "textMode": "value_and_name"},
    }
    if w:
        panel["_w"] = w
    return panel


def color(name: str, value: str) -> dict:
    return {
        "matcher": {"id": "byName", "options": name},
        "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": value}}],
    }


def cost_board() -> Board:
    b = Board(
        "spothedge-cost",
        "spothedge - Cost",
        "What the hedge is spending, and why: plan cost, mix and price vs break-even.",
    )
    b.row(
        stat(
            "Plan cost",
            "spothedge_predicted_cost_usd_per_hour",
            "currencyUSD",
            "Hourly cost of the current plan.",
            3,
        ),
        stat(
            "Projected month",
            "spothedge_predicted_cost_usd_per_hour * 730",
            "currencyUSD",
            "Current hourly cost x 730 h.",
            0,
        ),
        stat("Spot share", "spothedge_spot_share", "percentunit", "Spot share of planned vCPU.", 1),
        stat(
            "OpenCost node cost / h",
            "sum(node_total_hourly_cost)",
            "currencyUSD",
            "OpenCost's view of the same nodes (cross-check, 5 % tolerance).",
            3,
        ),
        h=5,
    )
    b.row(
        timeseries(
            "Plan cost vs OpenCost",
            [
                target("spothedge_predicted_cost_usd_per_hour", "plan (controller)"),
                target("sum(node_total_hourly_cost)", "OpenCost", "B"),
            ],
            "currencyUSD",
            "The controller's plan price and OpenCost's metered node cost should agree.",
        ),
        timeseries(
            "Planned capacity by pool",
            [target("sum by (pool) (spothedge_capacity_vcpu)", "{{pool}}")],
            "short",
            "Ready vCPU per pool (stacked).",
            overrides=[
                color("on-demand", ON_DEMAND),
                color("spot-a", SPOT),
                color("spot-b", "#256abf"),
            ],
            stack=True,
        ),
    )
    b.row(
        timeseries(
            "Spot discount vs break-even",
            [
                target("spothedge_spot_discount", "spot discount"),
                target("spothedge_break_even_discount", "break-even (= q)", "B"),
            ],
            "percentunit",
            "Spot pays only while its discount exceeds q (docs/07 section 4).",
        ),
        timeseries(
            "Planned nodes by pool and shape",
            [target("spothedge_planned_nodes", "{{pool}} {{shape}}")],
            "short",
            "Node counts the controller asked for.",
        ),
    )
    return b


def slo_board() -> Board:
    b = Board(
        "spothedge-slo",
        "spothedge - SLO / latency",
        f"Service SLO: p95 <= {P95_S * 1000:.0f} ms and availability >= "
        f"{MIN_AVAIL * 100:.1f} % per minute; 43.2 violation minutes per 30 days.",
    )
    b.row(
        stat(
            "p95 latency (1 m)",
            P95,
            "s",
            "",
            3,
            thresholds={
                "mode": "absolute",
                "steps": [{"color": NEUTRAL, "value": None}, {"color": CRITICAL, "value": P95_S}],
            },
        ),
        stat(
            "Availability (1 m)",
            AVAIL,
            "percentunit",
            "",
            3,
            thresholds={
                "mode": "absolute",
                "steps": [
                    {"color": CRITICAL, "value": None},
                    {"color": NEUTRAL, "value": MIN_AVAIL},
                ],
            },
        ),
        stat(
            "Violation minutes (30 d)",
            f"sum_over_time(({VIOLATING})[30d:1m])",
            "short",
            "Minutes in the window that broke either SLO condition; budget 43.2.",
            0,
            thresholds={
                "mode": "absolute",
                "steps": [{"color": NEUTRAL, "value": None}, {"color": CRITICAL, "value": 43.2}],
            },
        ),
        stat("Request rate", f"sum(rate(http_requests_total{{{SVC}}}[1m]))", "reqps", "", 1),
        h=5,
    )
    b.row(
        timeseries(
            "p95 latency",
            [target(P95, "p95")],
            "s",
            "histogram_quantile over the service histogram.",
            thresholds=[P95_S],
        ),
        timeseries(
            "Availability",
            [target(AVAIL, "availability")],
            "percentunit",
            "Share of non-5xx responses per minute.",
            thresholds=[MIN_AVAIL],
        ),
    )
    b.row(
        timeseries(
            "Demand vs capacity",
            [
                target("spothedge_demand_vcpu", "demand"),
                target("spothedge_forecast_demand_vcpu", "forecast D (planning)", "B"),
                target("sum(spothedge_capacity_vcpu)", "ready capacity", "C"),
            ],
            "short",
            "vCPU. Capacity below demand is a startup_delay or reclaim_loss minute.",
        ),
        timeseries(
            "Requests by pod tier",
            [target(f"sum by (tier) (rate(http_requests_total{{{SVC}}}[1m]))", "{{tier}}")],
            "reqps",
            "Load served by on-demand vs spot pods.",
            overrides=[color("on-demand", ON_DEMAND), color("spot", SPOT)],
            stack=True,
        ),
    )
    return b


def interruptions_board() -> Board:
    b = Board(
        "spothedge-interruptions",
        "spothedge - Spot interruptions",
        "Reclaims, the hedge's safety margin (Eq. 1 slack) and the operator override.",
    )
    b.row(
        stat(
            "Reclaim notices (24 h)",
            "sum(increase(spothedge_reclaim_notices_total[24h]))",
            "short",
            "",
            0,
        ),
        stat("Capacity under notice", "spothedge_reclaim_deficit_vcpu", "short", "vCPU", 1),
        stat(
            "Survival slack",
            "spothedge_survival_slack_vcpu",
            "short",
            "C_od + (1 - q) C_s - D (1 + h) of the plan; < 0 means q would breach h.",
            1,
            thresholds={
                "mode": "absolute",
                "steps": [{"color": CRITICAL, "value": None}, {"color": NEUTRAL, "value": 0}],
            },
        ),
        stat(
            "Manual override",
            "spothedge_override_force_on_demand",
            "bool_on_off",
            "1 while spec.manualOverride.forceOnDemand is true (docs/runbook.md).",
            0,
            thresholds={
                "mode": "absolute",
                "steps": [{"color": NEUTRAL, "value": None}, {"color": CRITICAL, "value": 1}],
            },
        ),
        h=5,
    )
    b.row(
        timeseries(
            "Survival slack (Eq. 1)",
            [target("spothedge_survival_slack_vcpu", "slack")],
            "short",
            "Negative = a loss of q would cut into the headroom h.",
            thresholds=[0],
        ),
        timeseries(
            "Reclaims and node churn",
            [
                target(
                    "sum by (pool) (rate(spothedge_reclaim_notices_total[5m])) * 300",
                    "notices / 5 min {{pool}}",
                ),
                target("rate(spothedge_nodes_launched_total[5m]) * 300", "launches / 5 min", "B"),
                target("rate(spothedge_nodes_drained_total[5m]) * 300", "drains / 5 min", "C"),
            ],
            "short",
            "",
        ),
    )
    b.row(
        timeseries(
            "Assumed q and headroom h",
            [target("spothedge_loss_fraction_q", "q"), target("spothedge_headroom_h", "h", "B")],
            "percentunit",
            "",
        ),
        timeseries(
            "Decisions by reason",
            [
                target(
                    "sum by (reason) (increase(spothedge_decisions_by_reason_total[10m]))",
                    "{{reason}}",
                )
            ],
            "short",
            "HOLD_WITHIN_BAND, COST_MIN_SUBJECT_TO_SURVIVAL, MANUAL_OVERRIDE_...",
        ),
    )
    return b


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, board in (
        ("cost.json", cost_board()),
        ("slo-latency.json", slo_board()),
        ("spot-interruptions.json", interruptions_board()),
    ):
        path = OUT / name
        path.write_text(json.dumps(board.to_json(), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({len(board.panels)} panels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
