"""Build the comprehensive final report with every screenshot, animation and stat.

Reads the generated M5 matrix report (``report/``), the live T3 evidence
(``experiments/results/t3_*``), the committed gate results and the A2 economics
tables, then writes:

* ``docs/report/final-report.md`` — one document with all stats, tables, figures,
  live charts, screenshots and animated GIFs;
* ``docs/report/final-report.html`` — a styled standalone HTML rendering;
* ``docs/report/figures/`` — the six matrix figures copied from ``report/``;
* ``docs/report/assets/`` — charts, screenshots and animations.

Run after ``make matrix && make report``:

    python scripts/build_final_report.py
"""

# ruff: noqa: E501

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "experiments" / "results"
RUNS = ROOT / "experiments" / "runs" / "m5"
REPORT = ROOT / "report"
OUT = ROOT / "docs" / "report"
ASSETS = OUT / "assets"
FIGURES = OUT / "figures"

OD = "#e07b39"
SPOT = "#2f6fb0"
RED = "#c0392b"
GREEN = "#2a9d8f"
DARK = "#264653"
GREY = "#8d99ae"

SCENARIOS = ("low", "normal", "peak")


def load_json(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def style_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color="#e5e7eb", linewidth=0.7)
    ax.set_axisbelow(True)


def save_fig(fig, path: Path, dpi: int = 130) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    return path


def fig_to_pil(fig, dpi: int = 100) -> Image.Image:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight")
    buf.seek(0)
    img = Image.open(buf).convert("RGB")
    plt.close(fig)
    return img


def save_gif(frames: list[Image.Image], path: Path, duration: int = 140) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not frames:
        raise ValueError(f"no frames for {path}")
    # Quantise to a shared adaptive palette to keep the GIF small.
    base = frames[0].quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    converted = [base] + [f.quantize(palette=base, dither=Image.Dither.NONE) for f in frames[1:]]
    converted[0].save(
        path,
        save_all=True,
        append_images=converted[1:],
        duration=duration,
        loop=0,
        optimize=True,
    )
    return path


# --------------------------------------------------------------------- charts


def chart_t3_elasticity(payload: dict) -> Path:
    by = {s["scenario"]: s for s in payload["scenarios"]}
    labels = list(SCENARIOS)
    fig, axes = plt.subplots(2, 2, figsize=(11, 7))
    fig.suptitle(
        "T3 live elasticity on kind: low / normal / peak demand", fontsize=13, weight="bold"
    )

    ax = axes[0][0]
    target = [by[n]["target_rps"] for n in labels]
    achieved = [by[n]["load_generator"]["achieved_rps"] for n in labels]
    x = np.arange(len(labels))
    ax.bar(x - 0.2, target, 0.38, label="target rps", color=GREY)
    ax.bar(x + 0.2, achieved, 0.38, label="achieved rps", color=SPOT)
    ax.set_xticks(x, labels)
    ax.set_ylabel("requests / second")
    ax.set_title("Throughput (0 failures in all scenarios)")
    ax.legend(fontsize=8)
    style_axes(ax)

    ax = axes[0][1]
    mean = [by[n]["load_generator"]["mean_ms"] for n in labels]
    p95 = [by[n]["load_generator"]["p95_ms"] for n in labels]
    p99 = [by[n]["load_generator"]["p99_ms"] for n in labels]
    ax.plot(x, mean, "o-", label="mean", color=SPOT)
    ax.plot(x, p95, "s-", label="p95", color=OD)
    ax.plot(x, p99, "^-", label="p99", color=DARK)
    ax.axhline(150, color=RED, linestyle="--", linewidth=1.2, label="SLO p95 150 ms")
    ax.set_xticks(x, labels)
    ax.set_ylabel("latency (ms)")
    ax.set_title("Response time vs 150 ms p95 SLO")
    ax.legend(fontsize=8)
    style_axes(ax)

    ax = axes[1][0]
    cores = [by[n]["resources"]["node_cpu_cores_mean"] for n in labels]
    util = [by[n]["resources"]["node_cpu_utilization_pct_of_pod_limit"] for n in labels]
    ax.bar(x, cores, color=GREEN, width=0.55)
    ax.set_xticks(x, labels)
    ax.set_ylabel("CPU cores used (mean)")
    ax.set_title("Node CPU used and % of configured pod CPU limit")
    for i, (c, u) in enumerate(zip(cores, util, strict=True)):
        ax.text(i, c + 0.04, f"{c:.2f} cores\n{u:.1f}% of limit", ha="center", fontsize=8)
    style_axes(ax)

    ax = axes[1][1]
    pods = [by[n]["deployment"]["running_pods"] for n in labels]
    rss = [by[n]["resources"]["pod_memory_rss_mib_mean"] for n in labels]
    ax.bar(x, pods, color=OD, width=0.55, label="running pods")
    ax.set_xticks(x, labels)
    ax.set_ylabel("running app pods")
    ax.set_title("Manual pod scaling and per-pod RSS")
    for i, (p, m) in enumerate(zip(pods, rss, strict=True)):
        ax.text(i, p + 0.1, f"{p} pods\n{m:.1f} MiB RSS", ha="center", fontsize=8)
    style_axes(ax)
    return save_fig(fig, ASSETS / "chart-t3-elasticity.png")


