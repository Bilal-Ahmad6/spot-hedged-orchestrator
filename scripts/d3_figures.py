"""Deliverable 3 figures (PDF + SVG + 300-DPI PNG) from the evidence folders.

    python scripts/d3_figures.py [--run evidence/d3_<stamp>] [--live evidence/live_t3_20261218]

Reads only evidence JSON; writes docs/figures/*.{pdf,svg,png} and
demo/data/evidence.json (the slice the animated dashboard replays).
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures"

# Validated categorical slots (dataviz reference palette, light surface), fixed order.
SPOT = "#257de0"  # slot 1 blue
OD = "#f47230"  # slot 2 orange
AQUA = "#00b894"  # slot 3 aqua
YELLOW = "#f2a600"  # slot 4
MAGENTA = "#ee7fac"  # slot 5
TEXT = "#191919"
MUTED = "#666666"
GRID = "#e6e6e6"
SURFACE = "#ffffff"
POLICY = {"p1": OD, "p3": SPOT, "p3plus2": AQUA}
POLICY_LABEL = {
    "p1": "P1 on-demand autoscaling",
    "p3": "P3 hedged",
    "p3plus2": "P3+ v2 (exploratory)",
}
REGIMES = ("low", "normal", "peak")
REGIME_LABEL = {"low": "Low", "normal": "Normal", "peak": "Peak"}

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 8.5,
        "axes.titlesize": 9,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.labelcolor": TEXT,
        "axes.edgecolor": "#bdbdbd",
        "axes.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "legend.frameon": False,
        "legend.fontsize": 8,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "text.parse_math": False,
    }
)


def save(fig, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "svg"):
        fig.savefig(OUT / f"{name}.{ext}", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote docs/figures/{name}.{{pdf,svg,png}}")


def bar_label(ax, rects, fmt="{:.0f}", pad=2, size=7.5):
    for rect in rects:
        h = rect.get_height()
        ax.annotate(
            fmt.format(h),
            (rect.get_x() + rect.get_width() / 2, rect.get_y() + h),
            xytext=(0, pad),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=size,
            color=TEXT,
        )


def rounded_bars(ax, x, heights, width, color, bottom=None, **kw):
    """Thin bars with a 2px surface gap (edge in surface colour)."""

    return ax.bar(
        x, heights, width, bottom=bottom, color=color, edgecolor=SURFACE, linewidth=1.0, **kw
    )


# ------------------------------------------------------------------ architecture


def fig_architecture() -> None:
    fig, ax = plt.subplots(figsize=(8.0, 4.9))
    ax.set_xlim(0, 100)
    ax.set_ylim(-3, 62)
    ax.axis("off")

    def box(x, y, w, h, title, body="", edge=MUTED, fill="#f7f7f7", size=7.6):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.2,rounding_size=1.0",
                linewidth=1.0,
                edgecolor=edge,
                facecolor=fill,
            )
        )
        ax.text(
            x + w / 2,
            y + h - 1.5,
            title,
            ha="center",
            va="top",
            fontsize=size,
            fontweight="bold",
            color=TEXT,
        )
        if body:
            ax.text(
                x + w / 2,
                y + h - 5.0,
                body,
                ha="center",
                va="top",
                fontsize=6.3,
                color=MUTED,
                linespacing=1.3,
            )

    def arrow(p1, p2, text="", color=MUTED, ls="-", dx=0.0, dy=0.8, ha="center"):
        ax.add_patch(
            FancyArrowPatch(
                p1, p2, arrowstyle="-|>", mutation_scale=9, color=color, linewidth=1.0, linestyle=ls
            )
        )
        if text:
            ax.text(
                (p1[0] + p2[0]) / 2 + dx,
                (p1[1] + p2[1]) / 2 + dy,
                text,
                ha=ha,
                va="bottom",
                fontsize=6.3,
                color=TEXT,
            )

    def frame(x, y, w, h, title, ls="-"):
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.2,rounding_size=1.2",
                linewidth=1.1,
                edgecolor=TEXT,
                facecolor="#fcfcfc",
                linestyle=ls,
            )
        )
        ax.text(x + 1.0, y + h - 0.6, title, fontsize=7.0, color=TEXT, fontweight="bold", va="top")

    # Left column: inputs and monitoring
    box(0.5, 45, 17, 13, "Demand signal", "trace replay or\nPrometheus req/s\n-> vCPU")
    box(0.5, 28, 17, 13, "Market inputs", "price table (65 %\nspot discount),\nreclaim notices")
    box(
        0.5,
        0.5,
        17,
        22,
        "Monitoring",
        "app /metrics\nexporter :9102\nPrometheus, Grafana\nOpenCost (spot label)\nUI dashboard",
    )
    # Control plane
    frame(21, 25, 46, 36, "Control plane: ControllerRuntime / kopf operator", ls=(0, (4, 2)))
    box(23, 42, 19.5, 13, "Forecaster", "seasonal-naive\np50 / p90, 30-min\nhorizon")
    box(
        45.5,
        42,
        19.5,
        13,
        "Hedged planner",
        "min cost s.t.\nC_od + (1-q) C_s\n>= D (1+h)",
        edge=SPOT,
        fill="#eef5fd",
    )
    box(23, 27, 19.5, 12, "Reclaim handler", "notice -> launch\nreplacement -> drain")
    box(45.5, 27, 19.5, 12, "Decision log", "1 JSONL record/tick,\nreplayable, Eq. (1)")
    # Right column
    box(
        71,
        42,
        28.5,
        16,
        "Actuators",
        "KWOK nodes (T2)\nKarpenter NodeClaim\n"
        "EventBridge/SQS (AWS path)\noverride: force on-demand",
    )
    box(80, 25, 19.5, 13, "Clients", "requests -> Service\ncheckout (kube-proxy\nload balancing)")
    # Data plane
    frame(21, 0.5, 78.5, 20, "Data plane: pods behind Service checkout (PDB, preStop, readiness)")
    box(
        23,
        2,
        23.5,
        13,
        "On-demand pool",
        "hedge floor: survives\nthe assumed spot loss q",
        edge=OD,
        fill="#fff3ec",
    )
    box(
        49,
        2,
        23.5,
        13,
        "Spot pool A",
        "reclaimable, 65 % cheaper\n<= 65 % of spot per pool",
        edge=SPOT,
        fill="#eef5fd",
    )
    box(75, 2, 23, 13, "Spot pool B", "second market for\ndiversity", edge=SPOT, fill="#eef5fd")

    arrow((17.5, 51), (23, 49), "demand", dy=1.2)
    arrow((17.5, 34), (23, 33), "notices", dy=0.9)
    arrow((42.5, 48.5), (45.5, 48.5))
    arrow((42.5, 36), (47.5, 42), "deficit", dx=3.2, dy=-2.2, ha="left")
    arrow((55.25, 42), (55.25, 39))
    arrow((65, 50), (71, 50), "plan", dy=0.8)
    arrow((75.5, 42), (75.5, 15.3), "launch /\ndrain nodes", color=TEXT, dx=-0.8, dy=4, ha="right")
    arrow((89.75, 25), (89.75, 15.3), "requests", dx=0.8, ha="left")
    arrow((23, 8), (17.5, 8), "telemetry", ls=(0, (3, 2)), dy=0.8)
    arrow((9, 22.5), (9, 28), "", ls=(0, (3, 2)))
    ax.text(9.8, 24.6, "costs, SLO", fontsize=6.3, color=TEXT, ha="left")
    ax.text(
        50,
        -2.6,
        "Solid arrows: control actions.  Dashed: telemetry.  "
        "Blue = spot capacity, orange = on-demand hedge.",
        ha="center",
        fontsize=6.5,
        color=MUTED,
    )
    save(fig, "fig01_architecture")


# ------------------------------------------------------------- live elasticity


def fig_live_elasticity(live: dict) -> None:
    s = {x["scenario"]: x for x in live["scenarios"]}
    x = range(3)
    labels = [REGIME_LABEL[r] + f"\n{s[r]['target_rps']:.0f} req/s" for r in REGIMES]
    fig, axes = plt.subplots(2, 3, figsize=(7.4, 4.6))
    fig.subplots_adjust(hspace=0.62, wspace=0.38)

    ax = axes[0, 0]
    bars = rounded_bars(
        ax, x, [s[r]["load_generator"]["achieved_rps"] for r in REGIMES], 0.55, SPOT
    )
    bar_label(ax, bars, "{:.1f}")
    ax.set_title("(a) Throughput (req/s)")
    ax.set_ylim(0, 300)

    ax = axes[0, 1]
    w = 0.26
    for i, (key, color, label) in enumerate(
        (("mean_ms", AQUA, "mean"), ("p95_ms", SPOT, "p95"), ("p99_ms", OD, "p99"))
    ):
        rounded_bars(
            ax,
            [j + (i - 1) * w for j in x],
            [s[r]["load_generator"][key] for r in REGIMES],
            w,
            color,
            label=label,
        )
    ax.axhline(150, color=TEXT, lw=0.9, ls=(0, (4, 2)))
    ax.text(2.45, 150, "SLO p95 150 ms", ha="right", va="bottom", fontsize=7, color=TEXT)
    ax.set_title("(b) Latency (ms)")
    ax.set_ylim(0, 170)
    ax.legend(
        loc="upper center", ncol=3, bbox_to_anchor=(0.5, 0.93), handlelength=1, columnspacing=0.8
    )

    ax = axes[0, 2]
    bars = rounded_bars(
        ax,
        x,
        [s[r]["resources"]["node_cpu_utilization_pct_of_pod_limit"] for r in REGIMES],
        0.55,
        SPOT,
    )
    bar_label(ax, bars, "{:.0f} %")
    ax.set_title("(c) CPU, % of pod limit")
    ax.set_ylim(0, 80)

    ax = axes[1, 0]
    bars = rounded_bars(
        ax, x, [s[r]["resources"]["pod_memory_rss_mib_total"] for r in REGIMES], 0.55, AQUA
    )
    bar_label(ax, bars, "{:.0f}")
    ax.set_title("(d) Pod memory RSS (MiB)")
    ax.set_ylim(0, 320)

    ax = axes[1, 1]
    od = [s[r]["deployment"]["on_demand_replicas"] for r in REGIMES]
    sp = [s[r]["deployment"]["spot_replicas"] for r in REGIMES]
    rounded_bars(ax, x, od, 0.55, OD, label="on-demand pods")
    rounded_bars(ax, x, sp, 0.55, SPOT, bottom=od, label="spot pods")
    for j in x:
        ax.text(j, od[j] + sp[j] + 0.15, f"{od[j] + sp[j]}", ha="center", va="bottom", fontsize=7.5)
    ax.set_title("(e) Pods on 3 workers")
    ax.set_ylim(0, 8)
    ax.legend(loc="upper left", fontsize=7, handlelength=1)

    ax = axes[1, 2]
    bars = rounded_bars(
        ax, x, [s[r]["cost_estimate"]["usd_per_million_requests"] for r in REGIMES], 0.55, OD
    )
    bar_label(ax, bars, "${:.2f}")
    ax.set_title("(f) $ per million req.")
    ax.set_ylim(0, 6.2)

    for ax in axes.flat:
        ax.set_xticks(list(x), labels, fontsize=7.3)
        ax.grid(axis="x", visible=False)
    fig.text(
        0.01,
        -0.03,
        "Live kind cluster, 2026-12-18: in-cluster load generator -> Service checkout; "
        "0 failed requests in all scenarios.\n"
        "Cost modelled at $0.372/h (1 on-demand + 2 spot 4-vCPU workers + EKS); actual spend $0.",
        fontsize=6.8,
        color=MUTED,
    )
    save(fig, "fig02_elasticity_live")


# ----------------------------------------------------------- cloud-scale regimes


def fig_cloud_regimes(reg: dict) -> None:
    pol = reg["policies"]
    fig = plt.figure(figsize=(7.4, 5.3))
    gs = fig.add_gridspec(2, 3, height_ratios=[1, 1.05], hspace=0.55, wspace=0.38)
    keys = ("p1", "p3", "p3plus2")
    x = range(3)
    w = 0.26

    ax = fig.add_subplot(gs[0, 0])
    for i, k in enumerate(keys):
        xs = [j + (i - 1) * w for j in x]
        od = [pol[k]["regimes"][r]["od_nodes_mean"] for r in REGIMES]
        sp = [pol[k]["regimes"][r]["spot_nodes_mean"] for r in REGIMES]
        rounded_bars(ax, xs, od, w, OD, label="on-demand nodes" if i == 0 else None)
        rounded_bars(ax, xs, sp, w, SPOT, bottom=od, label="spot nodes" if i == 0 else None)
        for xx, a, b in zip(xs, od, sp, strict=True):
            ax.text(xx, a + b + 0.8, ["P1", "P3", "v2"][i], ha="center", fontsize=5.8, color=MUTED)
    ax.set_title("(a) Mean nodes (c6i.xlarge)")
    ax.legend(loc="upper left", fontsize=6.8, handlelength=1)
    ax.set_ylim(0, 72)

    def grouped(axh, field, title, fmt, ylim, scale=1.0):
        for i, k in enumerate(keys):
            xs = [j + (i - 1) * w for j in x]
            vals = [pol[k]["regimes"][r][field] * scale for r in REGIMES]
            bars = rounded_bars(axh, xs, vals, w, POLICY[k], label=POLICY_LABEL[k])
            if fmt:
                bar_label(axh, bars, fmt, size=5.8)
        axh.set_title(title)
        axh.set_ylim(*ylim)

    ax2 = fig.add_subplot(gs[0, 1])
    grouped(ax2, "cpu_utilisation_of_ready_pct", "(b) CPU util. of ready (%)", "{:.0f}", (0, 100))
    ax3 = fig.add_subplot(gs[0, 2])
    grouped(ax3, "cost_per_hour_usd", "(c) Compute $/hour", "{:.1f}", (0, 8.2))
    for axh in (ax, ax2, ax3):
        axh.set_xticks(list(x), [REGIME_LABEL[r] for r in REGIMES])
        axh.grid(axis="x", visible=False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=POLICY[k]) for k in keys]
    fig.legend(
        handles,
        [POLICY_LABEL[k] for k in keys],
        loc="upper center",
        ncol=3,
        bbox_to_anchor=(0.62, 1.0),
        fontsize=7.4,
    )

    # (d) 72 h profile of P3: stacked ready capacity, demand line
    ax4 = fig.add_subplot(gs[1, :])
    hourly = pol["p3"]["hourly_first_72h"]
    h = [r["hour"] for r in hourly]
    od = [r["od_vcpu"] for r in hourly]
    sp = [r["spot_vcpu"] for r in hourly]
    ax4.stackplot(
        h,
        od,
        sp,
        colors=[OD, SPOT],
        alpha=0.85,
        edgecolor=SURFACE,
        linewidth=0.5,
        labels=["on-demand vCPU (P3)", "spot vCPU (P3)"],
    )
    ax4.plot(h, [r["demand_vcpu"] for r in hourly], color=TEXT, lw=1.6, label="demand vCPU")
    p1 = pol["p1"]["hourly_first_72h"]
    ax4.plot(
        h,
        [r["od_vcpu"] for r in p1],
        color=OD,
        lw=1.2,
        ls=(0, (3, 2)),
        label="P1 capacity (all on-demand)",
    )
    ax4.set_xlim(0, 71)
    ax4.set_xticks(range(0, 73, 12), [f"{t} h" for t in range(0, 73, 12)])
    ax4.set_ylabel("vCPU")
    ax4.set_title("(d) Scale-up and scale-down over the first 72 h of the trace (hourly means)")
    ax4.legend(loc="upper left", ncol=4, fontsize=7, bbox_to_anchor=(0, 1.0))
    ax4.set_ylim(0, max(a + b for a, b in zip(od, sp, strict=True)) * 1.25)
    fig.text(
        0.01,
        0.0,
        "T1 simulator, 30-day Azure-derived trace, 1-min ticks, seed 7, "
        "I1 interruptions, 65 % discount. "
        "Regimes: low <= 50, normal 60-80, peak >= 140 vCPU of demand.",
        fontsize=6.8,
        color=MUTED,
    )
    save(fig, "fig03_elasticity_cloud")


# --------------------------------------------------------------- failover timeline


def fig_failover(fo: dict) -> None:
    ev = fo["event"]
    rows = fo["p3"]["window"]
    t0 = ev["started_s"]
    m = [(r["t"] - t0) / 60.0 for r in rows]
    fig, (ax, ax2) = plt.subplots(
        2,
        1,
        figsize=(7.4, 4.4),
        sharex=True,
        gridspec_kw={"height_ratios": [2.2, 1], "hspace": 0.12},
    )
    od = [r["capacity_on_demand_vcpu"] for r in rows]
    sp = [r["capacity_spot_vcpu"] for r in rows]
    pend = [r["capacity_pending_vcpu"] for r in rows]
    ax.stackplot(
        m,
        od,
        sp,
        pend,
        colors=[OD, SPOT, AQUA],
        alpha=0.85,
        step="post",
        edgecolor=SURFACE,
        linewidth=0.4,
        labels=["on-demand ready", "spot ready", "booting (ordered)"],
    )
    ax.step(m, [r["demand_vcpu"] for r in rows], where="post", color=TEXT, lw=1.6, label="demand")
    ax.set_ylabel("vCPU")
    ax.set_xlim(-10, 30)
    ax.set_ylim(0, 330)
    ax.legend(loc="upper right", ncol=4, fontsize=7)
    marks = [
        (0, 292, "t = 0: notice on 15 spot nodes (55.5 vCPU);\n17 replacements ordered at once"),
        (
            (ev["rescheduled_at_s"] - t0) / 60,
            252,
            "+60 s: reclaimed nodes drained\n(60 s before the 120 s deadline)",
        ),
        (
            (ev["recovered_at_s"] - t0) / 60,
            120,
            "+120 s: replacements ready,\ncapacity recovered (>= 99 %)",
        ),
    ]
    for xm, y, text in marks:
        for a in (ax, ax2):
            a.axvline(xm, color=MUTED, lw=0.8, ls=(0, (2, 2)))
        ax.annotate(
            text,
            (xm, y),
            xytext=(5, 0),
            textcoords="offset points",
            fontsize=6.6,
            color=TEXT,
            va="top",
            ha="left",
            bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 0.8, "alpha": 0.9},
        )
    ax.set_title("Spot interruption failover (P3, largest correlated reclaim in 30 days)")
    ax2.plot(
        m,
        [r["p95_ms"] for r in rows],
        color=SPOT,
        lw=1.6,
        drawstyle="steps-post",
        label="p95 latency (P3)",
    )
    ax2.axhline(150, color=TEXT, lw=0.9, ls=(0, (4, 2)))
    ax2.text(29.5, 150, "SLO 150 ms", ha="right", va="bottom", fontsize=7)
    ax2.set_ylim(0, 175)
    ax2.set_ylabel("p95 (ms)")
    ax2.set_xlabel("minutes from reclaim notice")
    peak = max(r["p95_ms"] for r in rows)
    ax2.text(
        -9.5,
        20,
        f"worst p95 in window {peak:.1f} ms; served fraction 1.000; 0 violation minutes",
        fontsize=6.8,
        color=MUTED,
    )
    save(fig, "fig04_failover_timeline")


# ------------------------------------------------------------ policy update timeline


def fig_policy_update(pu: dict) -> None:
    sw = pu["switched_at_s"]
    up = pu["updated"]["window"]
    cf = pu["counterfactual_p3"]["window"]

    def rolling(rows, key, n=30, scale=1.0):
        vals = [r[key] * scale for r in rows]
        out = []
        for i in range(len(vals)):
            seg = vals[max(0, i - n + 1) : i + 1]
            out.append(sum(seg) / len(seg))
        return out

    hu = [(r["t"] - sw) / 3600 for r in up]
    hc = [(r["t"] - sw) / 3600 for r in cf]
    fig, (ax, ax2) = plt.subplots(
        2, 1, figsize=(7.4, 4.2), sharex=True, gridspec_kw={"hspace": 0.18}
    )
    ax.plot(
        hc,
        rolling(cf, "cost_usd", scale=60),
        color=MUTED,
        lw=1.2,
        ls=(0, (3, 2)),
        label="P3, no update (counterfactual)",
    )
    ax.plot(
        hu, rolling(up, "cost_usd", scale=60), color=SPOT, lw=1.8, label="P3 -> P3+ v2 at t = 0"
    )
    ax.set_ylabel("USD/hour (30-min mean)")
    ax.set_title("Live policy update under load: controller policy hot-swapped at day 14.5 (12:00)")
    ax.legend(loc="upper left", fontsize=7.2)

    def share(rows):
        return [
            r["capacity_spot_vcpu"]
            / max(1e-9, r["capacity_spot_vcpu"] + r["capacity_on_demand_vcpu"])
            * 100
            for r in rows
        ]

    ax2.plot(hc, share(cf), color=MUTED, lw=1.2, ls=(0, (3, 2)))
    ax2.plot(hu, share(up), color=SPOT, lw=1.8)
    ax2.set_ylabel("spot share of ready vCPU (%)")
    ax2.set_xlabel("hours from policy update")
    ax2.set_ylim(50, 100)
    for a in (ax, ax2):
        a.axvline(0, color=TEXT, lw=0.9, ls=(0, (2, 2)))
    ax.text(0.1, ax.get_ylim()[1] * 0.97, "update applied", fontsize=7, va="top")
    b = pu["updated"]["after_24h"]
    c = pu["counterfactual_p3"]["after_24h"]
    ax2.text(
        -5.9,
        53,
        f"next 24 h: ${b['cost_per_hour_usd']:.2f}/h vs ${c['cost_per_hour_usd']:.2f}/h; "
        f"violation minutes {b['violation_minutes']} vs {c['violation_minutes']}; "
        "ready capacity dips to 59.2 vCPU for one minute at the swap",
        fontsize=6.8,
        color=MUTED,
    )
    ax2.set_xlim(-6, 6)
    save(fig, "fig05_policy_update")


# --------------------------------------------------------------- operational ops


def fig_ops(live_ops: dict, ctrl: dict) -> None:
    fig = plt.figure(figsize=(7.4, 4.6))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1.9], hspace=0.6, wspace=0.5)
    sc = {s["scenario"]: s for s in live_ops["scenarios"]}
    names = ["graceful-drain", "rolling-update"]
    lbl = ["Node drain\n(infrastructure)", "Rolling update\n(software)"]

    ax = fig.add_subplot(gs[0, 0])
    w = 0.36
    for i, (key, color, label) in enumerate((("p95_ms", SPOT, "p95"), ("p99_ms", OD, "p99"))):
        bars = rounded_bars(
            ax,
            [j + (i - 0.5) * w for j in range(2)],
            [sc[n]["load"][key] for n in names],
            w,
            color,
            label=label,
        )
        bar_label(ax, bars, "{:.0f}", size=6.5)
    ax.set_xticks([0, 1], lbl, fontsize=7)
    ax.set_title("(a) Live latency, 50 req/s (ms)")
    ax.set_ylim(0, 100)
    ax.legend(loc="upper right", fontsize=7, handlelength=1)
    ax.grid(axis="x", visible=False)

    ax = fig.add_subplot(gs[1, 0])
    reqs = [sc[n]["load"]["requests"] for n in names]
    fails = [sc[n]["load"]["failures"] for n in names]
    bars = rounded_bars(ax, [0, 1], reqs, 0.5, AQUA, label="requests served")
    for j in range(2):
        ax.text(
            j,
            reqs[j] + 60,
            f"{reqs[j]:,} ok\n{fails[j]} failed",
            ha="center",
            va="bottom",
            fontsize=6.8,
        )
    dur = [sc["graceful-drain"]["drain_seconds"], sc["rolling-update"]["rollout_seconds"]]
    ax.set_xticks(
        [0, 1], [f"{lbl[j].splitlines()[0]}\n{dur[j]:.1f} s change" for j in range(2)], fontsize=7
    )
    ax.set_ylim(0, 4200)
    ax.set_title("(b) Requests in change")
    ax.grid(axis="x", visible=False)

    ax = fig.add_subplot(gs[:, 1])
    tl = ctrl["timeline"]
    ticks = [r["tick"] for r in tl]
    od = [r["od_nodes"] for r in tl]
    sp = [r["spot_nodes"] for r in tl]
    ax.bar(ticks, od, 0.8, color=OD, edgecolor=SURFACE, linewidth=0.8, label="on-demand nodes")
    ax.bar(
        ticks, sp, 0.8, bottom=od, color=SPOT, edgecolor=SURFACE, linewidth=0.8, label="spot nodes"
    )
    ax.plot(
        ticks,
        [r["demand_vcpu"] / 3.7 for r in tl],
        color=TEXT,
        lw=1.4,
        drawstyle="steps-mid",
        label="demand / 3.7 vCPU",
    )
    events = [
        (5, "reclaim\nnotice"),
        (9, "demand\n70->140"),
        (12, "operator\nfailover\nto on-demand"),
        (15, "override\nreleased"),
        (21, "cooldown ends:\nback to hedge"),
    ]
    for i, (t, text) in enumerate(events):
        ax.axvline(t - 0.5, color=MUTED, lw=0.7, ls=(0, (2, 2)))
        ax.text(
            t - 0.35,
            [77, 70, 77, 68, 77][i],
            text,
            fontsize=6.0,
            va="top",
            color=TEXT,
            bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 0.6},
        )
    ax.set_xlim(0.4, len(ticks) + 0.6)
    ax.set_ylim(0, 78)
    ax.set_xlabel("controller tick (60 s)", labelpad=1)
    ax.set_ylabel("nodes in plan")
    ax.set_title("(c) ControllerRuntime plan per tick")
    ax.legend(loc="upper center", ncol=3, fontsize=6.8, bbox_to_anchor=(0.5, -0.13))
    ax.grid(axis="x", visible=False)
    save(fig, "fig06_ops_feasibility")


# ---------------------------------------------------------------------- economics


def fig_economics(econ: dict, a2: dict) -> None:
    cust = econ["customer"]
    fig, axes = plt.subplots(
        1, 3, figsize=(7.4, 3.3), gridspec_kw={"width_ratios": [1.35, 1, 1.1], "wspace": 0.45}
    )

    ax = axes[0]
    names = [
        ("p1", "P1\non-demand"),
        ("p3", "P3\nhedged"),
        ("p3plus2", "P3+ v2\n(expl.)"),
        ("private", "Private\ncluster"),
    ]
    comps = [
        ("compute", "compute", SPOT),
        ("storage", "storage", OD),
        ("network", "network", AQUA),
        ("operations", "operations", YELLOW),
        ("vendor_fee", "orchestrator fee", MAGENTA),
    ]
    bottoms = [0.0] * 4
    for key, label, color in comps:
        vals = [cust[n].get(key, 0.0) for n, _ in names]
        rounded_bars(ax, range(4), vals, 0.6, color, bottom=bottoms, label=label)
        bottoms = [b + v for b, v in zip(bottoms, vals, strict=True)]
    for j, total in enumerate(bottoms):
        ax.text(j, total + 60, f"${total:,.0f}", ha="center", fontsize=6.8)
    ax.set_xticks(range(4), ["P1", "P3", "P3+v2", "Private"], fontsize=6.8)
    ax.set_title("(a) Customer $/month")
    ax.set_ylim(0, 5200)
    ax.legend(
        loc="upper center",
        ncol=3,
        fontsize=5.9,
        bbox_to_anchor=(0.5, -0.2),
        handlelength=0.9,
        columnspacing=0.6,
    )
    ax.grid(axis="x", visible=False)

    ax = axes[1]
    reg = econ["customer"]["regime_cost_per_million_requests"]
    w = 0.26
    for i, k in enumerate(("p1", "p3", "p3plus2")):
        rounded_bars(
            ax, [j + (i - 1) * w for j in range(3)], [reg[k][r] for r in REGIMES], w, POLICY[k]
        )
    ax.set_xticks(range(3), [REGIME_LABEL[r] for r in REGIMES])
    ax.set_title("(b) Customer $/M req.")
    ax.set_ylim(0, 1.7)
    ax.legend(
        [plt.Rectangle((0, 0), 1, 1, color=POLICY[k]) for k in ("p1", "p3", "p3plus2")],
        ["P1", "P3", "P3+ v2"],
        loc="upper right",
        fontsize=6.6,
        handlelength=1,
    )
    ax.grid(axis="x", visible=False)

    ax = axes[2]
    v = econ["vendor"]["recommended"]["scenarios"]
    a1 = econ["vendor"]["scenarios"]
    tiers = [("low", "10"), ("normal", "40"), ("peak", "120")]
    xs = range(3)
    rounded_bars(
        ax,
        [j - 0.18 for j in xs],
        [a1[t]["profit"] / 1000 for t, _ in tiers],
        0.36,
        MUTED,
        label="A1 fee: 20 % of saving",
    )
    rounded_bars(
        ax,
        [j + 0.18 for j in xs],
        [v[t]["profit"] / 1000 for t, _ in tiers],
        0.36,
        SPOT,
        label="$99 + 15 % (recommended)",
    )
    ax.axhline(0, color=TEXT, lw=0.8)
    ax.set_xticks(list(xs), [n for _, n in tiers])
    ax.set_xlabel("customers", labelpad=1)
    ax.set_title("(c) Our profit, k$/mo")
    ax.legend(loc="upper left", fontsize=6.2, handlelength=1)
    ax.set_ylim(-5, 16)
    ax.grid(axis="x", visible=False)
    save(fig, "fig07_economics_customer_provider")

    # IaaS provider + A2 estimate vs measured sensitivity
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.9), gridspec_kw={"wspace": 0.32})
    ax = axes[0]
    cp = econ["cloud_provider"]["scenarios"]
    for i, (key, color, label) in enumerate(
        (("without_spot", OD, "on-demand only"), ("with_spot", SPOT, "with spot market"))
    ):
        bars = rounded_bars(
            ax,
            [j + (i - 0.5) * 0.36 for j in range(3)],
            [cp[r][key]["profit"] / 1000 for r in REGIMES],
            0.36,
            color,
            label=label,
        )
        bar_label(ax, bars, "{:.0f}", size=6.3)
    ax.set_xticks(
        range(3),
        [f"{REGIME_LABEL[r]}\n{cp[r]['utilisation']:.0%} util." for r in REGIMES],
        fontsize=7,
    )
    ax.set_title("(a) IaaS profit, 10k vCPU (k$/mo)")
    ax.set_ylim(0, 185)
    ax.legend(loc="upper left", fontsize=6.8)
    ax.grid(axis="x", visible=False)

    ax = axes[1]
    sens = econ["customer"]["discount_sensitivity"]
    d = [s["discount"] * 100 for s in sens]
    ax.plot(
        d,
        [s["compute_saving_pct"] * 100 for s in sens],
        color=SPOT,
        lw=1.8,
        marker="o",
        ms=4.5,
        label="measured: compute saving (sim)",
    )
    p1_total = econ["customer"]["p1"]["total"]
    ax.plot(
        d,
        [s["customer_net_saving"] / p1_total * 100 for s in sens],
        color=OD,
        lw=1.8,
        marker="s",
        ms=4.5,
        label="measured: all-in net saving",
    )
    ax.scatter(
        [65], [33.1], color=TEXT, s=26, zorder=5, marker="D", label="A1 estimate (continuous vCPU)"
    )
    ax.axhline(30, color=MUTED, lw=0.8, ls=(0, (3, 2)))
    ax.text(41, 31, "30 % target", fontsize=6.8, color=MUTED)
    ax.axhline(0, color=TEXT, lw=0.6)
    ax.set_xlabel("spot discount (%)")
    ax.set_ylabel("saving vs P1 (%)")
    ax.set_title("(b) Customer saving vs spot discount")
    ax.legend(loc="upper left", fontsize=6.3)
    ax.set_ylim(-12, 50)
    save(fig, "fig08_economics_validation")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default=None, help="evidence/d3_<stamp> (default: latest)")
    parser.add_argument("--live", default=str(ROOT / "evidence/live_t3_20261218"))
    args = parser.parse_args()
    run = Path(args.run) if args.run else sorted((ROOT / "evidence").glob("d3_*"))[-1]
    live = Path(args.live)
    load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731

    regimes = load(run / "elasticity_regimes.json")
    failover = load(run / "failover_timeline.json")
    update = load(run / "policy_update_timeline.json")
    ctrl = load(run / "controller_ops_summary.json")
    econ = load(run / "a2_economics_rerun.json")
    a2 = load(ROOT / "experiments/results/a2_economics.json")
    t3 = load(live / "t3_elasticity.json")
    ops = load(live / "t3_ops_feasibility.json")

    fig_architecture()
    fig_live_elasticity(t3)
    fig_cloud_regimes(regimes)
    fig_failover(failover)
    fig_policy_update(update)
    fig_ops(ops, ctrl)
    fig_economics(econ, a2)

    # The dashboard's data slice (small; the demo replays it).
    demo = ROOT / "demo" / "data"
    demo.mkdir(parents=True, exist_ok=True)
    slim = {
        "source": {
            "run": run.name,
            "live": live.name,
            "git": load(run / "manifest.json")["git_commit"],
        },
        "live_t3": {
            s["scenario"]: {
                "target_rps": s["target_rps"],
                **{
                    k: s["load_generator"][k]
                    for k in ("achieved_rps", "requests", "failures", "mean_ms", "p95_ms", "p99_ms")
                },
                "od_pods": s["deployment"]["on_demand_replicas"],
                "spot_pods": s["deployment"]["spot_replicas"],
                "cpu_pct_limit": s["resources"]["node_cpu_utilization_pct_of_pod_limit"],
                "rss_total_mib": s["resources"]["pod_memory_rss_mib_total"],
                "usd_per_m": s["cost_estimate"]["usd_per_million_requests"],
                "usd_per_hour": s["cost_estimate"]["cluster_usd_per_hour"],
            }
            for s in t3["scenarios"]
        },
        "regimes": {
            k: {
                "label": v["label"],
                "monthly_usd": v["monthly_usd"],
                "availability": v["availability"],
                "violation_minutes": v["violation_minutes"],
                "regimes": v["regimes"],
            }
            for k, v in regimes["policies"].items()
        },
        "failover": {
            "event": failover["event"],
            "window": [
                {
                    k: r[k]
                    for k in (
                        "t",
                        "demand_vcpu",
                        "capacity_on_demand_vcpu",
                        "capacity_spot_vcpu",
                        "capacity_pending_vcpu",
                        "p95_ms",
                        "served_fraction",
                        "od_nodes",
                        "spot_nodes",
                    )
                }
                for r in failover["p3"]["window"]
            ],
        },
        "policy_update": {
            "switched_at_s": update["switched_at_s"],
            "updated": {k: update["updated"][k] for k in ("before_24h", "after_24h")},
            "counterfactual": {
                k: update["counterfactual_p3"][k] for k in ("before_24h", "after_24h")
            },
            "window": [
                {
                    k: r[k]
                    for k in (
                        "t",
                        "demand_vcpu",
                        "capacity_on_demand_vcpu",
                        "capacity_spot_vcpu",
                        "p95_ms",
                        "cost_usd",
                        "served_fraction",
                        "od_nodes",
                        "spot_nodes",
                    )
                }
                for r in update["updated"]["window"][::5]
            ],
            "window_cf": [
                {
                    k: r[k]
                    for k in (
                        "t",
                        "capacity_on_demand_vcpu",
                        "capacity_spot_vcpu",
                        "cost_usd",
                        "p95_ms",
                    )
                }
                for r in update["counterfactual_p3"]["window"][::5]
            ],
        },
        "ops_live": {
            s["scenario"]: {
                **s["load"],
                "change_seconds": s.get("drain_seconds", s.get("rollout_seconds")),
            }
            for s in ops["scenarios"]
        },
        "controller": ctrl["timeline"],
        "economics": {
            "p1_all_in": econ["customer"]["p1"]["total"],
            "p3_all_in": econ["customer"]["p3"]["total"],
            "p3_compute_saving": econ["customer"]["p3"]["compute_saving_vs_p1"],
        },
    }
    for scen in slim["ops_live"].values():
        scen.pop("failure_records", None)
        scen.pop("per_target", None)
    (demo / "evidence.json").write_text(
        json.dumps(slim, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(
        f"wrote demo/data/evidence.json ({(demo / 'evidence.json').stat().st_size / 1024:.0f} KiB)"
    )
    shutil.copy(OUT / "fig01_architecture.svg", demo / "architecture.svg")
    page = ROOT / "demo" / "index.html"
    if page.exists():
        import re

        html = page.read_text(encoding="utf-8")
        blob = json.dumps(slim, separators=(",", ":")).replace("</", "<\\/")
        html, n = re.subn(
            r'(<script id="evidence" type="application/json">)(.*?)(</script>)',
            lambda m: m.group(1) + blob + m.group(3),
            html,
            flags=re.S,
        )
        if n != 1:
            raise SystemExit("demo/index.html: evidence block not found")
        page.write_text(html, encoding="utf-8")
        print("inlined evidence into demo/index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
