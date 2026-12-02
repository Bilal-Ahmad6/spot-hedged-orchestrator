"""Report statistics and verdicts on synthetic rows with known answers."""

import json

import numpy as np
import pytest

from spothedge.analysis.stats import bootstrap_mean, mean_ci, paired_reduction, threshold_crossing
from spothedge.report import build_report, build_summary, flatten

# ------------------------------------------------------------------- stats


def test_mean_ci_reports_the_worst_seed_in_the_right_direction():
    cost = mean_ci([10.0, 12.0, 14.0], higher_is_better=False)
    assert cost.mean == 12.0 and cost.worst == 14.0
    avail = mean_ci([0.999, 0.998, 0.9995])
    assert avail.worst == 0.998


def test_bootstrap_is_reproducible_and_brackets_the_mean():
    values = np.linspace(0.2, 0.4, 20)
    first, second = bootstrap_mean(values), bootstrap_mean(values)
    assert first == second
    assert first.ci_low < first.mean < first.ci_high


def test_paired_reduction_is_per_seed_not_from_means():
    # Averaging costs first would give (200-150)/200 = 25 %; paired gives 30 %.
    reduction = paired_reduction([100.0, 300.0], [60.0, 240.0])
    assert reduction.tolist() == pytest.approx([0.40, 0.20])
    assert reduction.mean() == pytest.approx(0.30)


def test_threshold_crossing_interpolates_and_reports_out_of_range():
    assert threshold_crossing([0.4, 0.6, 0.8], [0.10, 0.20, 0.40], 0.30) == pytest.approx(0.7)
    assert threshold_crossing([0.4, 0.8], [0.35, 0.5], 0.30) == 0.4
    assert threshold_crossing([0.4, 0.8], [0.1, 0.2], 0.30) is None


# ------------------------------------------------------------------ summary


def synthetic_rows():
    """P1 costs $1,000; P3's saving rises linearly with the discount: 0.5 x discount."""

    rows = []
    for model in ("independent", "correlated"):
        for discount in (0.40, 0.65, 0.80):
            for seed in range(1, 6):
                noise = (seed - 3) * 0.002
                for policy, cost, avail in (
                    ("p1", 1000.0, 0.9975),
                    ("p3", 1000.0 * (1 - 0.5 * discount - noise), 0.9998),
                ):
                    rows.append(
                        {
                            "cell_id": f"primary/{policy}/{model}/{discount}/seed={seed}",
                            "group_id": f"primary/{policy}/{model}/{discount}",
                            "slice": "primary",
                            "policy": policy,
                            "seed": seed,
                            "params": {"interruption": model, "discount": discount},
                            "demand_sha256": "abc",
                            "horizon_hours": 720.0,
                            "metrics": {
                                "policy": "display-name-must-not-leak",
                                "monthly_cost_usd": cost,
                                "availability": avail,
                                "violation_seconds": 600.0,
                                "violation_minutes": 10.0,
                                "violation_causes": {"startup_delay": 600.0},
                                "p95_p95_ms": 60.0,
                                "lost_in_flight": 0.0,
                                "node_launches": 100,
                            },
                        }
                    )
    return rows


def test_summary_pairs_seeds_and_finds_the_30_percent_discount():
    rows = synthetic_rows()
    frame = flatten(rows)
    assert set(frame["policy"]) == {"p1", "p3"}, "metrics must not overwrite the policy key"
    summary = build_summary(frame, rows)

    savings = {
        (s["interruption"], s["discount"]): s["saving"]["mean"]
        for s in summary["primary"]["savings_p3_vs_p1"]
    }
    assert savings[("correlated", 0.65)] == pytest.approx(0.325)
    threshold = {t["interruption"]: t for t in summary["primary"]["thresholds_p3_vs_p1"]}
    assert threshold["correlated"]["discount_at_mean"] == pytest.approx(0.60)

    verdicts = {v["id"]: v["verdict"] for v in summary["verdicts"]}
    # Saving at 65 % is 32.5 %: H1 passes, so H2's "not reachable at 65 %" fails.
    assert verdicts["H1"] == "PASS"
    assert verdicts["H2"] == "FAIL"
    assert verdicts["A2"] == "PASS"
    assert verdicts["H3 / A3"] == "PASS"


def test_build_report_writes_markdown_json_and_figures(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "results.jsonl").write_text(
        "\n".join(json.dumps(row) for row in synthetic_rows()) + "\n", encoding="utf-8"
    )
    out = tmp_path / "report"
    assert build_report(runs, out) == 0
    markdown = (out / "summary.md").read_text(encoding="utf-8")
    assert "| H1 |" in markdown and "Failure classification" in markdown
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["cells"] == 60  # 2 scenarios x 3 discounts x 5 seeds x 2 policies
    figures = sorted(p.name for p in (out / "figures").iterdir())
    assert figures == ["fig_a_cost_vs_discount.png", "fig_b_pareto.png", "fig_d_savings_cdf.png"]


def test_missing_results_is_an_error(tmp_path):
    assert build_report(tmp_path, tmp_path / "out") == 1


def test_a3_needs_the_minute_budget_as_well_as_availability():
    """docs/03 A3 is ">= 99.9 % (<= 43.2 min/month)".

    The M5 matrix found P3 at 99.98 % of requests served but 58 SLO-violation
    minutes: availability alone said PASS, the pre-registered budget says FAIL.
    """

    rows = synthetic_rows()
    for row in rows:
        if row["policy"] == "p3":
            row["metrics"]["violation_seconds"] = 58 * 60.0
            row["metrics"]["violation_minutes"] = 58.0
    frame = flatten(rows)
    summary = build_summary(frame, rows)
    a3 = next(v for v in summary["verdicts"] if v["id"] == "H3 / A3")
    assert a3["verdict"] == "FAIL"
    assert "58 violation min" in next(iter(a3["evidence"].values()))

    # One seed over budget, means within it: PARTIAL.
    rows = synthetic_rows()
    for row in rows:
        if row["policy"] == "p3" and row["seed"] == 5:
            row["metrics"]["violation_minutes"] = 50.0
    summary = build_summary(flatten(rows), rows)
    a3 = next(v for v in summary["verdicts"] if v["id"] == "H3 / A3")
    assert a3["verdict"] == "PARTIAL"