def chart_t3_ops(payload: dict) -> Path:
    by = {s["scenario"]: s for s in payload["scenarios"]}
    labels = list(by)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    fig.suptitle(
        "T3 live operational feasibility (50 rps, 3,000 requests each)", fontsize=12, weight="bold"
    )
    x = np.arange(len(labels))

    ax = axes[0]
    p95 = [by[n]["load"]["p95_ms"] for n in labels]
    p99 = [by[n]["load"]["p99_ms"] for n in labels]
    ax.bar(x - 0.18, p95, 0.34, label="p95", color=SPOT)
    ax.bar(x + 0.18, p99, 0.34, label="p99", color=OD)
    ax.axhline(150, color=RED, linestyle="--", linewidth=1.2, label="SLO p95 150 ms")
    ax.set_xticks(x, [s.replace("-", "\n") for s in labels])
    ax.set_ylabel("latency (ms)")
    ax.set_title("Latency during the change")
    ax.legend(fontsize=8)
    style_axes(ax)

    ax = axes[1]
    requests = [by[n]["load"]["requests"] for n in labels]
    failures = [by[n]["load"]["failures"] for n in labels]
    duration = [by[n].get("drain_seconds", by[n].get("rollout_seconds")) for n in labels]
    ax.bar(x, requests, color=GREEN, width=0.55)
    ax.set_xticks(x, [s.replace("-", "\n") for s in labels])
    ax.set_ylabel("requests")
    ax.set_title("Requests processed (failures labelled)")
    for i, (r, f, d) in enumerate(zip(requests, failures, duration, strict=True)):
        ax.text(
            i, r * 0.5, f"failures: {f}\nduration: {d}s", ha="center", fontsize=8, color="white"
        )
    style_axes(ax)
    return save_fig(fig, ASSETS / "chart-t3-ops.png")


def chart_economics() -> Path:
    econ = load_json(RESULTS / "a2_economics.json")
    rows = econ["discount_sensitivity"]
    x = [r["discount_pct"] for r in rows]
    compute = [r["compute_saving_pct"] for r in rows]
    all_in = [r["all_in_saving_pct"] for r in rows]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.plot(x, compute, "o-", color=SPOT, linewidth=2, label="compute saving vs P1 (%)")
    ax.plot(x, all_in, "s-", color=OD, linewidth=2, label="all-in net saving vs P1 (%)")
    ax.axhline(0, color="#374151", linewidth=0.8)
    ax.axvline(52.1, color=OD, linestyle=":", linewidth=1.2, label="all-in break-even 52.1 %")
    ax.axvline(68.4, color=SPOT, linestyle=":", linewidth=1.2, label="30 % compute target 68.4 %")
    ax.set_xlabel("spot discount (%)")
    ax.set_ylabel("saving vs P1 (%)")
    ax.set_title("Assignment 2 economics: spot-discount sensitivity")
    ax.legend(fontsize=8, loc="lower right")
    style_axes(ax)
    return save_fig(fig, ASSETS / "chart-economics.png")


def chart_policy_costs() -> Path:
    names = ("P0", "P1", "P2", "P3")
    files = (
        "baseline_p0.json",
        "baseline_p1.json",
        "baseline_p2.json",
        "hedged_p3.json",
    )
    rows = [load_json(RESULTS / f) for f in files]
    monthly = [r["cost_usd"] * 730.0 / 720.0 for r in rows]
    viol = [r["violation_seconds"] / 60.0 for r in rows]
    avail = [r["availability"] * 100.0 for r in rows]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    fig.suptitle("Policy comparison on the reference 30-day trace", fontsize=12, weight="bold")
    x = np.arange(len(names))
    ax = axes[0]
    ax.bar(x, monthly, color=[GREY, SPOT, OD, GREEN])
    ax.set_xticks(x, names)
    ax.set_ylabel("monthly equivalent cost (USD)")
    ax.set_title("Monthly compute cost (730 h)")
    for i, m in enumerate(monthly):
        ax.text(i, m + 60, f"${m:,.0f}", ha="center", fontsize=8)
    style_axes(ax)
    ax = axes[1]
    ax.bar(x, viol, color=[GREY, SPOT, OD, GREEN])
    ax.set_xticks(x, names)
    ax.set_ylabel("SLO violation minutes / month")
    ax.set_title("Violation minutes (budget 43.2 min; availability labels)")
    for i, (v, a) in enumerate(zip(viol, avail, strict=True)):
        ax.text(i, v + max(viol) * 0.03, f"{v:.0f} min\n{a:.3f}%", ha="center", fontsize=8)
    style_axes(ax)
    return save_fig(fig, ASSETS / "chart-policy-costs.png")


# ----------------------------------------------------------------- animations


