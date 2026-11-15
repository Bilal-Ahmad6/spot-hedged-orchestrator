"""Report for the exploratory optimisation study (experiments/configs/optimised.yaml).

``spothedge report optimised --runs experiments/runs/optimised --out report/optimised``

Everything here is **exploratory**: P3+ was designed after the pre-registered M5
results were known, so this report applies the pre-registered *criteria* to P3+
for comparison ("would P3+ have passed?") but issues no hypothesis verdicts.
The pre-registered verdicts stay in ``report/summary.md`` and are unchanged.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from spothedge.analysis.failures import error_budget_minutes
from spothedge.report import (
    AVAILABILITY_TARGET,
    POLICY_NAMES,
    SAVING_TARGET,
    _est,
    _pct,
    _usd,
    discount_thresholds,
    flatten,
    incremental_cost,
    load_rows,
    paired_savings,
    policy_table,
    reclaim_response,
    render_reclaim_section,
)

CANDIDATES = ("p3", "p3plus")


def _paired_delta(frame: pd.DataFrame, reference: pd.DataFrame, metric: str) -> dict:
    """Mean per-seed difference ``frame - reference`` for one metric."""

    ref = reference.set_index("seed")[metric]
    diffs = [
        row[metric] - ref[row["seed"]] for _, row in frame.iterrows() if row["seed"] in ref.index
    ]
    return _est(diffs, higher_is_better=False) if diffs else {"mean": None}


def criteria_checks(summary: dict, budget: float) -> list[dict]:
    """The pre-registered H1 and A3 criteria, applied to P3 and P3+ alike."""

    checks = []
    for candidate in CANDIDATES:
        rows = [
            r for r in summary["compare"]["savings"][candidate] if abs(r["discount"] - 0.65) < 1e-9
        ]
        if rows:
            ok = all(r["saving"]["ci95"][0] >= SAVING_TARGET for r in rows)
            evidence = "; ".join(
                f"{r['interruption']}: {_pct(r['saving']['mean'], 2)} "
                f"[{_pct(r['saving']['ci95'][0], 2)}, {_pct(r['saving']['ci95'][1], 2)}]"
                for r in rows
            )
            checks.append(
                {
                    "criterion": "H1: CI lower bound of the saving vs P1 >= 30 % at 65 % discount",
                    "policy": candidate,
                    "met": ok,
                    "evidence": evidence,
                }
            )
        cases = [c for c in summary["a3_cases"] if c["policy"] == candidate]
        if cases:
            ok = all(
                c["availability"]["mean"] >= AVAILABILITY_TARGET
                and c["violation_minutes"]["mean"] <= budget
                for c in cases
            )
            worst = all(
                c["availability"]["worst"] >= AVAILABILITY_TARGET
                and c["violation_minutes"]["worst"] <= budget
                for c in cases
            )
            evidence = "; ".join(
                f"{c['case']}: {c['availability']['mean'] * 100:.3f} %, "
                f"{c['violation_minutes']['mean']:.0f} min "
                f"(worst {c['violation_minutes']['worst']:.0f})"
                for c in cases
            )
            checks.append(
                {
                    "criterion": f"A3: availability >= 99.9 % and <= {budget:.1f} violation min "
                    "(I1, I2, q <= 1/2)",
                    "policy": candidate,
                    "met": ok,
                    "met_worst_seed": worst,
                    "evidence": evidence,
                }
            )
    return checks


def build_optimised_summary(frame: pd.DataFrame) -> dict[str, Any]:
    horizon_days = float(frame["horizon_hours"].max() / 24.0)
    budget = error_budget_minutes(horizon_days * 24.0)
    summary: dict[str, Any] = {
        "cells": int(len(frame)),
        "horizon_days": horizon_days,
        "budget_minutes": budget,
        "slices": {name: int(len(g)) for name, g in frame.groupby("slice")},
    }

    compare = frame[frame["slice"] == "compare"]
    if not compare.empty:
        savings = {
            candidate: paired_savings(compare, ["interruption", "discount"], "p1", candidate)
            for candidate in CANDIDATES
        }
        summary["compare"] = {
            "table": policy_table(compare[compare["discount"] == 0.65], ["interruption", "policy"]),
            "savings": savings,
            "thresholds": {c: discount_thresholds(savings[c], "interruption") for c in CANDIDATES},
        }
        summary["reclaim_response"] = reclaim_response(
            compare[compare["discount"] == 0.65], ["interruption", "policy"]
        )

    a3 = []
    if not compare.empty:
        for candidate in CANDIDATES:
            for model in ("independent", "correlated"):
                subset = compare[
                    (compare["policy"] == candidate)
                    & (compare["interruption"] == model)
                    & (compare["discount"] == 0.65)
                ]
                if not subset.empty:
                    a3.append(
                        {
                            "policy": candidate,
                            "case": f"{model} q=1/6",
                            "availability": _est(subset["availability"]),
                            "violation_minutes": _est(
                                subset["violation_minutes"], higher_is_better=False
                            ),
                        }
                    )
    sensitivity = frame[frame["slice"] == "sensitivity"]
    if not sensitivity.empty:
        summary["sensitivity"] = policy_table(sensitivity, ["q", "noticeSeconds", "policy"])
        base = sensitivity[sensitivity["noticeSeconds"] == 120]
        for (candidate, q), subset in base.groupby(["policy", "q"]):
            if q <= 0.5 + 1e-9 and candidate in CANDIDATES:
                a3.append(
                    {
                        "policy": candidate,
                        "case": f"correlated q={q:g} (sensitivity)",
                        "availability": _est(subset["availability"]),
                        "violation_minutes": _est(
                            subset["violation_minutes"], higher_is_better=False
                        ),
                    }
                )
    summary["a3_cases"] = a3

    reclaim = frame[frame["slice"] == "reclaim-cost"]
    if not reclaim.empty:
        summary["incremental_cost"] = incremental_cost(reclaim)

    traces = frame[frame["slice"] == "traces"]
    if not traces.empty:
        per_trace = []
        for trace, group in traces.groupby("trace"):
            for candidate in CANDIDATES:
                saving = paired_savings(group, ["trace"], "p1", candidate)
                rows = group[group["policy"] == candidate]
                per_trace.append(
                    {
                        "trace": trace,
                        "policy": candidate,
                        "saving": saving[0]["saving"] if saving else None,
                        "violation_minutes": _est(rows["violation_minutes"], False),
                        "availability": _est(rows["availability"]),
                    }
                )
        pooled = {}
        for candidate in CANDIDATES:
            # Pool trace x seed pairs: the CI now covers demand variability too.
            paired = traces.assign(pair=traces["trace"] + "/" + traces["seed"].astype(str))
            values = []
            p1 = paired[paired["policy"] == "p1"].set_index("pair")["monthly_cost_usd"]
            for _, row in paired[paired["policy"] == candidate].iterrows():
                if row["pair"] in p1.index:
                    values.append(1.0 - row["monthly_cost_usd"] / p1[row["pair"]])
            rows = traces[traces["policy"] == candidate]
            pooled[candidate] = {
                "pairs": len(values),
                "saving": _est(values),
                "violation_minutes": _est(rows["violation_minutes"], False),
                "availability": _est(rows["availability"]),
            }
        summary["traces"] = {"per_trace": per_trace, "pooled": pooled}

    volatile = frame[frame["slice"] == "volatile"]
    if not volatile.empty:
        summary["volatile"] = policy_table(volatile, ["discount", "policy"])

    ablation = frame[frame["slice"] == "ablation"]
    if not ablation.empty:
        reference = ablation[ablation["variant"] == "plus-full"]
        rows = []
        for variant, group in ablation.groupby("variant"):
            if variant == "plus-full":
                continue
            rows.append(
                {
                    "variant": variant,
                    "delta_cost": _paired_delta(group, reference, "monthly_cost_usd"),
                    "delta_violation_minutes": _paired_delta(group, reference, "violation_minutes"),
                    "delta_launches": _paired_delta(group, reference, "node_launches"),
                }
            )
        summary["ablation"] = {
            "reference": {
                "monthly_cost_usd": _est(reference["monthly_cost_usd"], False),
                "violation_minutes": _est(reference["violation_minutes"], False),
            },
            "rows": rows,
        }

    summary["checks"] = criteria_checks(summary, budget) if "compare" in summary else []
    return summary


def _name(policy: str) -> str:
    return POLICY_NAMES.get(policy, policy)


def render_optimised(summary: dict, figures: dict[str, str]) -> str:
    budget = summary["budget_minutes"]
    lines = [
        "# Optimisation study: P3+ (exploratory)",
        "",
        f"Generated from **{summary['cells']:,} simulated runs** of "
        f"{summary['horizon_days']:.0f} days ("
        + ", ".join(f"{k} {v}" for k, v in sorted(summary["slices"].items()))
        + ").",
        "",
        "> **Exploratory, not confirmatory.** P3+ was designed after the pre-registered M5 "
        "results were known. The pre-registered verdicts for P3 are in `report/summary.md` "
        "and do not change. This report applies the same criteria to P3+ to show whether "
        "P3's misses are a property of the hedge or of its tuning. Mechanisms and maths: "
        "`docs/07-optimisations.md`.",
        "",
        "## Pre-registered criteria applied to P3 and P3+",
        "",
        "| Criterion | Policy | Met (mean) | Evidence |",
        "|---|---|---|---|",
    ]
    for check in summary["checks"]:
        met = "yes" if check["met"] else "**no**"
        if "met_worst_seed" in check:
            met += " (worst seed: " + ("yes" if check["met_worst_seed"] else "no") + ")"
        lines.append(
            f"| {check['criterion']} | {_name(check['policy'])} | {met} | {check['evidence']} |"
        )
    lines.append("")

    if "compare" in summary:
        lines += [
            "## Paired saving vs P1",
            "",
            "| Scenario | Discount | P3 saving (95 % CI) | P3+ saving (95 % CI) |",
            "|---|---|---|---|",
        ]
        by_key = {
            c: {(r["interruption"], r["discount"]): r for r in summary["compare"]["savings"][c]}
            for c in CANDIDATES
        }
        for key in sorted(by_key["p3"]):
            cells = []
            for c in CANDIDATES:
                r = by_key[c].get(key)
                cells.append(
                    "–"
                    if r is None
                    else f"{_pct(r['saving']['mean'], 2)} [{_pct(r['saving']['ci95'][0], 2)}, "
                    f"{_pct(r['saving']['ci95'][1], 2)}]"
                )
            lines.append(f"| {key[0]} | {key[1] * 100:.0f} % | {cells[0]} | {cells[1]} |")
        lines += ["", "Discount at which the mean saving reaches 30 %:", ""]
        for c in CANDIDATES:
            parts = [
                f"{t['interruption']} {_pct(t.get('discount_at_mean'), 1)}"
                for t in summary["compare"]["thresholds"][c]
            ]
            lines.append(f"- {_name(c)}: " + ", ".join(parts))
        lines += [
            "",
            "## All policies at the 65 % base discount",
            "",
            "| Scenario | Policy | Monthly cost | Availability (worst seed) | Violation min "
            "(worst) | Launches |",
            "|---|---|---|---|---|---|",
        ]
        for row in summary["compare"]["table"]:
            lines.append(
                f"| {row['interruption']} | {_name(row['policy'])} | "
                f"{_usd(row['monthly_cost_usd'])} | "
                f"{row['availability']['mean'] * 100:.3f} % "
                f"({row['availability']['worst'] * 100:.3f} %) | "
                f"{row['violation_minutes']['mean']:.0f} "
                f"({row['violation_minutes']['worst']:.0f}) | "
                f"{row['node_launches']['mean']:,.0f} |"
            )
        lines.append("")

    if summary.get("reclaim_response"):
        lines += render_reclaim_section(
            summary["reclaim_response"], summary.get("incremental_cost", [])
        )

    if summary.get("sensitivity"):
        lines += [
            "## Losses beyond the assumed q (I2, lead 90 s)",
            "",
            "P3+ replaces the 25 % on-demand floor by a stress-survival constraint at "
            "q_s = 1/3, so this is where it could be weaker than P3.",
            "",
            "| Realised q | Notice | Policy | Availability (worst) | Violation min | "
            "Lost in flight | Monthly cost |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in summary["sensitivity"]:
            lines.append(
                f"| {row['q']:g} | {row['noticeSeconds']:g} s | {_name(row['policy'])} | "
                f"{row['availability']['mean'] * 100:.3f} % "
                f"({row['availability']['worst'] * 100:.3f} %) | "
                f"{row['violation_minutes']['mean']:.0f} | "
                f"{row['lost_in_flight']['mean']:.1f} | {_usd(row['monthly_cost_usd'])} |"
            )
        lines.append("")

    if "traces" in summary:
        lines += [
            "## Demand-trace uncertainty (I2, 65 %)",
            "",
            "Four day-block bootstraps of the reference trace plus the trace itself. The "
            "pooled CI is over trace x seed pairs, so it covers demand variability as well as "
            "interruption randomness.",
            "",
            "| Trace | Policy | Saving vs P1 | Availability | Violation min |",
            "|---|---|---|---|---|",
        ]
        for row in summary["traces"]["per_trace"]:
            saving = row["saving"]
            lines.append(
                f"| {row['trace']} | {_name(row['policy'])} | "
                f"{'–' if saving is None else _pct(saving['mean'], 2)} | "
                f"{row['availability']['mean'] * 100:.3f} % | "
                f"{row['violation_minutes']['mean']:.0f} |"
            )
        lines += [
            "",
            "| Pooled | Pairs | Saving (95 % CI) | Violation min (worst) |",
            "|---|---|---|---|",
        ]
        for c, pooled in summary["traces"]["pooled"].items():
            s = pooled["saving"]
            lines.append(
                f"| {_name(c)} | {pooled['pairs']} | {_pct(s['mean'], 2)} "
                f"[{_pct(s['ci95'][0], 2)}, {_pct(s['ci95'][1], 2)}] | "
                f"{pooled['violation_minutes']['mean']:.0f} "
                f"({pooled['violation_minutes']['worst']:.0f}) |"
            )
        lines.append("")

    if summary.get("volatile"):
        lines += [
            "## Volatile spot price (I1, +/- 20 % sinusoid)",
            "",
            "| Discount | Policy | Monthly cost | Availability | Violation min |",
            "|---|---|---|---|---|",
        ]
        for row in summary["volatile"]:
            lines.append(
                f"| {row['discount'] * 100:.0f} % | {_name(row['policy'])} | "
                f"{_usd(row['monthly_cost_usd'])} | {row['availability']['mean'] * 100:.3f} % | "
                f"{row['violation_minutes']['mean']:.0f} |"
            )
        lines.append("")

    if "ablation" in summary:
        ref = summary["ablation"]["reference"]
        lines += [
            "## Ablation of P3+ (I2, 65 %): remove one mechanism, paired by seed",
            "",
            f"Full P3+: {_usd(ref['monthly_cost_usd'])} per month, "
            f"{ref['violation_minutes']['mean']:.0f} violation min (budget {budget:.1f}).",
            "",
            "| Variant | Δ monthly cost | Δ violation min | Δ launches |",
            "|---|---|---|---|",
        ]
        for row in summary["ablation"]["rows"]:
            lines.append(
                f"| {row['variant']} | {row['delta_cost']['mean']:+,.0f} USD | "
                f"{row['delta_violation_minutes']['mean']:+.0f} | "
                f"{row['delta_launches']['mean']:+,.0f} |"
            )
        lines.append("")

    if figures:
        lines += ["## Figures", ""]
        for name, path in figures.items():
            lines += [f"![{name}]({path})", ""]
    return "\n".join(lines)


def build_optimised_report(runs_dir: Path, out_dir: Path) -> int:
    from spothedge.analysis import figures as fig

    results_path = runs_dir / "results.jsonl"
    if not results_path.exists():
        print(f"no results at {results_path}; run the optimised matrix first")
        return 1
    rows = load_rows(results_path)
    frame = flatten(rows)
    if "trace" in frame:
        frame["trace"] = frame["trace"].fillna("azure")
    summary = build_optimised_summary(frame)

    out_dir.mkdir(parents=True, exist_ok=True)
    figure_dir = out_dir / "figures"
    figure_dir.mkdir(exist_ok=True)
    figures: dict[str, str] = {}
    compare = frame[frame["slice"] == "compare"]
    if not compare.empty:
        figures["(g) cost vs discount, P3+"] = (
            "figures/"
            + fig.figure_a_cost_vs_discount(
                compare,
                figure_dir / "fig_g_cost_vs_discount.png",
                title="(g) Monthly cost vs spot discount: P3+ (exploratory), P3 and P1",
                legend_loc="lower left",
            ).name
        )
        figures["(h) cost vs availability, P3+"] = (
            "figures/"
            + fig.figure_b_pareto(
                compare,
                figure_dir / "fig_h_pareto.png",
                title="(h) Cost vs availability",
                legend_loc="lower left",
            ).name
        )

    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=float) + "\n", encoding="utf-8"
    )
    (out_dir / "summary.md").write_text(render_optimised(summary, figures) + "\n", encoding="utf-8")
    print(f"optimised report: {summary['cells']} cells -> {out_dir / 'summary.md'}")
    for check in summary["checks"]:
        print(f"  {check['policy']:<7} met={check['met']!s:<5} {check['criterion']}")
    return 0
