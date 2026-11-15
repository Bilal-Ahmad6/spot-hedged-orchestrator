"""Evaluation figures (a)-(f) from docs/03 section 9, step 6.

(a) monthly cost vs spot discount, by policy, one panel per interruption model
(b) cost vs availability (Pareto view), every policy x discount
(c) capacity mix, then p95, around the largest correlated event (exemplar run)
(d) CDF of per-seed paired savings of P3 vs P1, one line per discount
(e) Eq. (1) survival slack over one day (exemplar run)
(f) P90 forecast issued one lead time earlier vs actual demand (exemplar run)

Style rules (applied everywhere): one y-axis per chart - two measures of
different scale get two stacked panels, never a twin axis; thin 2 px lines;
recessive grid; text in neutral ink, never in the series colour; a legend for
every multi-series chart plus direct end-labels so identity is not colour-only.
Colours are the validated reference palette's first three categorical slots
(blue, orange, aqua: all-pairs CVD-safe in light mode); P0 is a reference, so it
is drawn as a grey dashed line rather than a fourth hue.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: figures are files, CI has no display

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from spothedge.analysis.stats import mean_ci, paired_reduction  # noqa: E402

# ----------------------------------------------------------------- tokens
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#8a8985"
GRID = "#e6e5e1"
REFERENCE = "#8a8985"
CRITICAL = "#e34948"  # status: SLO threshold lines only

POLICY_STYLE = {
    # Slot 4 (yellow): below 3:1 contrast on the light surface, so P3+ always
    # carries a square marker and an end label, and every value is in a table.
    "p3plus": {
        "color": "#eda100",
        "label": "P3+ optimised (exploratory)",
        "ls": "-",
        "marker": "s",
    },
    "p3": {"color": "#2a78d6", "label": "P3 hedged", "ls": "-"},
    "p1": {"color": "#eb6834", "label": "P1 on-demand HPA+CA", "ls": "-"},
    "p2": {"color": "#1baf7a", "label": "P2 fixed 70/30", "ls": "-"},
    "p0": {"color": REFERENCE, "label": "P0 static peak", "ls": "--"},
}
POLICY_ORDER = ("p3plus", "p3", "p1", "p2", "p0")
# Blue sequential ramp (ordinal steps) for discount levels in (d).
BLUE_RAMP = ("#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#104281")
POOL_COLORS = {"on-demand": "#eb6834", "spot": "#2a78d6", "pending": "#cde2fb"}
MODEL_TITLES = {
    "independent": "I1 independent",
    "correlated": "I2 correlated",
    "peak": "I3 peak-hour",
}


def _style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "axes.edgecolor": GRID,
            "axes.labelcolor": INK_SECONDARY,
            "axes.titlecolor": INK,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.labelsize": 9,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "xtick.color": INK_MUTED,
            "ytick.color": INK_MUTED,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "legend.frameon": False,
            "font.family": "DejaVu Sans",
            "lines.linewidth": 2.0,
            "lines.solid_capstyle": "round",
        }
    )


def _save(fig, path: Path, caption: str) -> Path:
    fig.text(0.01, 0.005, caption, fontsize=7, color=INK_MUTED, ha="left", va="bottom")
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return path


def _end_label(ax, x, y, text) -> None:
    ax.annotate(
        text,
        (x, y),
        xytext=(4, 0),
        textcoords="offset points",
        fontsize=7.5,
        color=INK_SECONDARY,
        va="center",
    )


# ------------------------------------------------------------------ (a)


def figure_a_cost_vs_discount(
    primary: pd.DataFrame,
    path: Path,
    title: str = "(a) Monthly cost vs spot discount",
    legend_loc: str = "upper right",
) -> Path:
    _style()
    models = [m for m in MODEL_TITLES if m in set(primary["interruption"])]
    fig, axes = plt.subplots(1, len(models), figsize=(4.2 * len(models), 3.6), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, model in zip(axes, models, strict=True):
        subset = primary[primary["interruption"] == model]
        p1_mean = subset[subset["policy"] == "p1"].groupby("discount")["monthly_cost_usd"].mean()
        if not p1_mean.empty:
            target = 0.70 * p1_mean.mean()
            ax.axhline(target, color=INK_MUTED, lw=1, ls=":")
            ax.annotate(
                "30 % below P1",
                # Left end, under the line: every policy line is above the target
                # there (P2/P3 only cross it further right), so nothing overlaps.
                (subset["discount"].min() * 100, target),
                xytext=(2, -3),
                textcoords="offset points",
                ha="left",
                va="top",
                fontsize=7,
                color=INK_MUTED,
            )
        for policy in POLICY_ORDER:
            rows = subset[subset["policy"] == policy]
            if rows.empty:
                continue
            style = POLICY_STYLE[policy]
            stats = rows.groupby("discount")["monthly_cost_usd"].apply(
                lambda v: mean_ci(v.to_list(), higher_is_better=False)
            )
            xs = np.array(stats.index, dtype=float) * 100
            means = np.array([e.mean for e in stats])
            ax.fill_between(
                xs,
                [e.ci_low for e in stats],
                [e.ci_high for e in stats],
                color=style["color"],
                alpha=0.15,
                lw=0,
            )
            ax.plot(
                xs,
                means,
                color=style["color"],
                ls=style["ls"],
                marker=style.get("marker", "o"),
                ms=4,
                label=style["label"],
            )
            _end_label(ax, xs[-1], means[-1], "P3+" if policy == "p3plus" else policy.upper())
        ax.set_title(MODEL_TITLES[model], loc="left")
        ax.set_xlabel("spot discount (%)")
    axes[0].set_ylabel("monthly compute cost (USD)")
    axes[0].legend(loc=legend_loc)
    fig.suptitle(
        title,
        x=0.01,
        ha="left",
        fontsize=12,
        fontweight="bold",
        color=INK,
    )
    fig.tight_layout()
    seeds = int(primary.groupby(["interruption", "policy", "discount"]).size().max())
    return _save(
        fig, path, f"Mean of {seeds} seeds per point; band = 95 % CI. 30-day trace, h = 0.15."
    )


# ------------------------------------------------------------------ (b)


def figure_b_pareto(
    primary: pd.DataFrame,
    path: Path,
    model: str = "correlated",
    title: str = "(b) Cost vs availability",
    # Lower left: P1 sits top-left (expensive, < 99.9 %), where an upper-left
    # legend used to hide it.
    legend_loc: str = "lower left",
) -> Path:
    _style()
    subset = primary[primary["interruption"] == model]
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    ax.axvline(99.9, color=CRITICAL, lw=1, ls="--")
    ax.annotate(
        "99.9 % target",
        (99.9, ax.get_ylim()[1]),
        xytext=(3, -10),
        textcoords="offset points",
        fontsize=7,
        color=INK_SECONDARY,
    )
    for policy in POLICY_ORDER:
        rows = subset[subset["policy"] == policy]
        if rows.empty:
            continue
        style = POLICY_STYLE[policy]
        grouped = rows.groupby("discount").agg(
            cost=("monthly_cost_usd", "mean"), avail=("availability", "mean")
        )
        ax.plot(
            grouped["avail"] * 100,
            grouped["cost"],
            color=style["color"],
            ls=style["ls"],
            marker=style.get("marker", "o"),
            ms=6,
            mec=SURFACE,
            mew=1.5,
            label=style["label"],
            lw=1.2,
        )
        for discount, point in grouped.iterrows():
            if policy in {"p3", "p2", "p3plus"} and discount in (
                grouped.index.min(),
                grouped.index.max(),
            ):
                ax.annotate(
                    f"{discount * 100:.0f} %",
                    (point["avail"] * 100, point["cost"]),
                    xytext=(5, 2),
                    textcoords="offset points",
                    fontsize=7,
                    color=INK_SECONDARY,
                )
    ax.set_xlabel("availability (%)  - better ->")
    ax.set_ylabel("monthly compute cost (USD)  - lower is better")
    ax.legend(loc=legend_loc)
    ax.set_title(f"{title}, {MODEL_TITLES.get(model, model)}", loc="left")
    fig.tight_layout()
    return _save(
        fig,
        path,
        "One marker per swept discount (labels: lowest / highest). "
        f"Mean of {int(subset.groupby(['policy', 'discount']).size().max())} seeds. "
        "P0/P1 are on-demand only, so discount does not move them.",
    )


# ------------------------------------------------------------------ (c)


def _event_window(series: pd.DataFrame, hours: float = 3.0) -> pd.DataFrame:
    """Window around the tick with the most reclaims (the largest correlated event)."""

    if series["reclaims"].max() <= 0:
        centre = float(series.loc[series["demand_vcpu"].idxmax(), "t"])
    else:
        centre = float(series.loc[series["reclaims"].idxmax(), "t"])
    half = hours * 3600 / 2
    window = series[(series["t"] >= centre - half) & (series["t"] <= centre + half)].copy()
    window["minutes"] = (window["t"] - centre) / 60.0
    return window


def figure_c_event(series: pd.DataFrame, path: Path, slo_ms: float = 150.0) -> Path:
    _style()
    window = _event_window(series)
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(7.2, 5.4), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    x = window["minutes"]
    od = window["capacity_on_demand_vcpu"]
    spot = window["capacity_spot_vcpu"]
    top.stackplot(
        x,
        od,
        spot,
        colors=[POOL_COLORS["on-demand"], POOL_COLORS["spot"]],
        alpha=0.85,
        labels=["on-demand capacity", "spot capacity"],
        edgecolor=SURFACE,
        linewidth=0.5,
    )
    top.plot(
        x,
        od + spot + window["capacity_pending_vcpu"],
        color=INK_MUTED,
        lw=1,
        ls=":",
        label="incl. capacity still booting",
    )
    top.plot(x, window["demand_vcpu"], color=INK, lw=2, label="demand")
    for minute in x[window["reclaims"] > 0]:
        top.axvline(minute, color=CRITICAL, lw=0.8, alpha=0.6)
        bottom.axvline(minute, color=CRITICAL, lw=0.8, alpha=0.6)
    top.set_ylabel("vCPU")
    top.legend(loc="upper left", ncol=2)
    top.set_title("(c) Correlated reclaim: capacity mix, then p95", loc="left")

    bottom.plot(x, window["p95_ms"].clip(upper=1000), color=POLICY_STYLE["p3"]["color"])
    bottom.axhline(slo_ms, color=CRITICAL, lw=1, ls="--")
    bottom.annotate(
        f"SLO {slo_ms:.0f} ms",
        (x.min(), slo_ms),
        xytext=(2, 3),
        textcoords="offset points",
        fontsize=7,
        color=INK_SECONDARY,
    )
    bottom.set_ylabel("p95 (ms, capped 1 s)")
    bottom.set_xlabel("minutes relative to the reclaim (red lines = reclaim notices)")
    fig.tight_layout()
    return _save(
        fig,
        path,
        "Exemplar: P3, I2 with q = 1/3 (above the assumed 1/6), 65 % "
        "discount. Two panels, one scale each.",
    )


# ------------------------------------------------------------------ (d)


def figure_d_savings_cdf(primary: pd.DataFrame, path: Path, model: str = "correlated") -> Path:
    _style()
    subset = primary[primary["interruption"] == model]
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    ax.axvline(30, color=INK_MUTED, lw=1, ls=":")
    ax.annotate(
        "30 % objective",
        (30, 0.02),
        xytext=(3, 0),
        textcoords="offset points",
        fontsize=7,
        color=INK_SECONDARY,
    )
    discounts = sorted(subset["discount"].unique())
    for color, discount in zip(BLUE_RAMP[-len(discounts) :], discounts, strict=True):
        cell = subset[subset["discount"] == discount]
        p1 = cell[cell["policy"] == "p1"].set_index("seed")["monthly_cost_usd"]
        p3 = cell[cell["policy"] == "p3"].set_index("seed")["monthly_cost_usd"]
        seeds = sorted(set(p1.index) & set(p3.index))
        if not seeds:
            continue
        savings = np.sort(paired_reduction(p1.loc[seeds], p3.loc[seeds]) * 100)
        ys = np.arange(1, len(savings) + 1) / len(savings)
        ax.step(savings, ys, where="post", color=color, label=f"{discount * 100:.0f} % discount")
        _end_label(ax, savings[-1], 1.0, f"{discount * 100:.0f} %")
    ax.set_xlabel("per-seed cost saving of P3 vs P1 (%)")
    ax.set_ylabel("fraction of seeds")
    ax.set_ylim(0, 1.05)
    ax.legend(loc="lower right")
    ax.set_title(
        f"(d) Distribution of paired savings, {MODEL_TITLES.get(model, model)}", loc="left"
    )
    fig.tight_layout()
    return _save(
        fig,
        path,
        "Savings computed per seed, then distributed (docs/03 section 9). "
        "A vertical step = all seeds agree.",
    )


# ------------------------------------------------------------------ (e)


def _one_day(series: pd.DataFrame, day: int) -> pd.DataFrame:
    day_rows = series[(series["t"] >= day * 86400) & (series["t"] < (day + 1) * 86400)].copy()
    day_rows["hour"] = (day_rows["t"] - day * 86400) / 3600.0
    return day_rows


def figure_e_slack(series: pd.DataFrame, path: Path, day: int = 2) -> Path:
    _style()
    rows = _one_day(series, day)
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(7.2, 5.0), sharex=True, gridspec_kw={"height_ratios": [1, 1.4]}
    )
    top.plot(rows["hour"], rows["demand_vcpu"], color=INK, lw=1.5)
    top.set_ylabel("demand (vCPU)")
    top.set_title(f"(e) Survival slack of Eq. (1) over day {day + 1}", loc="left")
    slack = rows["survival_slack_vcpu"]
    bottom.axhline(0, color=INK_MUTED, lw=1)
    bottom.plot(rows["hour"], slack, color=POLICY_STYLE["p3"]["color"])
    bottom.fill_between(
        rows["hour"],
        slack,
        0,
        where=slack < 0,
        color=CRITICAL,
        alpha=0.25,
        lw=0,
        label="slack < 0: a q-loss would breach h",
    )
    bottom.set_ylabel("slack (vCPU)")
    bottom.set_xlabel("hour of day (trace hours are relative; see docs/PROGRESS deviations)")
    if (slack < 0).any():
        bottom.legend(loc="upper right")
    fig.tight_layout()
    return _save(
        fig, path, "Slack = C_od + (1 - q) C_s - D (1 + h) on ready capacity, q = 1/6, h = 0.15."
    )


# ------------------------------------------------------------------ (f)


def figure_f_forecast(series: pd.DataFrame, path: Path, days: int = 3, start_day: int = 7):
    _style()
    rows = series[(series["t"] >= start_day * 86400) & (series["t"] < (start_day + days) * 86400)]
    hours = (rows["t"] - start_day * 86400) / 3600.0
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(7.6, 4.8), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    top.plot(hours, rows["demand_vcpu"], color=INK, lw=1.2, label="actual demand")
    top.plot(
        hours,
        rows["forecast_p90_vcpu"],
        color=POLICY_STYLE["p3"]["color"],
        lw=1.2,
        label="P90 forecast issued one lead time earlier",
    )
    top.set_ylabel("vCPU")
    top.legend(loc="upper left")
    top.set_title("(f) Forecast vs actual", loc="left")
    error = rows["forecast_p90_vcpu"] - rows["demand_vcpu"]
    bottom.axhline(0, color=INK_MUTED, lw=1)
    bottom.fill_between(
        hours, error, 0, where=error < 0, color=CRITICAL, alpha=0.35, lw=0, label="under-forecast"
    )
    bottom.fill_between(
        hours,
        error,
        0,
        where=error >= 0,
        color=POLICY_STYLE["p3"]["color"],
        alpha=0.25,
        lw=0,
        label="P90 above actual",
    )
    bottom.set_ylabel("P90 - actual")
    bottom.set_xlabel(f"hours from day {start_day + 1}")
    bottom.legend(loc="lower right", ncol=2)
    valid = series.dropna(subset=["forecast_p90_vcpu"])
    coverage = float((valid["demand_vcpu"] <= valid["forecast_p90_vcpu"]).mean())
    mape = float(
        (abs(valid["forecast_p90_vcpu"] - valid["demand_vcpu"]) / valid["demand_vcpu"]).mean()
    )
    fig.tight_layout()
    return _save(
        fig,
        path,
        f"Whole run: P90 coverage {coverage * 100:.1f} % "
        f"(target 90 %), MAPE of the P90 {mape * 100:.1f} %.",
    )


def forecast_diagnostics(series: pd.DataFrame) -> dict:
    """P90 coverage and MAPE over a whole exemplar run."""

    valid = series.dropna(subset=["forecast_p90_vcpu"])
    valid = valid[valid["demand_vcpu"] > 0]
    return {
        "p90_coverage": float((valid["demand_vcpu"] <= valid["forecast_p90_vcpu"]).mean()),
        "p90_mape": float(
            (abs(valid["forecast_p90_vcpu"] - valid["demand_vcpu"]) / valid["demand_vcpu"]).mean()
        ),
        "slack_negative_fraction": float((series["survival_slack_vcpu"] < 0).mean()),
        "ticks": int(len(series)),
    }