def anim_elasticity(payload: dict) -> Path:
    by = {s["scenario"]: s for s in payload["scenarios"]}
    frames: list[Image.Image] = []
    steps_per = 10
    for idx, name in enumerate(SCENARIOS):
        s = by[name]
        final = {
            "throughput": s["load_generator"]["achieved_rps"],
            "p95": s["load_generator"]["p95_ms"],
            "cores": s["resources"]["node_cpu_cores_mean"],
            "pods": s["deployment"]["running_pods"],
        }
        for step in range(1, steps_per + 1):
            frac = step / steps_per
            fig, axes = plt.subplots(1, 3, figsize=(10, 3.6))
            fig.suptitle(
                f"T3 live elasticity — scenario: {name.upper()} "
                f"({s['target_rps']:.0f} rps target, 0 failures)",
                fontsize=11,
                weight="bold",
            )
            labels = list(SCENARIOS)
            values = []
            for n in labels:
                if SCENARIOS.index(n) < idx:
                    values.append(
                        (
                            by[n]["load_generator"]["achieved_rps"],
                            by[n]["load_generator"]["p95_ms"],
                            by[n]["resources"]["node_cpu_cores_mean"],
                        )
                    )
                elif n == name:
                    values.append(
                        (
                            final["throughput"] * frac,
                            final["p95"] * frac,
                            final["cores"] * frac,
                        )
                    )
                else:
                    values.append((0.0, 0.0, 0.0))
            x = np.arange(len(labels))
            specs = [
                ("achieved rps", 0, 280, SPOT, "{:.1f}"),
                ("p95 latency (ms)", 1, 160, OD, "{:.1f}"),
                ("CPU cores used", 2, 2.4, GREEN, "{:.2f}"),
            ]
            for ax, (title, k, ymax, color, fmt) in zip(axes, specs, strict=True):
                vals = [v[k] for v in values]
                ax.bar(x, vals, color=[color if i <= idx else "#e5e7eb" for i in range(3)])
                ax.set_ylim(0, ymax)
                ax.set_xticks(x, labels)
                ax.set_title(title, fontsize=9)
                if k == 1:
                    ax.axhline(150, color=RED, linestyle="--", linewidth=1)
                for i, v in enumerate(vals):
                    if v > 0:
                        ax.text(i, v + ymax * 0.02, fmt.format(v), ha="center", fontsize=8)
                style_axes(ax)
            frames.append(fig_to_pil(fig, dpi=90))
    # Hold the final frame a little longer.
    frames.extend([frames[-1]] * 8)
    return save_gif(frames, ASSETS / "anim-t3-elasticity.gif", duration=120)


def anim_correlated_event() -> Path | None:
    series_path = RUNS / "exemplar" / "timeseries.csv.gz"
    if not series_path.exists():
        return None
    series = pd.read_csv(series_path)
    if series["reclaims"].max() > 0:
        centre = float(series.loc[series["reclaims"].idxmax(), "t"])
    else:
        centre = float(series.loc[series["demand_vcpu"].idxmax(), "t"])
    half = 3 * 3600.0
    window = series[(series["t"] >= centre - half) & (series["t"] <= centre + half)].copy()
    window["minutes"] = (window["t"] - centre) / 60.0
    window = window.reset_index(drop=True)
    if window.empty:
        return None
    frames: list[Image.Image] = []
    n = len(window)
    frame_count = 48
    # Build indices that grow from the start to the end of the window.
    indices = sorted(
        set(int(round(i * (n - 1) / (frame_count - 1))) + 1 for i in range(frame_count))
    )
    for end in indices:
        sub = window.iloc[:end]
        fig, (top, bottom) = plt.subplots(
            2, 1, figsize=(9.5, 5.2), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
        )
        fig.suptitle(
            "Correlated spot event (exemplar: P3, seed 3, q=1/3, 3 h window)",
            fontsize=11,
            weight="bold",
        )
        x = sub["minutes"]
        od = sub["capacity_on_demand_vcpu"]
        spot = sub["capacity_spot_vcpu"]
        pending = sub["capacity_pending_vcpu"]
        top.stackplot(
            x,
            od,
            spot,
            pending,
            colors=[OD, SPOT, "#a8c5e2"],
            labels=["on-demand", "spot", "pending"],
            alpha=0.9,
        )
        top.plot(x, sub["demand_vcpu"], color="#111827", linewidth=2, label="demand")
        for minute in x[sub["reclaims"] > 0]:
            top.axvline(minute, color=RED, alpha=0.25, linewidth=0.8)
        top.set_ylabel("vCPU")
        top.set_ylim(0, max(200, float(window["demand_vcpu"].max()) * 1.35))
        top.legend(fontsize=7, loc="upper right", ncol=4)
        style_axes(top)
        bottom.plot(x, sub["p95_ms"].clip(upper=1000), color=GREEN, linewidth=1.6)
        bottom.axhline(150, color=RED, linestyle="--", linewidth=1, label="p95 SLO 150 ms")
        bottom.set_ylabel("p95 (ms)")
        bottom.set_xlabel("minutes around the largest reclaim event")
        bottom.set_xlim(window["minutes"].min(), window["minutes"].max())
        bottom.set_ylim(0, max(200, min(1000, float(window["p95_ms"].max()) * 1.1)))
        bottom.legend(fontsize=7, loc="upper right")
        style_axes(bottom)
        frames.append(fig_to_pil(fig, dpi=90))
    frames.extend([frames[-1]] * 10)
    return save_gif(frames, ASSETS / "anim-correlated-event.gif", duration=130)


# ---------------------------------------------------------------- markdown


