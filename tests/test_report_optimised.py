"""Reclaim-response, incremental-cost and P3+ study reporting on synthetic rows."""

import pytest

from spothedge.report import flatten, incremental_cost, reclaim_response
from spothedge.report_optimised import build_optimised_summary, render_optimised


def row(slice_, policy, seed, params, **metrics):
    base = {
        "monthly_cost_usd": 1000.0,
        "availability": 0.9999,
        "violation_seconds": 600.0,
        "violation_minutes": 10.0,
        "violation_causes": {},
        "p95_p95_ms": 50.0,
        "lost_in_flight": 0.0,
        "node_launches": 100,
        "interruption_count": 10,
        "recovery_count": 4,
        "unrecovered_reclaims": 0,
        "recovery_mean_s": 120.0,
        "recovery_p95_s": 180.0,
        "recovery_max_s": 240.0,
        "reschedule_mean_s": 60.0,
        "reschedule_max_s": 120.0,
    }
    base.update(metrics)
    key = "/".join(f"{k}={v}" for k, v in sorted(params.items()))
    return {
        "cell_id": f"{slice_}/{policy}/{key}/seed={seed}",
        "group_id": f"{slice_}/{policy}/{key}",
        "slice": slice_,
        "policy": policy,
        "seed": seed,
        "params": params,
        "demand_sha256": "abc",
        "horizon_hours": 720.0,
        "metrics": base,
    }


def study_rows():
    rows = []
    for seed in range(1, 6):
        for model in ("independent", "correlated"):
            for discount in (0.5, 0.65, 0.8):
                params = {"interruption": model, "discount": discount}
                rows.append(row("compare", "p1", seed, params, monthly_cost_usd=1000.0))
                rows.append(
                    row(
                        "compare",
                        "p3",
                        seed,
                        params,
                        monthly_cost_usd=740.0,
                        violation_minutes=58.0,
                    )
                )
                rows.append(
                    row(
                        "compare",
                        "p3plus",
                        seed,
                        params,
                        monthly_cost_usd=680.0,
                        violation_minutes=30.0,
                    )
                )
        for policy, cost in (("p3", 740.0), ("p3plus", 680.0)):
            rows.append(
                row(
                    "reclaim-cost",
                    policy,
                    seed,
                    {"interruption": "none"},
                    monthly_cost_usd=cost - 20.0,
                    interruption_count=0,
                    recovery_count=0,
                )
            )
            rows.append(
                row(
                    "reclaim-cost",
                    policy,
                    seed,
                    {"interruption": "correlated"},
                    monthly_cost_usd=cost,
                    interruption_count=40,
                    recovery_count=8,
                )
            )
        for variant, delta in (("plus-full", 0.0), ("plus-no-ramp", -15.0)):
            rows.append(
                row(
                    "ablation",
                    "p3plus",
                    seed,
                    {"interruption": "correlated", "variant": variant},
                    monthly_cost_usd=680.0 + delta,
                    violation_minutes=30.0 + (25.0 if delta else 0.0),
                )
            )
        for trace in ("azure", "boot1"):
            params = {"interruption": "correlated", "trace": trace}
            rows.append(row("traces", "p1", seed, params, monthly_cost_usd=1000.0))
            rows.append(row("traces", "p3", seed, params, monthly_cost_usd=740.0))
            rows.append(row("traces", "p3plus", seed, params, monthly_cost_usd=690.0))
    return rows


def test_incremental_cost_pairs_each_run_with_its_calm_twin():
    frame = flatten(study_rows())
    result = {r["policy"]: r for r in incremental_cost(frame[frame["slice"] == "reclaim-cost"])}
    assert result["p3"]["extra_monthly_usd"]["mean"] == pytest.approx(20.0)
    assert result["p3"]["usd_per_notice"]["mean"] == pytest.approx(0.5)
    assert result["p3"]["usd_per_event"]["mean"] == pytest.approx(2.5)


def test_reclaim_response_averages_per_run_statistics():
    frame = flatten(study_rows())
    compare = frame[(frame["slice"] == "compare") & (frame["discount"] == 0.65)]
    table = reclaim_response(compare, ["interruption", "policy"])
    assert {r["policy"] for r in table} == {"p1", "p3", "p3plus"}
    assert table[0]["recovery_mean_s"] == 120.0 and table[0]["events"] == 4.0


def test_study_applies_preregistered_criteria_without_issuing_verdicts():
    summary = build_optimised_summary(flatten(study_rows()))
    checks = {(c["policy"], c["criterion"][:2]): c["met"] for c in summary["checks"]}
    assert checks[("p3", "H1")] is False  # 26 %
    assert checks[("p3plus", "H1")] is True  # 32 %
    assert checks[("p3", "A3")] is False  # 58 min > 43.2
    assert checks[("p3plus", "A3")] is True  # 30 min
    ablation = {r["variant"]: r for r in summary["ablation"]["rows"]}
    assert ablation["plus-no-ramp"]["delta_cost"]["mean"] == pytest.approx(-15.0)
    assert ablation["plus-no-ramp"]["delta_violation_minutes"]["mean"] == pytest.approx(25.0)
    pooled = summary["traces"]["pooled"]["p3plus"]
    assert pooled["pairs"] == 10 and pooled["saving"]["mean"] == pytest.approx(0.31)
    text = render_optimised(summary, {})
    assert "Exploratory, not confirmatory" in text
    assert "verdict" not in text.lower().replace("verdicts for p3", "")
