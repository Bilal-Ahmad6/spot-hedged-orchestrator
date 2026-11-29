"""Build the evaluation report from matrix results.

``spothedge report build --runs experiments/runs/m5 --out report`` reads
``results.jsonl`` (one row per simulated cell, written by the matrix runner) and
the exemplar time series, and writes:

* ``report/summary.json`` - every number below, machine-readable;
* ``report/summary.md``   - the tables, with each hypothesis's verdict;
* ``report/figures/fig_{a..f}_*.png`` - figures (a)-(f).

Rules from docs/03 section 9 that this module enforces:

* every mean comes with a 95 % CI and the **worst** seed;
* savings are **paired by seed** (computed per seed, then averaged, with a
  bootstrap CI), never computed from averaged costs;
* each hypothesis gets a PASS / FAIL / PARTIAL verdict against the
  pre-registered criterion - including the ones that fail.

Sections whose slice is absent are skipped, so a partial matrix still reports.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from spothedge.analysis.failures import (
    CAUSE_DESCRIPTIONS,
    classify_run,
    error_budget_minutes,
    failure_table,
)
from spothedge.analysis.stats import (
    bootstrap_mean,
    mean_ci,
    paired_reduction,
    threshold_crossing,
)

SAVING_TARGET = 0.30
AVAILABILITY_TARGET = 0.999
POLICY_NAMES = {
    "p0": "P0 static peak",
    "p1": "P1 on-demand HPA+CA",
    "p2": "P2 fixed 70/30",
    "p3": "P3 hedged",
    "p3plus": "P3+ hedged, optimised",
    "p3plus2": "P3+ v2 hedged, confirmatory",
}

# ------------------------------------------------------------------ loading


def load_rows(results_path: Path) -> list[dict]:
    rows = []
    with results_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # torn last line of a run still in progress
    return rows


def flatten(rows: Iterable[dict]) -> pd.DataFrame:
    """One flat record per cell: identifiers, resolved parameters, scalar metrics."""

    records = []
    for row in rows:
        record = {
            "cell_id": row["cell_id"],
            "group_id": row["group_id"],
            "slice": row["slice"],
            "policy": row["policy"],
            "seed": row["seed"],
            "horizon_hours": row.get("horizon_hours", 720.0),
        }
        params = {k: v for k, v in row["params"].items() if k != "policyOptions"}
        record.update(params)
        record["demand_sha256"] = row.get("demand_sha256")
        for name, value in row["metrics"].items():
            # Metrics never overwrite identifiers: the engine's display name
            # ("P3-hedged") lives under metrics["policy"], the key ("p3") above.
            if name in record:
                record[f"result_{name}"] = value
            elif not isinstance(value, dict | list):
                record[name] = value
        verdict = classify_run(row["metrics"], record["horizon_hours"], AVAILABILITY_TARGET)
        record["slo_pass"] = not verdict.failed
        record["dominant_cause"] = verdict.dominant_cause
        records.append(record)
    frame = pd.DataFrame.from_records(records)
    if "variant" not in frame:
        frame["variant"] = None
    return frame


# ---------------------------------------------------------------- sections


def _est(values, higher_is_better=True) -> dict:
    return mean_ci(list(values), higher_is_better=higher_is_better).to_dict()


def policy_table(frame: pd.DataFrame, keys: list[str]) -> list[dict]:
    """Per-group means with CI and worst seed for the headline metrics."""

    table = []
    for key, group in frame.groupby(keys, dropna=False, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "seeds": int(len(group)),
                "monthly_cost_usd": _est(group["monthly_cost_usd"], higher_is_better=False),
                "availability": _est(group["availability"]),
                "violation_minutes": _est(group["violation_minutes"], higher_is_better=False),
                "p95_p95_ms": _est(group["p95_p95_ms"], higher_is_better=False),
                "lost_in_flight": _est(group["lost_in_flight"], higher_is_better=False),
                "node_launches": _est(group["node_launches"], higher_is_better=False),
                "slo_failure_rate": round(float((~group["slo_pass"]).mean()), 4),
            }
        )
    return table


def paired_savings(
    frame: pd.DataFrame, keys: list[str], baseline: str, candidate: str
) -> list[dict]:
    """Per-seed paired cost reduction of ``candidate`` vs ``baseline`` for each group."""

    output = []
    for key, group in frame.groupby(keys, dropna=False, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        base = group[group["policy"] == baseline].set_index("seed")
        cand = group[group["policy"] == candidate].set_index("seed")
        seeds = sorted(set(base.index) & set(cand.index))
        if not seeds:
            continue
        saving = paired_reduction(
            base.loc[seeds, "monthly_cost_usd"], cand.loc[seeds, "monthly_cost_usd"]
        )
        avail_delta = (
            cand.loc[seeds, "availability"].to_numpy() - base.loc[seeds, "availability"].to_numpy()
        )
        output.append(
            {
                **dict(zip(keys, key, strict=True)),
                "baseline": baseline,
                "candidate": candidate,
                "saving": bootstrap_mean(saving).to_dict(),
                "seeds_reaching_target": round(float((saving >= SAVING_TARGET).mean()), 4),
                "availability_delta_pp": bootstrap_mean(avail_delta * 100).to_dict(),
            }
        )
    return output


def discount_thresholds(savings: list[dict], group_key: str) -> list[dict]:
    """Discount at which the mean (and the CI bounds) of the saving reach 30 %."""

    by_group: dict[Any, list[dict]] = {}
    for row in savings:
        by_group.setdefault(row[group_key], []).append(row)
    output = []
    for group, rows in sorted(by_group.items(), key=lambda kv: str(kv[0])):
        xs = [row["discount"] for row in rows]
        output.append(
            {
                group_key: group,
                "discount_at_mean": threshold_crossing(
                    xs, [r["saving"]["mean"] for r in rows], SAVING_TARGET
                ),
                # Pessimistic: the CI's lower bound reaches 30 %.
                "discount_at_ci_low": threshold_crossing(
                    xs, [r["saving"]["ci95"][0] for r in rows], SAVING_TARGET
                ),
                "max_mean_saving": max(r["saving"]["mean"] for r in rows),
                "swept": sorted(xs),
            }
        )
    return output


def paired_vs_reference(
    frame: pd.DataFrame,
    reference: pd.DataFrame,
    keys: list[str],
    match: list[str],
    metric: str,
) -> list[dict]:
    """Paired difference of ``metric`` between each group and a reference cell.

    Used by the ablation and volatile slices, whose reference ("full policy",
    "static price") lives in the primary slice with the same seeds.
    """

    output = []
    for key, group in frame.groupby(keys, dropna=False, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        mask = pd.Series(True, index=reference.index)
        for name in match:
            mask &= reference[name] == group[name].iloc[0]
        ref = reference[mask].set_index("seed")[metric]
        own = group.set_index("seed")[metric]
        seeds = sorted(set(ref.index) & set(own.index))
        if not seeds:
            continue
        delta = own.loc[seeds].to_numpy() - ref.loc[seeds].to_numpy()
        output.append(
            {
                **dict(zip(keys, key, strict=True)),
                "metric": metric,
                "reference_mean": float(ref.loc[seeds].mean()),
                "mean": float(own.loc[seeds].mean()),
                "delta": bootstrap_mean(delta).to_dict(),
            }
        )
    return output


# --------------------------------------------------------------- verdicts


def reclaim_response(frame: pd.DataFrame, keys: list[str]) -> list[dict]:
    """Proposal Table 7: how each policy responds to reclaims.

    Interruptions are node-level notices; an *event* merges the notices of one
    tick. Recovery and reschedule times are per event (see ``ReclaimEvent`` in
    the engine); the mean over seeds of each run's mean / p95 / max is reported.
    """

    if "recovery_count" not in frame:
        return []
    table = []
    for key, group in frame.groupby(keys, dropna=False, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        if group["interruption_count"].sum() == 0:
            continue

        def mean_of(column: str, group: pd.DataFrame = group) -> float | None:
            if column not in group:
                return None
            values = group[column].dropna()
            return float(values.mean()) if not values.empty else None

        table.append(
            {
                **dict(zip(keys, key, strict=True)),
                "seeds": int(len(group)),
                "interruptions": mean_of("interruption_count"),
                "events": mean_of("recovery_count"),
                "unrecovered": mean_of("unrecovered_reclaims"),
                "reschedule_mean_s": mean_of("reschedule_mean_s"),
                "reschedule_max_s": mean_of("reschedule_max_s"),
                "recovery_mean_s": mean_of("recovery_mean_s"),
                "recovery_p95_s": mean_of("recovery_p95_s"),
                "recovery_max_s": mean_of("recovery_max_s"),
                "lost_in_flight": mean_of("lost_in_flight"),
            }
        )
    return table


def incremental_cost(frame: pd.DataFrame) -> list[dict]:
    """Extra cost per interruption: each run paired with the same policy and
    seed under no interruptions (``reclaim-cost`` slice)."""

    rows = []
    calm = frame[frame["interruption"] == "none"]
    for (policy, model), group in frame[frame["interruption"] != "none"].groupby(
        ["policy", "interruption"], sort=True
    ):
        reference = calm[calm["policy"] == policy].set_index("seed")["monthly_cost_usd"]
        per_notice, per_event, extra = [], [], []
        for _, row in group.iterrows():
            if row["seed"] not in reference.index or not row["interruption_count"]:
                continue
            delta = row["monthly_cost_usd"] - reference[row["seed"]]
            extra.append(delta)
            per_notice.append(delta / row["interruption_count"])
            events = (row.get("recovery_count") or 0) + (row.get("unrecovered_reclaims") or 0)
            if events:
                per_event.append(delta / events)
        if extra:
            rows.append(
                {
                    "policy": policy,
                    "interruption": model,
                    "seeds": len(extra),
                    "extra_monthly_usd": _est(extra, higher_is_better=False),
                    "usd_per_notice": _est(per_notice, higher_is_better=False),
                    "usd_per_event": _est(per_event, higher_is_better=False) if per_event else None,
                }
            )
    return rows


def render_reclaim_section(
    response: list[dict], increments: list[dict], subheading: str | None = None
) -> list[str]:
    header = [
        "| Scenario | Policy | Notices | Events | Reschedule mean / max (s) | "
        "Recovery mean / p95 / max (s) | Unrecovered | Lost in flight (req) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    if subheading:
        lines = [f"### {subheading}", "", *header]
    else:
        lines = [
            "## Reclaim response (Proposal Table 7)",
            "",
            "Per 30-day run, mean over seeds. *Notices* are node-level reclaims; an *event* "
            "merges the notices of one tick. *Reschedule*: notice until replacement capacity "
            "is ordered (committed capacity outside the reclaimed nodes is back to its "
            "pre-notice level). *Recovery*: notice until ready capacity outside the reclaimed "
            "nodes is back to 99 % of its pre-notice level, or of the current plan if demand "
            "has fallen. Times are quantised to the 60 s tick.",
            "",
            *header,
        ]

    def num(value, digits=0):
        return "–" if value is None else f"{value:,.{digits}f}"

    for row in response:
        scenario = row.get("interruption", "")
        if "noticeSeconds" in row:
            scenario = f"{scenario} notice {row['noticeSeconds']:g} s, q={row.get('q', 0):g}"
        lines.append(
            f"| {scenario} | {POLICY_NAMES.get(row['policy'], row['policy'])} | "
            f"{num(row['interruptions'])} | {num(row['events'])} | "
            f"{num(row['reschedule_mean_s'])} / {num(row['reschedule_max_s'])} | "
            f"{num(row['recovery_mean_s'])} / {num(row['recovery_p95_s'])} / "
            f"{num(row['recovery_max_s'])} | {num(row['unrecovered'], 1)} | "
            f"{num(row['lost_in_flight'], 1)} |"
        )
    lines.append("")
    if increments:
        lines += [
            "### Incremental cost per interruption",
            "",
            "Each run is paired with the same policy and seed under no interruptions, so the "
            "difference is what reclaims cost (replacement nodes billed during boot and "
            "drain overlap, plus the policy's reaction).",
            "",
            "| Policy | Scenario | Extra cost per month | Per notice | Per event |",
            "|---|---|---|---|---|",
        ]
        for row in increments:
            per_event = row["usd_per_event"]
            lines.append(
                f"| {POLICY_NAMES.get(row['policy'], row['policy'])} | {row['interruption']} | "
                f"{_usd(row['extra_monthly_usd'])} | ${row['usd_per_notice']['mean']:.3f} | "
                f"{'–' if per_event is None else f'${per_event["mean"]:.3f}'} |"
            )
        lines.append("")
    return lines


def _disc(value: float | None) -> str:
    return "not within 40-80 %" if value is None else f"{value * 100:.1f} %"


def hypothesis_verdicts(summary: dict) -> list[dict]:
    """PASS/FAIL against the criteria pre-registered in docs/03 sections 1 and 10.

    Evidence values are pre-formatted strings so the precision that matters for
    each claim (one decimal for savings, three for availability) is fixed here.
    """

    verdicts = []
    savings = summary.get("primary", {}).get("savings_p3_vs_p1", [])
    thresholds = summary.get("primary", {}).get("thresholds_p3_vs_p1", [])
    at_base = [s for s in savings if math.isclose(s["discount"], 0.65)]

    if at_base:
        verdicts.append(
            {
                "id": "H1",
                "claim": ">= 30 % cheaper than P1 at a 65 % discount, discrete packing "
                "(CI lower bound >= 30 % in every scenario)",
                "verdict": "PASS"
                if all(s["saving"]["ci95"][0] >= SAVING_TARGET for s in at_base)
                else "FAIL",
                "evidence": {
                    s["interruption"]: f"{s['saving']['mean'] * 100:.2f} % "
                    f"[{s['saving']['ci95'][0] * 100:.2f}, {s['saving']['ci95'][1] * 100:.2f}]"
                    for s in at_base
                },
            }
        )

    if at_base and thresholds:
        not_at_base = all(s["saving"]["ci95"][1] < SAVING_TARGET for s in at_base)
        reached_above = all(
            t["discount_at_mean"] is not None and 0.65 < t["discount_at_mean"] <= 0.80 + 1e-9
            for t in thresholds
        )
        verdicts.append(
            {
                "id": "H2",
                "claim": "30 % is NOT reached at 65 % but IS reached at a deeper discount "
                "(predicted >= 75 %)",
                "verdict": "PASS" if not_at_base and reached_above else "FAIL",
                "evidence": {
                    t["interruption"]: "mean reaches 30 % at " + _disc(t["discount_at_mean"])
                    for t in thresholds
                },
            }
        )

    if thresholds:
        reached = [t for t in thresholds if t["discount_at_ci_low"] is not None]
        verdicts.append(
            {
                "id": "A2",
                "claim": ">= 30 % saving at some discount in 61-80 %, with the whole CI above 30 %",
                "verdict": "PASS"
                if len(reached) == len(thresholds)
                else ("PARTIAL" if reached else "FAIL"),
                "evidence": {
                    t["interruption"]: "CI lower bound reaches 30 % at "
                    + _disc(t["discount_at_ci_low"])
                    for t in thresholds
                },
            }
        )

    a3_rows = summary.get("availability_a3", [])
    if a3_rows:
        # docs/03 A3 is ">= 99.9 % (<= 43.2 min/month)": both halves must hold.
        # Request-weighted availability can pass while the time-based SLO
        # (p95 latency or served fraction, per minute) blows the error budget.
        budget = error_budget_minutes(summary.get("horizon_days", 30.0) * 24.0)

        def _minutes(row: dict, key: str) -> float:
            return row.get("violation_minutes", {}).get(key, 0.0)

        mean_fail = [
            r
            for r in a3_rows
            if r["availability"]["mean"] < AVAILABILITY_TARGET or _minutes(r, "mean") > budget
        ]
        worst_fail = [
            r
            for r in a3_rows
            if r["availability"]["worst"] < AVAILABILITY_TARGET or _minutes(r, "worst") > budget
        ]
        verdicts.append(
            {
                "id": "H3 / A3",
                "claim": f"P3 availability >= 99.9 % and <= {budget:.1f} violation min "
                "under I1 and I2 at q <= 1/2",
                "verdict": "PASS" if not worst_fail else ("PARTIAL" if not mean_fail else "FAIL"),
                "evidence": {
                    r["case"]: f"{r['availability']['mean'] * 100:.3f} % "
                    f"(worst seed {r['availability']['worst'] * 100:.3f} %), "
                    f"{_minutes(r, 'mean'):.0f} violation min (worst {_minutes(r, 'worst'):.0f})"
                    for r in a3_rows
                },
                "note": f"{len(mean_fail)} of {len(a3_rows)} case(s) miss a target on the mean, "
                f"{len(worst_fail)} on the worst seed"
                if worst_fail
                else "every seed of every case meets both targets",
            }
        )

    a4 = summary.get("abrupt_loss_a4", [])
    if a4:
        zero_notice = [r for r in a4 if r["noticeSeconds"] == 0]
        with_notice = [r for r in a4 if r["noticeSeconds"] >= 30]
        nonzero_at_0 = bool(zero_notice) and all(
            r["lost_in_flight"]["mean"] > 0 for r in zero_notice
        )
        zero_with_notice = all(r["lost_in_flight"]["mean"] == 0 for r in with_notice)
        verdicts.append(
            {
                "id": "H4 / A4 (simulated)",
                "claim": "in-flight loss > 0 with 0 s notice; zero with >= 30 s notice",
                "verdict": "PASS" if nonzero_at_0 and zero_with_notice else "FAIL",
                "evidence": {
                    f"notice {r['noticeSeconds']} s, q={r['q']:g}": (
                        f"{r['lost_in_flight']['mean']:,.1f} req"
                    )
                    for r in a4
                },
            }
        )
    return verdicts


# ------------------------------------------------------------------- build


def build_summary(frame: pd.DataFrame, rows: list[dict]) -> dict:
    summary: dict[str, Any] = {
        "cells": int(len(frame)),
        "horizon_days": float(frame["horizon_hours"].max() / 24.0),
        "slices": {},
    }
    for name, group in frame.groupby("slice"):
        summary["slices"][name] = int(len(group))
    summary["demand_sha256"] = (
        sorted(frame["demand_sha256"].unique()) if "demand_sha256" in frame else None
    )

    primary = frame[frame["slice"] == "primary"]
    if not primary.empty:
        savings = paired_savings(primary, ["interruption", "discount"], "p1", "p3")
        summary["primary"] = {
            "table": policy_table(primary, ["interruption", "discount", "policy"]),
            "savings_p3_vs_p1": savings,
            "savings_p2_vs_p1": paired_savings(primary, ["interruption", "discount"], "p1", "p2"),
            "thresholds_p3_vs_p1": discount_thresholds(savings, "interruption"),
        }

    headroom = frame[frame["slice"] == "headroom"]
    if not headroom.empty:
        keys = ["drainHeadroomVcpu", "headroomH", "discount"]
        h_savings = paired_savings(headroom, keys, "p1", "p3")
        summary["headroom"] = {
            "table": policy_table(headroom, ["policy", *keys]),
            "savings_p3_vs_p1": h_savings,
        }

    sensitivity = frame[frame["slice"] == "sensitivity"]
    if not sensitivity.empty:
        summary["sensitivity"] = {
            "table": policy_table(sensitivity, ["q", "leadTimeSeconds", "noticeSeconds"])
        }
        a4 = policy_table(sensitivity[sensitivity["leadTimeSeconds"] == 90], ["noticeSeconds", "q"])
        summary["abrupt_loss_a4"] = a4

    # A3 evidence: P3 under I1 and I2 at q <= 1/2, base discount, base lead/notice.
    a3 = []
    if not primary.empty:
        for model in ("independent", "correlated"):
            subset = primary[
                (primary["policy"] == "p3")
                & (primary["interruption"] == model)
                & (primary["discount"] == 0.65)
            ]
            if not subset.empty:
                a3.append(
                    {
                        "case": f"{model} q=1/6 (primary)",
                        "availability": _est(subset["availability"]),
                        "violation_minutes": _est(
                            subset["violation_minutes"], higher_is_better=False
                        ),
                    }
                )
    if not sensitivity.empty:
        base = sensitivity[
            (sensitivity["leadTimeSeconds"] == 90) & (sensitivity["noticeSeconds"] == 120)
        ]
        for q, subset in base.groupby("q"):
            if q <= 0.5 + 1e-9:
                a3.append(
                    {
                        "case": f"correlated q={q:g} (sensitivity)",
                        "availability": _est(subset["availability"]),
                        "violation_minutes": _est(
                            subset["violation_minutes"], higher_is_better=False
                        ),
                    }
                )
    summary["availability_a3"] = a3

    volatile = frame[frame["slice"] == "volatile"]
    if not volatile.empty and not primary.empty:
        reference = primary[primary["interruption"] == "independent"]
        summary["volatile"] = paired_vs_reference(
            volatile,
            reference,
            ["policy", "discount"],
            ["policy", "discount"],
            "monthly_cost_usd",
        )

    ablation = frame[frame["slice"] == "ablation"]
    if not ablation.empty and not primary.empty:
        reference = primary[(primary["interruption"] == "correlated") & (primary["policy"] == "p3")]
        summary["ablation"] = {
            metric: paired_vs_reference(
                ablation, reference, ["variant", "discount"], ["discount"], metric
            )
            for metric in ("monthly_cost_usd", "availability", "violation_minutes")
        }

    if not primary.empty:
        summary["reclaim_response"] = reclaim_response(
            primary[primary["discount"] == 0.65], ["interruption", "policy"]
        )
    if not sensitivity.empty:
        summary["reclaim_response_sensitivity"] = reclaim_response(
            sensitivity[sensitivity["leadTimeSeconds"] == 90],
            ["policy", "noticeSeconds", "q"],
        )

    summary["failures"] = failure_table(
        rows, by=("slice", "policy", "interruption"), min_availability=AVAILABILITY_TARGET
    )
    summary["verdicts"] = hypothesis_verdicts(summary)
    return summary


# ---------------------------------------------------------------- markdown


def _pct(value: float | None, digits: int = 1) -> str:
    return (
        "n/a"
        if value is None or (isinstance(value, float) and math.isnan(value))
        else f"{value * 100:.{digits}f} %"
    )


def _usd(estimate: dict) -> str:
    return f"${estimate['mean']:,.0f} ± {estimate['mean'] - estimate['ci95'][0]:,.0f}"


def render_markdown(summary: dict, figures: dict[str, str], exemplar: dict | None) -> str:
    lines = ["# M5 evaluation report", ""]
    lines += [
        f"Generated from **{summary['cells']:,} simulated runs** of "
        f"{summary.get('horizon_days', 30):g} days each "
        f"({', '.join(f'{k} {v}' for k, v in summary['slices'].items())}). "
        "Trace hash: `" + ", ".join(h[:12] for h in summary.get("demand_sha256") or []) + "`.",
        "",
        "All means are over seeds with a 95 % CI; savings are paired per seed with a "
        "10,000-resample bootstrap CI (docs/03 §9). Costs are normalised to a 730-hour month.",
        "",
        "## Hypotheses",
        "",
        "| ID | Pre-registered claim | Verdict | Evidence |",
        "|---|---|---|---|",
    ]
    for verdict in summary.get("verdicts", []):
        evidence = "; ".join(f"{k}: {v}" for k, v in verdict["evidence"].items())
        if verdict.get("note"):
            evidence += f" ({verdict['note']})"
        lines.append(
            f"| {verdict['id']} | {verdict['claim']} | **{verdict['verdict']}** | {evidence} |"
        )
    lines.append("")

    primary = summary.get("primary")
    if primary:
        lines += ["## Primary comparison (h = 0.15, assumed q = 1/6, 120 s notice)", ""]
        lines += [
            "### Paired saving of P3 vs P1",
            "",
            "| Scenario | Discount | Mean saving (95 % CI) | Seeds ≥ 30 % | Δ availability (pp) |",
            "|---|---|---|---|---|",
        ]
        for row in primary["savings_p3_vs_p1"]:
            saving = row["saving"]
            lines.append(
                f"| {row['interruption']} | {row['discount'] * 100:.0f} % | "
                f"{saving['mean'] * 100:.2f} % [{saving['ci95'][0] * 100:.2f}, "
                f"{saving['ci95'][1] * 100:.2f}] | {row['seeds_reaching_target'] * 100:.0f} % | "
                f"{row['availability_delta_pp']['mean']:+.3f} |"
            )
        lines += [
            "",
            "### Discount needed for a 30 % saving",
            "",
            "| Scenario | Mean reaches 30 % at | CI lower bound reaches 30 % at | "
            "Best mean saving in sweep |",
            "|---|---|---|---|",
        ]
        for row in primary["thresholds_p3_vs_p1"]:

            def fmt(x):
                return "above the swept range" if x is None else f"{x * 100:.1f} %"

            lines.append(
                f"| {row['interruption']} | {fmt(row['discount_at_mean'])} | "
                f"{fmt(row['discount_at_ci_low'])} | "
                f"{row['max_mean_saving'] * 100:.1f} % |"
            )
        lines += [
            "",
            "### All policies at the 65 % base discount",
            "",
            "| Scenario | Policy | Monthly cost | Availability (worst seed) | "
            "Violation min | p95 of p95 (ms) | SLO fail rate | Launches |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for row in primary["table"]:
            if not math.isclose(row["discount"], 0.65):
                continue
            lines.append(
                f"| {row['interruption']} | {POLICY_NAMES[row['policy']]} | "
                f"{_usd(row['monthly_cost_usd'])} | "
                f"{row['availability']['mean'] * 100:.3f} % "
                f"({row['availability']['worst'] * 100:.3f} %) | "
                f"{row['violation_minutes']['mean']:.0f} | "
                f"{row['p95_p95_ms']['mean']:.0f} | {row['slo_failure_rate'] * 100:.0f} % | "
                f"{row['node_launches']['mean']:,.0f} |"
            )
        lines.append("")

    headroom = summary.get("headroom")
    if headroom:
        lines += [
            "## Headroom and drain-headroom (H2), I2 correlated",
            "",
            "| Drain headroom (vCPU) | h | Discount | P3 saving vs P1 | Δ availability (pp) |",
            "|---|---|---|---|---|",
        ]
        for row in headroom["savings_p3_vs_p1"]:
            lines.append(
                f"| {row['drainHeadroomVcpu']:g} | {row['headroomH']:g} | "
                f"{row['discount'] * 100:.0f} % | {row['saving']['mean'] * 100:.1f} % | "
                f"{row['availability_delta_pp']['mean']:+.3f} |"
            )
        lines.append("")

    if summary.get("availability_a3"):
        lines += [
            "## Availability under stress (A3, P3)",
            "",
            "| Case | Mean availability | Worst seed | Violation min (worst) |",
            "|---|---|---|---|",
        ]
        for row in summary["availability_a3"]:
            lines.append(
                f"| {row['case']} | {row['availability']['mean'] * 100:.4f} % | "
                f"{row['availability']['worst'] * 100:.4f} % | "
                f"{row.get('violation_minutes', {}).get('mean', 0.0):.0f} "
                f"({row.get('violation_minutes', {}).get('worst', 0.0):.0f}) |"
            )
        lines.append("")

    sensitivity = summary.get("sensitivity")
    if sensitivity:
        lines += [
            "## Sensitivity (P3, I2): realised q × lead time × notice",
            "",
            "| q | Lead (s) | Notice (s) | Monthly cost | Availability (worst) | "
            "Violation min | Lost in-flight req. |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in sensitivity["table"]:
            lines.append(
                f"| {row['q']:g} | {row['leadTimeSeconds']} | {row['noticeSeconds']} | "
                f"{_usd(row['monthly_cost_usd'])} | {row['availability']['mean'] * 100:.3f} % "
                f"({row['availability']['worst'] * 100:.3f} %) | "
                f"{row['violation_minutes']['mean']:.0f} | {row['lost_in_flight']['mean']:,.1f} |"
            )
        lines.append("")

    if summary.get("ablation"):
        lines += [
            "## Ablation (P3, I2): remove one mechanism, paired against the full policy",
            "",
            "| Variant | Discount | Δ monthly cost | Δ availability (pp) | Δ violation min |",
            "|---|---|---|---|---|",
        ]
        ablation = summary["ablation"]
        for cost, avail, viol in zip(
            ablation["monthly_cost_usd"],
            ablation["availability"],
            ablation["violation_minutes"],
            strict=True,
        ):
            lines.append(
                f"| {cost['variant']} | {cost['discount'] * 100:.0f} % | "
                f"{cost['delta']['mean']:+,.0f} USD | {avail['delta']['mean'] * 100:+.3f} | "
                f"{viol['delta']['mean']:+.0f} |"
            )
        lines.append("")

    if summary.get("volatile"):
        lines += [
            "## Volatile spot price (±20 %, 6 h period), I1",
            "",
            "| Policy | Discount | Static-price cost | Volatile-price cost | Δ |",
            "|---|---|---|---|---|",
        ]
        for row in summary["volatile"]:
            lines.append(
                f"| {POLICY_NAMES[row['policy']]} | {row['discount'] * 100:.0f} % | "
                f"${row['reference_mean']:,.0f} | ${row['mean']:,.0f} | "
                f"{row['delta']['mean']:+,.2f} USD |"
            )
        lines.append("")

    if summary.get("reclaim_response"):
        lines += render_reclaim_section(summary["reclaim_response"], [])
        if summary.get("reclaim_response_sensitivity"):
            lines += render_reclaim_section(
                summary["reclaim_response_sensitivity"],
                [],
                subheading="P3 under losses beyond the assumed q (sensitivity slice, lead 90 s)",
            )

    lines += [
        "## Failure classification",
        "",
        "A run fails when availability < 99.9 % or violation minutes exceed the 43.2-min "
        "budget. Each violating minute is attributed to one cause (precedence order):",
        "",
    ]
    for cause, text in CAUSE_DESCRIPTIONS.items():
        lines.append(f"- `{cause}`: {text}")
    lines += [
        "",
        "| Slice | Policy | Scenario | Runs | Failed | Dominant causes of failed runs | "
        "Mean violation min by cause (all runs) |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in summary.get("failures", []):
        dominant = ", ".join(f"{k} ×{v}" for k, v in row["dominant_cause_counts"].items()) or "–"
        causes = (
            ", ".join(
                f"{k} {v:g}" for k, v in list(row["mean_violation_minutes_by_cause"].items())[:3]
            )
            or "–"
        )
        lines.append(
            f"| {row['slice']} | {row['policy']} | {row['interruption']} | "
            f"{row['runs']} | {row['failed']} | {dominant} | {causes} |"
        )
    lines.append("")

    if exemplar:
        lines += [
            "## Forecaster (exemplar run)",
            "",
            f"P90 coverage **{exemplar['p90_coverage'] * 100:.1f} %** (target 90 %), "
            f"MAPE of the P90 {exemplar['p90_mape'] * 100:.1f} %, "
            f"Eq. (1) slack negative in {exemplar['slack_negative_fraction'] * 100:.2f} % "
            "of ticks.",
            "",
        ]

    if figures:
        lines += ["## Figures", ""]
        for name, path in figures.items():
            lines.append(f"![{name}]({path})")
            lines.append("")
    return "\n".join(lines)


def build_report(runs_dir: Path, out_dir: Path) -> int:
    """Entry point for ``spothedge report build``. Returns an exit code."""

    from spothedge.analysis import figures as fig

    results_path = runs_dir / "results.jsonl"
    if not results_path.exists():
        print(f"no results at {results_path}; run `spothedge sim matrix` first")
        return 1
    rows = load_rows(results_path)
    frame = flatten(rows)
    if "demand_sha256" not in frame:
        frame["demand_sha256"] = [row.get("demand_sha256") for row in rows]
    summary = build_summary(frame, rows)

    out_dir.mkdir(parents=True, exist_ok=True)
    figure_dir = out_dir / "figures"
    figure_dir.mkdir(exist_ok=True)
    figures: dict[str, str] = {}
    primary = frame[frame["slice"] == "primary"]
    if not primary.empty:
        figures["(a) cost vs discount"] = fig.figure_a_cost_vs_discount(
            primary, figure_dir / "fig_a_cost_vs_discount.png"
        ).name
        figures["(b) cost vs availability"] = fig.figure_b_pareto(
            primary, figure_dir / "fig_b_pareto.png"
        ).name
        figures["(d) savings CDF"] = fig.figure_d_savings_cdf(
            primary, figure_dir / "fig_d_savings_cdf.png"
        ).name

    exemplar_stats = None
    series_path = runs_dir / "exemplar" / "timeseries.csv.gz"
    if series_path.exists():
        series = pd.read_csv(series_path)
        figures["(c) correlated event"] = fig.figure_c_event(
            series, figure_dir / "fig_c_event.png"
        ).name
        figures["(e) survival slack"] = fig.figure_e_slack(
            series, figure_dir / "fig_e_slack.png"
        ).name
        figures["(f) forecast vs actual"] = fig.figure_f_forecast(
            series, figure_dir / "fig_f_forecast.png"
        ).name
        exemplar_stats = fig.forecast_diagnostics(series)
        summary["exemplar"] = exemplar_stats

    figures = dict(sorted(figures.items()))
    links = {name: f"figures/{filename}" for name, filename in figures.items()}
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=float) + "\n", encoding="utf-8"
    )
    (out_dir / "summary.md").write_text(
        render_markdown(summary, links, exemplar_stats) + "\n", encoding="utf-8"
    )
    print(f"report: {summary['cells']} cells -> {out_dir / 'summary.md'}")
    for verdict in summary["verdicts"]:
        print(f"  {verdict['id']:<20} {verdict['verdict']}")
    return 0