def md_table(headers: list[str], rows: list[list[str]], align: list[str] | None = None) -> str:
    align = align or ["---"] * len(headers)
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(align) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def fmt_num(value, digits: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:,.{digits}f}"
    return f"{value:,}"


def build_markdown() -> str:
    summary_path = REPORT / "summary.md"
    summary_json_path = REPORT / "summary.json"
    if not summary_path.exists() or not summary_json_path.exists():
        raise SystemExit(f"missing {summary_path}; run `make matrix && make report` first")
    matrix_summary = load_json(summary_json_path)
    matrix_md = summary_path.read_text(encoding="utf-8")
    elasticity = load_json(RESULTS / "t3_elasticity.json")
    ops = load_json(RESULTS / "t3_ops_feasibility.json")
    assumptions = load_json(RESULTS / "t3_assumptions.json")
    econ = load_json(RESULTS / "a2_economics.json")
    by_el = {s["scenario"]: s for s in elasticity["scenarios"]}
    by_ops = {s["scenario"]: s for s in ops["scenarios"]}
    gates = {
        "g2": load_json(RESULTS / "g2_comparison.json"),
        "g3": load_json(RESULTS / "g3_soak_summary.json"),
        "g4": load_json(RESULTS / "g4_summary.json"),
        "h4": load_json(RESULTS / "h4_abrupt_summary.json"),
        "milp": load_json(RESULTS / "milp_gap.json"),
        "spend": load_json(RESULTS / "spend_report.json"),
    }

    lines: list[str] = []
    lines += [
        "# Spot-Hedged Elastic Orchestrator — Final Report (Deliverable 3)",
        "",
        "**SE-315 Cloud Computing — Track A: Solutions for Cloud**  ",
        "**Team:** Amina Nauman (505389), Bilal Ahmad (501603), Mahnoor Amjad (503202), Rabia Ashfaq (501656)",
        "",
        "This report bundles the complete Deliverable 3 evidence: the generated M5",
        "matrix report and figures, the live T3 kind experiments (workload/elasticity,",
        "graceful drain, rolling update), the KWOK controller demonstration, the",
        "economic validation, every gate result, screenshots and animated visualisations.",
        "",
        "> **Honesty note.** Where a pre-registered target is missed it is shown as",
        "> missed (e.g. H1 at 65 % discount: 26.2 % vs 30 %; A3: 58–60 violation minutes",
        "> vs the 43.2-minute budget). P3+ v2 is exploratory and is not presented as",
        "> confirmed. No live AWS run was attempted; actual cloud spend is $0.00.",
        "",
        "## 0. At a glance",
        "",
    ]
    at_a_glance = [
        ["M5 matrix cells", f"{matrix_summary.get('cells', 2820):,}", "0 errors; resumable runner"],
        [
            "P3 vs P1 compute saving at 65 % discount",
            "**26.2 %**",
            "20-seed paired: 26.15 % ± 0.01 pp",
        ],
        ["Discount where 30 % is reached", "**68.4 %**", "H2; A1 continuous estimate was ~61 %"],
        ["P3 request-weighted availability", "**99.978 %**", "P1: 99.745 %"],
        [
            "P3 SLO violation minutes",
            "**58–60 min/month**",
            "Budget 43.2 → A3 fails; P1: 1,224 min",
        ],
        ["P3 monthly node cost", "**$1,969.17**", "P1: $2,667.01; P0: $5,139.20; P2: $1,534.08"],
        [
            "Live T3 low/normal/peak",
            "**0 failures**",
            "p95 47.25 / 24.36 / 19.51 ms at 20/100/250 rps",
        ],
        ["Graceful drain / rolling update", "**0 / 3,000 failures each**", "p95 30.36 / 20.51 ms"],
        ["Abrupt node kill", "**10 / 10 / 10 lost**", "Little's-law prediction 7.8–8.9"],
        [
            "G3 2-hour KWOK soak",
            "**719 / 719 records**",
            "3/3 reclaims drained; 682/682 replays identical; 37 fail-static ticks",
        ],
        [
            "Actual cloud spend",
            "**$0.00**",
            "modelled live 3-worker topology $0.372/h ($271.56/month)",
        ],
        [
            "Verification",
            "**143 tests passed**",
            "ruff clean; verify.py PASSED; clean-clone check PASSED",
        ],
    ]
    lines.append(md_table(["Metric", "Value", "Qualification"], at_a_glance))
    lines += [
        "",
        "## 1. What was built (implementation overview)",
        "",
        "- **T1 simulator:** deterministic time-stepped engine, policies P0–P3 (+ exploratory",
        "  P3+ v2), interruption models I1–I4, 2,820-cell matrix runner, report/figures builder.",
        "- **T2 control plane:** `HedgedService` CRD, `ControllerRuntime`, kopf operator,",
        "  KWOK node actuator, Karpenter NodeClaim actuator, EventBridge/SQS consumer,",
        "  replayable decision records, fail-static, manual on-demand override.",
        "- **T3 data plane:** kind cluster (1 control plane + on-demand / spot-a / spot-b",
        "  workers), FastAPI reference service, Service + headless Service, PDB",
        "  `minAvailable=3`, readiness probes + preStop hook, in-cluster load generator,",
        "  Prometheus exporter, Grafana dashboards, OpenCost parser.",
        "- **Demo UI:** read-only dashboard over decision logs and result JSON.",
        "- **Economics:** Assignment 2 customer/vendor/provider model + live assumption",
        "  measurements and modelled cost of the local topology.",
        "",
        "## 2. Live T3 workload and elasticity experiment",
        "",
        "Run today on kind (`scripts/elasticity_experiment.py`): 30 s per scenario through",
        "`Service/checkout`, in-cluster load generator with 20 workers, manual scale of",
        "`svc-spot` 1 → 2 → 4 replicas (3 → 4 → 6 app pods). Node CPU from `docker stats`;",
        "pod memory from `/proc/1/status` RSS (metrics-server is not installed on kind).",
        "",
    ]
    el_rows = []
    for name in SCENARIOS:
        s = by_el[name]
        lg = s["load_generator"]
        dep = s["deployment"]
        res = s["resources"]
        cost = s["cost_estimate"]
        el_rows.append(
            [
                name.capitalize(),
                f"{s['target_rps']:.0f}",
                f"{lg['achieved_rps']}",
                f"{lg['requests']:,}",
                str(lg["failures"]),
                f"{lg['mean_ms']}",
                f"**{lg['p95_ms']}**",
                f"{lg['p99_ms']}",
                str(dep["running_pods"]),
                f"{res['node_cpu_cores_mean']} ({res['node_cpu_utilization_pct_of_pod_limit']} %)",
                f"{res['pod_memory_rss_mib_mean']}",
                f"${cost['cluster_usd_per_hour']:.3f}",
                f"${cost['usd_per_million_requests']:.3f}",
            ]
        )
    lines.append(
        md_table(
            [
                "Scenario",
                "Target rps",
                "Achieved rps",
                "Requests",
                "Failures",
                "Mean ms",
                "p95 ms",
                "p99 ms",
                "Pods",
                "CPU cores (% pod limit)",
                "Pod RSS MiB",
                "Cost $/h",
                "$/M req",
            ],
            el_rows,
        )
    )
    lines += [
        "",
        f"Little's-law concurrency: low {by_el['low']['load_generator']['little_law_concurrency']}, "
        f"normal {by_el['normal']['load_generator']['little_law_concurrency']}, "
        f"peak {by_el['peak']['load_generator']['little_law_concurrency']} concurrent requests. "
        f"Worker memory (mean per worker): low {by_el['low']['resources']['node_memory_mib_mean_per_worker']} MiB, "
        f"normal {by_el['normal']['resources']['node_memory_mib_mean_per_worker']} MiB, "
        f"peak {by_el['peak']['resources']['node_memory_mib_mean_per_worker']} MiB. "
        f"Cleanup after peak: {elasticity['cleanup']['running_pods_after']} pods running "
        f"(scale-up released).",
        "",
        "![T3 elasticity chart](assets/chart-t3-elasticity.png)",
        "",
        "![T3 elasticity animation](assets/anim-t3-elasticity.gif)",
        "",
        "The low-load p95 (47.25 ms) is higher than normal/peak because 20 workers each send",
        "only 1 request/s and open a fresh connection per request; all scenarios remain well",
        "below the 150 ms p95 SLO. Scaling is manual in the kind demo; automatic node-level",
        "scaling is demonstrated on KWOK and in the simulator.",
        "",
        "### Animated correlated reclaim event (M5 exemplar)",
        "",
        "![Correlated event animation](assets/anim-correlated-event.gif)",
        "",
        "The animation replays the 3-hour window around the largest reclaim event of the",
        "exemplar P3 run (seed 3, q = 1/3, 65 % discount): top panel shows on-demand, spot",
        "and pending capacity against demand; bottom panel shows p95 latency against the",
        "150 ms SLO. Red vertical lines mark reclaim ticks.",
        "",
        "## 3. Live operational feasibility",
        "",
        "Run today on kind (`scripts/ops_feasibility.py`): 60 s in-cluster load at 50 rps;",
        "one infrastructure change (graceful node drain) and one software/service change",
        "(rolling restart of `svc-spot`).",
        "",
    ]
    ops_rows = []
    for name in ("graceful-drain", "rolling-update"):
        s = by_ops[name]
        lg = s["load"]
        ops_rows.append(
            [
                name,
                s["kind"],
                f"{lg['requests']:,}",
                f"**{lg['failures']}**",
                f"{lg['mean_ms']}",
                f"{lg['p95_ms']}",
                f"{lg['p99_ms']}",
                f"{lg['rps']}",
                f"{s.get('drain_seconds', s.get('rollout_seconds'))}",
                "PASS" if s["passed"] else "FAIL",
            ]
        )
    lines.append(
        md_table(
            [
                "Scenario",
                "Change",
                "Requests",
                "Failures",
                "Mean ms",
                "p95 ms",
                "p99 ms",
                "Achieved rps",
                "Change duration s",
                "Result",
            ],
            ops_rows,
        )
    )
    lines += [
        "",
        "![T3 operations chart](assets/chart-t3-ops.png)",
        "",
        "**Graceful drain details:** victim node "
        f"`{by_ops['graceful-drain']['node']}`, victim pod "
        f"`{by_ops['graceful-drain']['victim_pod']}`; pods before "
        f"{by_ops['graceful-drain']['pods_before']}, after "
        f"{by_ops['graceful-drain']['pods_after']}.",
        "",
        "**Rolling update details:** pods before "
        f"{by_ops['rolling-update']['pods_before']}, after "
        f"{by_ops['rolling-update']['pods_after']} "
        f"(replaced: {by_ops['rolling-update']['pods_replaced']}).",
        "",
        "**Earlier committed gate evidence:**",
        "",
        md_table(
            ["Gate / test", "Result", "Source"],
            [
                [
                    "G2 paired comparison",
                    f"P3 saves {gates['g2']['paired']['cost_reduction']['mean'] * 100:.2f} % vs P1",
                    "`g2_comparison.json`",
                ],
                [
                    "G3 2-hour soak",
                    f"{gates['g3']['records']}/{gates['g3']['ticks']} records, "
                    f"{len(gates['g3']['reclaims'])} reclaims, "
                    f"{gates['g3']['replay']['identical']}/{gates['g3']['replay']['records']} replays, "
                    f"{gates['g3']['fail_static_ticks']} fail-static ticks",
                    "`g3_soak_summary.json`",
                ],
                [
                    "G4 graceful drain (earlier run)",
                    "3,000 requests, 0 failures, p95 24.16 ms",
                    "`g4_summary.json`",
                ],
                [
                    "H4 abrupt node kill",
                    "10 / 10 / 10 in-flight lost vs Little's law 7.8–8.9",
                    "`h4_abrupt_summary.json`",
                ],
                [
                    "MILP gap",
                    f"single 4-vCPU {gates['milp']['packings']['single-4']['mean_ratio']:.3f}×, "
                    f"mixed 8+2 {gates['milp']['packings']['mixed-8+2']['mean_ratio']:.3f}×",
                    "`milp_gap.json`",
                ],
            ],
        ),
        "",
        "Fresh KWOK controller demonstration today (`experiments/results/controller_final_demo.log`):",
        "",
        "```text",
        (RESULTS / "controller_final_demo.log").read_text(encoding="utf-8").strip(),
        "```",
        "",
        "## 4. Measured assumptions and economic validation",
        "",
        "### 4.1 A2 assumptions vs measured live values",
        "",
    ]
    meas = assumptions["measured"]
    http_sz = meas["http_sizes"]
    img = meas["image_size"]
    startup = meas["startup_delay"]
    assumptions_rows = [
        [
            "Pod memory",
            "512 MiB requested (A2)",
            f"{by_el['normal']['resources']['pod_memory_rss_mib_mean']} MiB RSS (max 43.7 MiB)",
            "Memory not the bottleneck; A2 sizing conservative for this reference app",
        ],
        [
            "HTTP response size",
            "~2 KB per response (A2 egress estimate)",
            f"{http_sz['response_body_bytes_mean']:.0f} B body / {http_sz['response_wire_bytes_mean']:.0f} B wire",
            "A2 egress estimate is an upper bound for this tiny API",
        ],
        [
            "HTTP request size",
            "—",
            f"{http_sz['request_bytes_mean']:.0f} B wire",
            "negligible",
        ],
        [
            "Container image",
            "—",
            f"{img['mib']} MiB ({img['mb']} MB)",
            "small image pull / root-volume cost",
        ],
        [
            "Pod start-up / lead time",
            "90 s AWS lead time (simulator)",
            f"{startup['startup_seconds']} s kind scale-to-ready",
            "kind has no EC2 boot; 90 s remains the AWS planning assumption",
        ],
        [
            "Local spend",
            "—",
            "$0.00 actual; $1.82 modelled earlier session",
            "no cloud bill; cloud costs modelled from published list prices",
        ],
        [
            "Live 3-worker topology",
            "—",
            "$0.372/h ($271.56/month) modelled",
            "1 on-demand + 2 spot 4-vCPU workers + EKS $0.10/h",
        ],
    ]
    lines.append(
        md_table(
            ["Quantity", "A2 assumption", "Measured live", "Implication"],
            assumptions_rows,
        )
    )
    lines += [
        "",
        "### 4.2 Customer, vendor and provider economics",
        "",
        "![Policy costs](assets/chart-policy-costs.png)",
        "",
        "![Economics sensitivity](assets/chart-economics.png)",
        "",
        "**Discount sensitivity (A2 model, P3 official):**",
        "",
        md_table(
            ["Discount %", "Compute saving vs P1 %", "All-in net saving vs P1 %"],
            [
                [str(r["discount_pct"]), str(r["compute_saving_pct"]), str(r["all_in_saving_pct"])]
                for r in econ["discount_sensitivity"]
            ],
        ),
        "",
        "**Key economics figures (from Assignment 2, 154/154 number audit):**",
        "",
        md_table(
            ["Perspective", "Result"],
            [
                [
                    "Customer (P1 → P3)",
                    "Node cost $2,667.01 → $1,969.17/month (−26.2 %); all-in $4,345.16 → $4,028.03/month (−7.3 %, $317.13/month); cost per million requests $1.18 → $1.09",
                ],
                [
                    "Customer break-even",
                    "All-in break-even discount 52.1 %; compute-only break-even 16.7 %; 30 % compute saving reached at 68.4 %",
                ],
                [
                    "Customer regimes",
                    "P3 cost per million requests: low $1.41, normal $1.11, peak $0.82; violation minutes 2 / 6 / 6 inside regimes",
                ],
                [
                    "Vendor pricing",
                    "$99/cluster/month + 15 % of verified savings = $203.68 per reference customer; break-even 32 reference-sized clusters (19 at double size); payback ~10 months",
                ],
                [
                    "Vendor P&L",
                    "40 customers: revenue $8,147.02, profit $1,254.23, margin 15.4 %; 120 customers: profit $12,656.25, margin 51.8 %; A1 20 % share model needed 56 customers to break even",
                ],
                [
                    "Cloud provider",
                    "10,000-vCPU pool: spot profit gain $7,482.50 / $5,986.00 / $3,741.25 across low / normal / peak (≈5.5–9.2 %); cannibalisation threshold 31.6 %",
                ],
                [
                    "Live local cost",
                    "$0.00 actual spend; modelled $0.372/h ($271.56/month) for the 3-worker kind topology; $5.16 / $1.03 / $0.41 per million requests at 20 / 100 / 250 rps",
                ],
            ],
        ),
        "",
        "The full Assignment 2 economics tables are in `docs/generated-economics.md`; the",
        "number audit is in `docs/audit.md` (154/154 checks pass).",
        "",
        "## 5. Dashboard screenshot",
        "",
        "![Read-only dashboard](assets/ui-dashboard.png)",
        "",
        "The dashboard shows the live decision stream (reason codes, Eq. (1) survival",
        "terms, node plan), official P1 vs P3 comparison, discount sensitivity, demand",
        "regimes and cluster evidence. Start it with:",
        "",
        "```powershell",
        ".venv\\Scripts\\python.exe ui\\serve.py --runs experiments/runs/demo --results experiments/results --port 8080",
        "```",
        "",
        "## 6. Reproducibility and verification",
        "",
        "```powershell",
        ".venv\\Scripts\\python.exe -m spothedge doctor",
        ".venv\\Scripts\\python.exe -m pytest                 # 143 passed",
        ".venv\\Scripts\\python.exe verify.py                 # trace, fairness, determinism, regression",
        ".venv\\Scripts\\python.exe verify.py --full          # + recorded-30d reproduction",
        ".venv\\Scripts\\python.exe -m spothedge sim matrix --matrix experiments/configs/primary.yaml --out experiments/runs/m5",
        ".venv\\Scripts\\python.exe -m spothedge report build --runs experiments/runs/m5 --out report",
        ".venv\\Scripts\\python.exe scripts\\build_final_report.py",
        "```",
        "",
        "A fresh local clone of the submission commit was checked outside the working",
        "copy: `verify.py` PASSED and `pytest` 143 passed. The clean-clone check and the",
        "full gate table are in `docs/PROGRESS.md`.",
        "",
        "## 7. Limitations / what is not met",
        "",
        "- **H1 at 65 % discount not met:** 26.2 % saving vs the 30 % target; 30 % is",
        "  reached at 68.4 % discount (pre-registered H2). A1's continuous model gave",
        "  33.1 % / ~61 %; discrete packing + headroom + fair P1 baseline changed it.",
        "- **A3 violation-minute budget not met:** request-weighted availability 99.978 %",
        "  passes, but 58–60 violation minutes/month exceed 43.2. P3+ v2 (6–8 min) is",
        "  exploratory and not confirmed.",
        "- **No live AWS run (T4):** actual spend $0.00; Karpenter NodeClaim actuator and",
        "  EventBridge/SQS consumer are implemented/unit-tested but not run on AWS.",
        "- **Live OpenCost/Prometheus/Grafana stack not deployed:** manifests, exporter,",
        "  dashboards and offline OpenCost parser exist; the live stack was not run.",
        "- **T3 scale/fidelity:** 4-node laptop kind cluster, manual pod scaling,",
        "  metrics-server absent (pod RSS from `/proc`, node CPU from `docker stats`).",
        "- **kopf timer on Windows:** demo uses `scripts/run_controller.py` driving the",
        "  same `ControllerRuntime`.",
        "- **Forecast P90 coverage 79.7 % vs 90 % target; P3 churn 11,499 launches/month**",
        "  (vs 2,773 for P1); **P4 oracle not implemented**; P3+ v2 confirmatory run pending.",
        "",
        "## 8. Animations, screenshots and asset index",
        "",
        "- `assets/ui-dashboard.png` — read-only dashboard screenshot.",
        "- `assets/anim-t3-elasticity.gif` — animated live elasticity bars (low/normal/peak).",
        "- `assets/anim-correlated-event.gif` — animated 3-hour correlated reclaim event from",
        "  the exemplar P3 seed-3 q=1/3 run (capacity mix, demand, p95).",
        "- `assets/chart-t3-elasticity.png`, `chart-t3-ops.png`, `chart-economics.png`,",
        "  `chart-policy-costs.png` — live/economic summary charts.",
        "- `figures/fig_a_*` … `figures/fig_f_*` — the six generated M5 matrix figures.",
        "- `matrix-summary.md`, `matrix-summary.json` — full generated M5 report and",
        "  machine-readable summary.",
        "",
        "## 9. Full generated M5 matrix report",
        "",
        "The following is the complete `report/summary.md` generated from the 2,820-cell",
        "matrix (all tables, verdicts, failure classification and figures a–f).",
        "",
        "---",
        "",
        matrix_md,
        "",
        "---",
        "",
        "## 10. Raw statistics appendix",
        "",
        "Machine-readable files are copied alongside this report:",
        "",
        "- `matrix-summary.json` — all M5 summary statistics and verdicts.",
        "- `raw/t3_elasticity.json`, `raw/t3_ops_feasibility.json`, `raw/t3_assumptions.json`.",
        "- `raw/g2_comparison.json`, `raw/g3_soak_summary.json`, `raw/g4_summary.json`,",
        "  `raw/h4_abrupt_summary.json`, `raw/milp_gap.json`, `raw/spend_report.json`.",
        "- `raw/a2_economics.json`, `raw/a2_regimes.json`, `raw/demo_summary.json`.",
        "",
        "### Key M5 summary values (JSON)",
        "",
        "```json",
        json.dumps(
            {
                k: matrix_summary.get(k)
                for k in (
                    "cells",
                    "errors",
                    "verdicts",
                    "primary",
                    "headroom",
                    "sensitivity",
                    "ablation",
                )
                if k in matrix_summary
            },
            indent=2,
            default=str,
        )[:60000],
        "```",
        "",
        "### Full matrix summary JSON",
        "",
        "```json",
        json.dumps(matrix_summary, indent=2, default=str),
        "```",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    RAW = OUT / "raw"
    RAW.mkdir(parents=True, exist_ok=True)

    # Copy generated report figures/summary and raw result files.
    for fig in sorted((REPORT / "figures").glob("*.png")):
        shutil.copy2(fig, FIGURES / fig.name)
    shutil.copy2(REPORT / "summary.md", OUT / "matrix-summary.md")
    shutil.copy2(REPORT / "summary.json", OUT / "matrix-summary.json")
    for name in (
        "t3_elasticity.json",
        "t3_ops_feasibility.json",
        "t3_assumptions.json",
        "g2_comparison.json",
        "g3_soak_summary.json",
        "g4_summary.json",
        "h4_abrupt_summary.json",
        "milp_gap.json",
        "spend_report.json",
        "a2_economics.json",
        "a2_regimes.json",
    ):
        src = RESULTS / name
        if src.exists():
            shutil.copy2(src, RAW / name)
    demo = ROOT / "experiments" / "runs" / "demo" / "summary.json"
    if demo.exists():
        shutil.copy2(demo, RAW / "demo_summary.json")
    shot = ROOT / "docs" / "screenshots" / "ui-dashboard.png"
    if shot.exists():
        shutil.copy2(shot, ASSETS / "ui-dashboard.png")

    elasticity = load_json(RESULTS / "t3_elasticity.json")
    ops = load_json(RESULTS / "t3_ops_feasibility.json")
    print("building charts ...", flush=True)
    chart_t3_elasticity(elasticity)
    chart_t3_ops(ops)
    chart_economics()
    chart_policy_costs()
    print("building animations ...", flush=True)
    anim_elasticity(elasticity)
    anim_correlated_event()
    print("writing report ...", flush=True)
    text = build_markdown()
    (OUT / "final-report.md").write_text(text, encoding="utf-8")

    try:
        import markdown

        body = markdown.markdown(
            text,
            extensions=["tables", "fenced_code", "toc", "attr_list"],
        )
        html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spot-Hedged Elastic Orchestrator — Final Report</title>
<style>
body {{ font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; max-width: 1180px;
  margin: 2rem auto; padding: 0 1.2rem; color: #111827; line-height: 1.5; }}
h1,h2,h3 {{ color: #0f2a43; }} h1 {{ border-bottom: 3px solid #2f6fb0; padding-bottom: .4rem; }}
h2 {{ border-bottom: 1px solid #d1d5db; padding-bottom: .2rem; margin-top: 2rem; }}
table {{ border-collapse: collapse; margin: 1rem 0; width: 100%; font-size: .9rem; }}
th, td {{ border: 1px solid #d1d5db; padding: .35rem .5rem; text-align: left; vertical-align: top; }}
th {{ background: #f3f4f6; }} tr:nth-child(even) {{ background: #f9fafb; }}
code {{ background: #f3f4f6; padding: .1rem .3rem; border-radius: 4px; }}
pre {{ background: #111827; color: #e5e7eb; padding: .8rem; overflow-x: auto; border-radius: 6px; }}
pre code {{ background: transparent; color: inherit; }}
img {{ max-width: 100%; height: auto; border: 1px solid #e5e7eb; border-radius: 6px; }}
blockquote {{ border-left: 4px solid #2f6fb0; margin: 1rem 0; padding: .2rem 1rem; background: #f0f6fc; }}
</style></head><body>
{body}
</body></html>
"""
        (OUT / "final-report.html").write_text(html, encoding="utf-8")
    except ImportError:
        print("markdown package not installed; skipped HTML rendering")

    print(f"wrote {OUT / 'final-report.md'} and {OUT / 'final-report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
