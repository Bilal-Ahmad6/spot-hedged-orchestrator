"""Read-only dashboard HTTP server for spothedge demos and viva walkthroughs.

Serves the static offline UI (``ui/index.html``) and JSON endpoints from
decision-log JSONL/JSONL.GZ files, ``experiments/results/*.json``, and
``report/summary.json`` using the Python standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_BUDGET_MINUTES = 43.2
DEFAULT_Q = 0.1667
DEFAULT_H = 0.15
ALL_IN_BREAKEVEN_DISCOUNT_PCT = 52.1
TARGET_30_COMPUTE_DISCOUNT_PCT = 68.4

REASON_EXPLANATIONS: dict[str, str] = {
    "COST_MIN_SUBJECT_TO_SURVIVAL": (
        "Chose the cheapest node mix that satisfies Eq. (1) survival slack, "
        "on-demand floor, and spot-pool diversity."
    ),
    "HOLD_WITHIN_BAND": (
        "Kept the current node set unchanged because demand stayed inside the "
        "hysteresis band (avoids node churn)."
    ),
    "SPOT_BELOW_BREAK_EVEN": (
        "Disabled spot nodes because the current spot discount fell at or below "
        "the Eq. (1) break-even threshold (discount <= q)."
    ),
    "DEGRADED_FAIL_STATIC": (
        "Froze the cluster plan (fail-static) because demand telemetry became "
        "stale/unavailable or the policy raised an error."
    ),
    "MANUAL_OVERRIDE_FORCE_ON_DEMAND": (
        "Operator manual override is active: draining spot capacity and holding "
        "all capacity on on-demand nodes."
    ),
    "POLICY_DECISION": (
        "Simulator policy decision recorded (schema 1.0); Eq. (1) terms derived "
        "from observed demand and pool capacities."
    ),
}


def explain_reason(reason: str) -> str:
    """Return a plain-English explanation for a controller/simulator reason code."""

    if reason in REASON_EXPLANATIONS:
        return REASON_EXPLANATIONS[reason]
    if reason.startswith("MANUAL_OVERRIDE"):
        return REASON_EXPLANATIONS["MANUAL_OVERRIDE_FORCE_ON_DEMAND"]
    if reason.startswith("DEGRADED"):
        return REASON_EXPLANATIONS["DEGRADED_FAIL_STATIC"]
    return f"Controller emitted reason code {reason or 'UNKNOWN'}."


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def resolve_decision_log(runs_path: Path, results_dir: Path) -> tuple[Path | None, bool]:
    """Locate a decision-log JSONL/JSONL.GZ under ``runs_path`` or fallback in ``results_dir``."""

    if runs_path.is_file():
        return runs_path, False
    if runs_path.is_dir():
        for name in ("decisions.jsonl", "decisions.jsonl.gz"):
            candidate = runs_path / name
            if candidate.is_file():
                return candidate, False
        for pattern in ("*.jsonl", "*.jsonl.gz"):
            matches = sorted(runs_path.glob(pattern))
            if matches:
                return matches[0], False

    for fallback_name in ("controller_decisions.jsonl", "decision_sample.jsonl"):
        candidate = results_dir / fallback_name
        if candidate.is_file():
            return candidate, True
    return None, False


def _normalize_tick(raw: dict[str, Any], index: int) -> dict[str, Any]:
    inputs = raw.get("inputs") or {}
    constraints = raw.get("constraints") or {}
    plan = raw.get("plan") or {}
    cap_by_pool = inputs.get("capacityByPool") or {}
    node_mix = plan.get("nodeMix") or {}

    on_demand = float(cap_by_pool.get("on-demand", node_mix.get("onDemandVcpu", 0.0)) or 0.0)
    spot_a = float(cap_by_pool.get("spot-a", 0.0) or 0.0)
    spot_b = float(cap_by_pool.get("spot-b", 0.0) or 0.0)
    spot = spot_a + spot_b
    if spot == 0.0 and "spotVcpu" in node_mix and not cap_by_pool:
        spot = float(node_mix.get("spotVcpu", 0.0) or 0.0)
    total_cap = on_demand + spot

    demand = float(inputs.get("demandVcpu", 0.0) or 0.0)
    q = float(constraints.get("lossFractionQ", DEFAULT_Q) or DEFAULT_Q)
    h = float(constraints.get("headroomH", DEFAULT_H) or DEFAULT_H)

    if "survivalSlack" in constraints and constraints["survivalSlack"] is not None:
        slack = float(constraints["survivalSlack"])
        lhs = float(constraints.get("survivalLhs", on_demand + (1.0 - q) * spot))
        rhs = float(constraints.get("survivalRhs", demand * (1.0 + h)))
        slack_derived = False
    else:
        lhs = on_demand + (1.0 - q) * spot
        rhs = demand * (1.0 + h)
        slack = lhs - rhs
        slack_derived = True

    p95_ms = inputs.get("p95LatencyMs")
    slo_p95_ms = inputs.get("sloP95Ms", 150)
    served = inputs.get("servedFraction")
    slo_breached = bool(
        (p95_ms is not None and float(p95_ms) > float(slo_p95_ms))
        or (served is not None and float(served) < 0.999)
        or (demand > 0 and total_cap < demand)
    )
    reason = str(raw.get("reason", "UNKNOWN"))

    return {
        "index": index,
        "tick": raw.get("tick", index),
        "decisionId": raw.get("decisionId"),
        "schemaVersion": raw.get("schemaVersion"),
        "reason": reason,
        "reasonExplanation": explain_reason(reason),
        "inputs": inputs,
        "constraints": constraints,
        "plan": plan,
        "action": raw.get("action") or {},
        "override": raw.get("override") or {},
        "derived": {
            "demandVcpu": round(demand, 3),
            "onDemandVcpu": round(on_demand, 3),
            "spotVcpu": round(spot, 3),
            "spotAVcpu": round(spot_a, 3),
            "spotBVcpu": round(spot_b, 3),
            "totalCapacityVcpu": round(total_cap, 3),
            "sloLimitVcpu": round(rhs, 3),
            "survivalLhsVcpu": round(lhs, 3),
            "survivalRhsVcpu": round(rhs, 3),
            "survivalSlackVcpu": round(slack, 3),
            "survivalSlackDerived": slack_derived,
            "lossFractionQ": q,
            "headroomH": h,
            "spotSharePct": round((spot / total_cap * 100.0) if total_cap > 0 else 0.0, 1),
            "sloBreached": slo_breached,
        },
    }


def load_ticks_payload(
    runs_path: Path,
    results_dir: Path,
    after: int = 0,
    limit: int | None = None,
) -> dict[str, Any]:
    """Read decision-log JSONL/JSONL.GZ and return normalized tick records."""

    log_path, fallback_used = resolve_decision_log(runs_path, results_dir)
    if log_path is None:
        return {
            "available": False,
            "missing": str(runs_path),
            "source": None,
            "fallbackUsed": False,
            "total": 0,
            "after": after,
            "fileSizeBytes": 0,
            "mtimeNs": 0,
            "ticks": [],
        }

    stat = log_path.stat()
    opener = gzip.open if log_path.name.endswith(".gz") else open
    records: list[dict[str, Any]] = []
    idx = 0
    with opener(log_path, "rt", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                continue
            if idx >= after:
                records.append(_normalize_tick(raw, idx))
            idx += 1

    if limit is not None and limit > 0 and len(records) > limit:
        # Keep the latest ``limit`` points when capped for initial rendering?
        # Returning from ``after`` truncated to ``limit`` preserves paging order.
        records = records[:limit]

    return {
        "available": True,
        "source": log_path.as_posix(),
        "fallbackUsed": fallback_used,
        "total": idx,
        "after": after,
        "fileSizeBytes": stat.st_size,
        "mtimeNs": stat.st_mtime_ns,
        "ticks": records,
    }


def _extract_official_comparison(results_dir: Path, report_dir: Path) -> dict[str, Any]:
    report_summary = _read_json(report_dir / "summary.json")
    g2 = _read_json(results_dir / "g2_comparison.json")
    p0 = _read_json(results_dir / "baseline_p0.json")
    p1 = _read_json(results_dir / "baseline_p1.json")
    p2 = _read_json(results_dir / "baseline_p2.json")
    p3 = _read_json(results_dir / "hedged_p3.json")

    missing: list[str] = []
    if report_summary is None:
        missing.append((report_dir / "summary.json").as_posix())
    if g2 is None:
        missing.append((results_dir / "g2_comparison.json").as_posix())

    if g2 is None and p1 is None and p3 is None and report_summary is None:
        return {
            "available": False,
            "label": "official",
            "missing": missing,
        }

    p1_agg = (g2 or {}).get("aggregate", {}).get("p1", {})
    p3_agg = (g2 or {}).get("aggregate", {}).get("p3", {})
    paired_red = (g2 or {}).get("paired", {}).get("cost_reduction", {})

    cost_saving_pct: float | None = None
    cost_saving_ci_pp: float | None = None
    if paired_red.get("mean") is not None:
        cost_saving_pct = round(float(paired_red["mean"]) * 100.0, 2)
        if paired_red.get("ci95") is not None:
            cost_saving_ci_pp = round(float(paired_red["ci95"]) * 100.0, 3)
    elif p1 and p3 and p1.get("cost_usd"):
        cost_saving_pct = round((1.0 - float(p3["cost_usd"]) / float(p1["cost_usd"])) * 100.0, 2)

    p1_avail = p1_agg.get("availability", {}).get("mean") or (p1 or {}).get("availability")
    p3_avail = p3_agg.get("availability", {}).get("mean") or (p3 or {}).get("availability")
    p1_viol_s = p1_agg.get("violation_seconds", {}).get("mean") or (p1 or {}).get(
        "violation_seconds"
    )
    p3_viol_s = p3_agg.get("violation_seconds", {}).get("mean") or (p3 or {}).get(
        "violation_seconds"
    )

    p1_cost = p1_agg.get("cost_usd", {}).get("mean") or (p1 or {}).get("cost_usd")
    p3_cost = p3_agg.get("cost_usd", {}).get("mean") or (p3 or {}).get("cost_usd")
    p0_cost = (p0 or {}).get("cost_usd")
    p2_cost = (p2 or {}).get("cost_usd")

    return {
        "available": True,
        "label": "official",
        "source": (
            (report_dir / "summary.json").as_posix()
            if report_summary is not None
            else (results_dir / "g2_comparison.json").as_posix()
        ),
        "reportSummaryAvailable": report_summary is not None,
        "missing": missing,
        "budgetMinutes": DEFAULT_BUDGET_MINUTES,
        "costSavingVsP1Pct": cost_saving_pct,
        "costSavingCiPp": cost_saving_ci_pp,
        "discountFor30Pct": TARGET_30_COMPUTE_DISCOUNT_PCT if report_summary else None,
        "p1": {
            "availabilityPct": round(float(p1_avail) * 100.0, 3) if p1_avail is not None else None,
            "violationMinutes": (
                round(float(p1_viol_s) / 60.0, 1) if p1_viol_s is not None else None
            ),
            "costUsd30d": round(float(p1_cost), 2) if p1_cost is not None else None,
            "monthlyUsd": round(float(p1_cost) * 730.0 / 720.0, 2) if p1_cost is not None else None,
        },
        "p3": {
            "availabilityPct": round(float(p3_avail) * 100.0, 3) if p3_avail is not None else None,
            "violationMinutes": (
                round(float(p3_viol_s) / 60.0, 1) if p3_viol_s is not None else None
            ),
            "costUsd30d": round(float(p3_cost), 2) if p3_cost is not None else None,
            "monthlyUsd": round(float(p3_cost) * 730.0 / 720.0, 2) if p3_cost is not None else None,
            "nodeLaunches": (
                round(float(p3_agg.get("node_launches", {}).get("mean")))
                if p3_agg.get("node_launches", {}).get("mean") is not None
                else (p3 or {}).get("node_launches")
            ),
        },
        "p0": {
            "availabilityPct": round(float(p0["availability"]) * 100.0, 3) if p0 else None,
            "violationMinutes": round(float(p0["violation_seconds"]) / 60.0, 1) if p0 else None,
            "costUsd30d": round(float(p0_cost), 2) if p0_cost is not None else None,
            "monthlyUsd": round(float(p0_cost) * 730.0 / 720.0, 2) if p0_cost is not None else None,
        },
        "p2": {
            "availabilityPct": round(float(p2["availability"]) * 100.0, 3) if p2 else None,
            "violationMinutes": round(float(p2["violation_seconds"]) / 60.0, 1) if p2 else None,
            "costUsd30d": round(float(p2_cost), 2) if p2_cost is not None else None,
            "monthlyUsd": round(float(p2_cost) * 730.0 / 720.0, 2) if p2_cost is not None else None,
        },
    }


def _extract_exploratory_comparison(results_dir: Path, report_dir: Path) -> dict[str, Any]:
    candidates = [
        results_dir / "p3plus_v2.json",
        results_dir / "phase1_v2.json",
        report_dir / "optimised" / "summary.json",
    ]
    for path in candidates:
        data = _read_json(path)
        if data is None:
            continue
        return {
            "available": True,
            "label": "exploratory",
            "source": path.as_posix(),
            "budgetMinutes": DEFAULT_BUDGET_MINUTES,
            "data": data,
        }
    return {
        "available": False,
        "label": "exploratory",
        "missing": [p.as_posix() for p in candidates],
        "budgetMinutes": DEFAULT_BUDGET_MINUTES,
    }


def load_summary_payload(
    results_dir: Path,
    report_dir: Path,
    allow_actions: bool = False,
) -> dict[str, Any]:
    """Assemble official comparison, exploratory panel, cluster checks, and reference costs."""

    official = _extract_official_comparison(results_dir, report_dir)
    exploratory = _extract_exploratory_comparison(results_dir, report_dir)
    g3 = _read_json(results_dir / "g3_soak_summary.json")
    g4 = _read_json(results_dir / "g4_summary.json")
    h4 = _read_json(results_dir / "h4_abrupt_summary.json")
    milp = _read_json(results_dir / "milp_gap.json")
    spend = _read_json(results_dir / "spend_report.json")

    return {
        "allowActions": allow_actions,
        "official": official,
        "exploratory": exploratory,
        "clusterEvidence": {
            "g3Soak": g3,
            "g4Drain": g4,
            "h4Abrupt": h4,
            "milpGap": milp,
        },
        "referenceScenario": {
            "spendReport": spend,
            "p0MonthlyUsd": official.get("p0", {}).get("monthlyUsd")
            if official.get("available")
            else None,
            "p1MonthlyUsd": official.get("p1", {}).get("monthlyUsd")
            if official.get("available")
            else None,
            "p2MonthlyUsd": official.get("p2", {}).get("monthlyUsd")
            if official.get("available")
            else None,
            "p3MonthlyUsd": official.get("p3", {}).get("monthlyUsd")
            if official.get("available")
            else None,
        },
    }


def load_regimes_payload(results_dir: Path) -> dict[str, Any]:
    """Read precomputed regime breakdown from ``experiments/results/a2_regimes.json``."""

    path = results_dir / "a2_regimes.json"
    data = _read_json(path)
    if data is None:
        return {
            "available": False,
            "missing": path.as_posix(),
            "regimes": [],
        }

    regimes: list[dict[str, Any]] = []
    raw_regimes = data.get("regimes", data)
    if isinstance(raw_regimes, dict):
        for name in ("low", "normal", "peak"):
            entry = raw_regimes.get(name)
            if not isinstance(entry, dict):
                continue
            p1_cph = entry.get("p1_cost_per_hour") or entry.get("p1CostPerHour")
            p3_cph = entry.get("p3_cost_per_hour") or entry.get("p3CostPerHour")
            pct_change = entry.get("cost_change_pct_vs_p1") or entry.get("costChangePctVsP1")
            if pct_change is None and p1_cph and p3_cph is not None:
                pct_change = round((float(p3_cph) - float(p1_cph)) / float(p1_cph) * 100.0, 1)
            regimes.append(
                {
                    "name": name,
                    "sharePct": entry.get("share_pct") or entry.get("sharePct"),
                    "demandVcpu": entry.get("mean_demand_vcpu") or entry.get("demandVcpu"),
                    "p1CapacityVcpu": entry.get("p1_capacity_vcpu") or entry.get("p1CapacityVcpu"),
                    "p3OnDemandVcpu": entry.get("p3_on_demand_vcpu") or entry.get("p3OnDemandVcpu"),
                    "p3SpotVcpu": entry.get("p3_spot_vcpu") or entry.get("p3SpotVcpu"),
                    "p3CapacityVcpu": entry.get("p3_capacity_vcpu") or entry.get("p3CapacityVcpu"),
                    "costChangePctVsP1": pct_change,
                    "p1CostPerHourUsd": p1_cph,
                    "p3CostPerHourUsd": p3_cph,
                }
            )
    elif isinstance(raw_regimes, list):
        regimes = [r for r in raw_regimes if isinstance(r, dict)]

    return {
        "available": True,
        "source": path.as_posix(),
        "regimes": regimes,
        "raw": data,
    }


def _extract_sweep_from_report(report_summary: dict[str, Any]) -> list[dict[str, Any]]:
    primary = report_summary.get("primary") or {}
    savings = primary.get("savings") or {}
    points: dict[int, dict[str, Any]] = {}
    for row in savings:
        if not isinstance(row, dict):
            continue
        interruption = row.get("interruption")
        discount = row.get("discount")
        saving_mean = (row.get("saving") or {}).get("mean")
        if discount is None or saving_mean is None:
            continue
        if interruption not in (None, "independent", "correlated"):
            continue
        pct = round(float(discount) * 100)
        entry = points.setdefault(
            pct,
            {
                "discountPct": pct,
                "computeSavingPct": None,
                "allInSavingPct": None,
                "interruption": interruption,
            },
        )
        # Prefer independent for the baseline curve if both are present.
        if entry["computeSavingPct"] is None or interruption == "independent":
            entry["computeSavingPct"] = round(float(saving_mean) * 100.0, 2)
            entry["interruption"] = interruption
    return [points[k] for k in sorted(points)]


def _extract_sweep_from_economics(econ: dict[str, Any]) -> list[dict[str, Any]]:
    rows = econ.get("discount_sensitivity") or econ.get("sensitivity") or []
    points: list[dict[str, Any]] = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            discount = row.get("discount_pct") or row.get("discountPct") or row.get("discount")
            if discount is None:
                continue
            pct = float(discount)
            if pct <= 1.0:
                pct *= 100.0
            compute_pct = row.get("compute_saving_pct") or row.get("computeSavingPct")
            all_in_pct = row.get("all_in_saving_pct") or row.get("allInSavingPct")
            points.append(
                {
                    "discountPct": round(pct),
                    "computeSavingPct": compute_pct,
                    "allInSavingPct": all_in_pct,
                }
            )
    return sorted(points, key=lambda item: item["discountPct"])


def load_sweep_payload(results_dir: Path, report_dir: Path) -> dict[str, Any]:
    """Read precomputed discount sensitivity (40-80%) only; perform no new modelling."""

    report_path = report_dir / "summary.json"
    econ_path = results_dir / "a2_economics.json"
    report_summary = _read_json(report_path)
    econ = _read_json(econ_path)

    points: list[dict[str, Any]] = []
    sources: list[str] = []
    if econ is not None:
        points = _extract_sweep_from_economics(econ)
        if points:
            sources.append(econ_path.as_posix())
    if not points and report_summary is not None:
        points = _extract_sweep_from_report(report_summary)
        if points:
            sources.append(report_path.as_posix())

    missing: list[str] = []
    if report_summary is None:
        missing.append(report_path.as_posix())
    if econ is None:
        missing.append(econ_path.as_posix())

    return {
        "available": bool(points),
        "sources": sources,
        "missing": missing,
        "points": points,
        "markers": {
            "allInBreakEvenPct": ALL_IN_BREAKEVEN_DISCOUNT_PCT,
            "target30ComputeDiscountPct": TARGET_30_COMPUTE_DISCOUNT_PCT,
        },
    }


@dataclass
class DashboardConfig:
    runs_path: Path
    results_dir: Path
    report_dir: Path
    ui_dir: Path
    repo_root: Path
    allow_actions: bool = False


def run_reclaim_action(cfg: DashboardConfig) -> tuple[HTTPStatus, dict[str, Any]]:
    """Run ``scripts/inject_reclaim.py --pool spot-a --notice 60`` if enabled."""

    if not cfg.allow_actions:
        return (
            HTTPStatus.FORBIDDEN,
            {
                "ok": False,
                "error": "Actions are disabled. Restart ui/serve.py with --allow-actions.",
            },
        )

    before_ticks = load_ticks_payload(cfg.runs_path, cfg.results_dir)
    before_last = before_ticks["ticks"][-1] if before_ticks["ticks"] else None
    script = cfg.repo_root / "scripts" / "inject_reclaim.py"
    if not script.is_file():
        return (
            HTTPStatus.INTERNAL_SERVER_ERROR,
            {"ok": False, "error": f"Missing script: {script.as_posix()}"},
        )

    proc = subprocess.run(
        [sys.executable, str(script), "--pool", "spot-a", "--notice", "60"],
        cwd=str(cfg.repo_root),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    after_ticks = load_ticks_payload(cfg.runs_path, cfg.results_dir)
    after_last = after_ticks["ticks"][-1] if after_ticks["ticks"] else None

    g4 = _read_json(cfg.results_dir / "g4_summary.json")
    requests_lost = None
    if after_last is not None:
        served = (after_last.get("inputs") or {}).get("servedFraction")
        if served is not None:
            requests_lost = round(max(0.0, (1.0 - float(served)) * 100.0), 4)

    return (
        HTTPStatus.OK if proc.returncode == 0 else HTTPStatus.BAD_GATEWAY,
        {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
            "beforeCapacityVcpu": (
                before_last["derived"]["totalCapacityVcpu"] if before_last else None
            ),
            "afterCapacityVcpu": (
                after_last["derived"]["totalCapacityVcpu"] if after_last else None
            ),
            "beforePoolVcpu": (before_last.get("inputs") or {}).get("capacityByPool")
            if before_last
            else None,
            "afterPoolVcpu": (after_last.get("inputs") or {}).get("capacityByPool")
            if after_last
            else None,
            "requestsLostPct": requests_lost,
            "gracefulDrainReference": (g4 or {}).get("measurements"),
        },
    )


def dispatch_get(cfg: DashboardConfig, raw_path: str) -> tuple[HTTPStatus, str, bytes]:
    """Route a GET request and return ``(status, content_type, body_bytes)``."""

    parsed = urlparse(raw_path)
    path = parsed.path
    query = parse_qs(parsed.query)

    if path in {"/", "/index.html"}:
        index_path = cfg.ui_dir / "index.html"
        if not index_path.is_file():
            return HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", b"ui/index.html not found"
        return HTTPStatus.OK, "text/html; charset=utf-8", index_path.read_bytes()

    if path == "/api/ticks":
        after = int(query.get("after", ["0"])[0] or 0)
        limit_raw = query.get("limit", [None])[0]
        limit = int(limit_raw) if limit_raw is not None else None
        payload = load_ticks_payload(cfg.runs_path, cfg.results_dir, after=after, limit=limit)
        return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    if path == "/api/summary":
        payload = load_summary_payload(
            cfg.results_dir, cfg.report_dir, allow_actions=cfg.allow_actions
        )
        return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    if path == "/api/regimes":
        payload = load_regimes_payload(cfg.results_dir)
        return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    if path == "/api/sweep":
        payload = load_sweep_payload(cfg.results_dir, cfg.report_dir)
        return HTTPStatus.OK, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

    payload = {"error": f"Unknown endpoint: {path}"}
    return (
        HTTPStatus.NOT_FOUND,
        "application/json; charset=utf-8",
        json.dumps(payload).encode("utf-8"),
    )


def dispatch_post(cfg: DashboardConfig, raw_path: str) -> tuple[HTTPStatus, str, bytes]:
    """Route a POST request and return ``(status, content_type, body_bytes)``."""

    path = urlparse(raw_path).path
    if path == "/api/actions/reclaim":
        status, payload = run_reclaim_action(cfg)
    else:
        status, payload = HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"}
    return status, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")


def make_handler(cfg: DashboardConfig) -> type[BaseHTTPRequestHandler]:
    class DashboardHandler(BaseHTTPRequestHandler):
        def _write(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if content_type.startswith("application/json"):
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            self._write(*dispatch_get(cfg, self.path))

        def do_POST(self) -> None:  # noqa: N802 - http.server API
            self._write(*dispatch_post(cfg, self.path))

        def log_message(self, format: str, *args: Any) -> None:
            return

    return DashboardHandler


def build_server(
    cfg: DashboardConfig, host: str = "127.0.0.1", port: int = 8080
) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(cfg))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only dashboard server for spothedge.")
    parser.add_argument("--runs", default="experiments/runs/demo")
    parser.add_argument("--results", default="experiments/results")
    parser.add_argument("--report", default="report")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument(
        "--allow-actions",
        action="store_true",
        help="Enable POST /api/actions/reclaim to run scripts/inject_reclaim.py",
    )
    args = parser.parse_args(argv)

    ui_dir = Path(__file__).resolve().parent
    repo_root = ui_dir.parent
    cfg = DashboardConfig(
        runs_path=Path(args.runs),
        results_dir=Path(args.results),
        report_dir=Path(args.report),
        ui_dir=ui_dir,
        repo_root=repo_root,
        allow_actions=bool(args.allow_actions),
    )
    server = build_server(cfg, host=args.host, port=args.port)
    mode = "on" if cfg.allow_actions else "off"
    print(f"spothedge UI serving http://{args.host}:{args.port} (actions={mode})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
