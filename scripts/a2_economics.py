"""Two-sided economic model for the Assignment 2 report (section 3.5).

    python scripts/a2_regimes.py      # first: simulator figures per demand regime
    python scripts/a2_economics.py    # -> experiments/results/a2_economics.json
                                      #    docs/assignment2/generated-economics.md

Three parties, each with C_monthly = C_compute + C_storage + C_network + C_operations
+ C_other, R_monthly = sum(billable units x price) and Profit = R - C:

* **customer**: a platform team running the reference service (40-160 vCPU), under
  P1 (on-demand autoscaling), P3 (our hedge, official), P3+ v2 (exploratory) and a
  private fixed-capacity cluster sized for peak;
* **vendor**: us, selling the orchestrator as a managed platform service for a share
  of the verified saving;
* **cloud provider**: the AWS-like operator selling idle capacity as spot.

Simulator outputs are read from ``experiments/results/a2_regimes.json``; every other
input is in ``experiments/configs/a2_economics.yaml`` with its provenance tag. Nothing
here changes a simulated number.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DISCOUNTS = (0.40, 0.50, 0.65, 0.75, 0.80)


def money(x: float) -> str:
    return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"


# --------------------------------------------------------------------------- customer


def customer_cloud(a: dict, pol: dict, p1_compute: float, label: str, hedged: bool) -> dict:
    """Monthly customer cost for one cloud policy."""

    aws, w, pf, st = a["aws"], a["workload"], a["platform"], a["staff"]
    hours = a["model_prices"]["hours_per_month"]
    od = a["model_prices"]["on_demand_usd_per_vcpu_hour"]
    m = hours / 720.0
    requests = pol["total_requests"] * m
    rps = requests / (hours * 3600.0)
    launches = pol["node_launches_30d"] * m

    eks = aws["eks_cluster_usd_per_hour"] * hours
    monitoring = pf["monitoring_node_vcpu"] * od * hours
    compute = pol["monthly_usd"] + eks + monitoring

    node_hours = pol["node_hours_30d"] * m + hours  # + the monitoring node
    ebs_roots = node_hours * w["node_root_volume_gb"] * aws["ebs_gp3_usd_per_gb_month"] / hours
    storage = (
        ebs_roots
        + pf["prometheus_volume_gb"] * aws["ebs_gp3_usd_per_gb_month"]
        + pf["s3_retained_gb"] * aws["s3_usd_per_gb_month"]
    )

    egress_gb = requests * w["response_kb"] / 1e6
    egress = egress_gb * aws["egress_usd_per_gb"]
    gb_per_hour = rps * (w["request_kb"] + w["response_kb"]) * 3600 / 1e6
    lcu = max(gb_per_hour, rps * w["new_connection_fraction"] / 25.0)
    alb = aws["alb_usd_per_hour"] * hours + lcu * aws["alb_usd_per_lcu_hour"] * hours
    nat_gb = launches * w["image_size_gb"] + pf["nat_gb_other_per_month"]
    nat = (
        pf["availability_zones"] * aws["nat_usd_per_hour"] * hours + nat_gb * aws["nat_usd_per_gb"]
    )
    network = egress + alb + nat

    fte = st["customer_fte_cloud_p1"] + (st["customer_fte_cloud_p3_extra"] if hedged else 0.0)
    operations = fte * st["fte_usd_per_month"]

    v = a["vendor"]
    saving = p1_compute - pol["monthly_usd"]
    fee = max(v["fee_floor_usd_per_cluster_month"], v["fee_share_of_verified_saving"] * saving)
    other = fee if hedged else 0.0

    total = compute + storage + network + operations + other
    return {
        "label": label,
        "compute": compute,
        "compute_nodes": pol["monthly_usd"],
        "eks": eks,
        "monitoring_node": monitoring,
        "storage": storage,
        "ebs_node_roots": ebs_roots,
        "network": network,
        "egress": egress,
        "egress_gb": egress_gb,
        "alb": alb,
        "alb_lcu": lcu,
        "nat": nat,
        "nat_gb": nat_gb,
        "operations": operations,
        "fte": fte,
        "other": other,
        "vendor_fee": other,
        "compute_saving_vs_p1": saving if hedged else 0.0,
        "total": total,
        "requests_per_month": requests,
        "cost_per_million_requests": total / requests * 1e6,
        "launches_per_month": launches,
    }


def customer_private(a: dict, requests: float) -> dict:
    p, st, hours = a["private_alternative"], a["staff"], a["model_prices"]["hours_per_month"]
    servers = (
        math.ceil(p["peak_vcpu"] * (1 + p["headroom_h"]) / p["server_vcpu"]) + p["spare_servers"]
    )
    capex = servers * p["server_capex_usd"] + p["network_capex_usd"]
    compute = servers * p["server_capex_usd"] / p["amortisation_months"] + (
        servers * p["colocation_usd_per_server_month"]
    )
    network = p["network_capex_usd"] / p["amortisation_months"] + p["transit_usd_per_month"]
    operations = st["customer_fte_private"] * st["fte_usd_per_month"]
    total = compute + network + operations
    return {
        "label": "Private cluster sized for peak (non-cloud)",
        "servers": servers,
        "installed_vcpu": servers * p["server_vcpu"],
        "capex_upfront": capex,
        "compute": compute,
        "storage": 0.0,
        "network": network,
        "operations": operations,
        "other": 0.0,
        "total": total,
        "requests_per_month": requests,
        "cost_per_million_requests": total / requests * 1e6,
        "hours": hours,
    }


def regime_cost_per_million(a: dict, row: dict, pol: dict) -> dict:
    """Cost per million requests in each demand regime.

    Node compute is the exact per-regime cost from the simulator; every other cost is
    spread as a fixed hourly cost plus a per-request variable cost (egress, ALB bytes).
    """

    hours = a["model_prices"]["hours_per_month"]
    w, aws = a["workload"], a["aws"]
    variable_per_m = (w["response_kb"] / 1e6) * 1e6 * aws["egress_usd_per_gb"] + (
        (w["request_kb"] + w["response_kb"]) / 1e6
    ) * 1e6 * aws["alb_usd_per_lcu_hour"]
    variable_month = variable_per_m * row["requests_per_month"] / 1e6
    fixed_per_hour = (row["total"] - row["compute_nodes"] - variable_month) / hours
    out = {}
    for name, r in pol["regimes"].items():
        per_hour = r["cost_per_hour_usd"] + fixed_per_hour
        req_per_hour = r["mean_requests_per_s"] * 3600
        out[name] = per_hour / req_per_hour * 1e6 + variable_per_m
    return out


def private_regime_cost(private: dict, regimes: dict) -> dict:
    per_hour = private["total"] / private["hours"]
    return {k: per_hour / (r["mean_requests_per_s"] * 3600) * 1e6 for k, r in regimes.items()}


def p3_cost_at_discount(pol: dict, discount: float, base_discount: float) -> float:
    """P3's monthly node cost at another discount: same node mix, rescaled spot price.

    Valid while discount > assumed q (the break-even), where the hedge's allocation does
    not depend on the price (docs/07 section 4). Cross-checked against the matrix.
    """

    by_pool = pol["cost_by_pool_30d_usd"]
    on_demand = by_pool["on-demand"]
    spot = sum(v for k, v in by_pool.items() if k != "on-demand")
    return (on_demand + spot * (1 - discount) / (1 - base_discount)) * 730.0 / 720.0


# --------------------------------------------------------------------------- vendor


def vendor_month(a: dict, customers: int, fee_per_customer: float) -> dict:
    v, aws, st = a["vendor"], a["aws"], a["staff"]
    hours = a["model_prices"]["hours_per_month"]
    od = a["model_prices"]["on_demand_usd_per_vcpu_hour"]
    vcpu = v["hosting_base_vcpu"] + v["hosting_vcpu_per_25_customers"] * math.ceil(customers / 25)
    compute = aws["eks_cluster_usd_per_hour"] * hours + vcpu * od * hours
    storage = customers * v["storage_gb_per_customer"] * aws["ebs_gp3_usd_per_gb_month"]
    network = (
        aws["alb_usd_per_hour"] * hours
        + 3 * aws["nat_usd_per_hour"] * hours
        + customers * v["egress_gb_per_customer"] * aws["egress_usd_per_gb"]
    )
    fte = v["core_fte"] + v["support_fte_per_customer"] * customers
    operations = fte * st["fte_usd_per_month"]
    revenue = customers * fee_per_customer
    other = v["tooling_usd_per_month"] + v["payment_processing_share"] * revenue
    cost = compute + storage + network + operations + other
    return {
        "customers": customers,
        "fee_per_customer": fee_per_customer,
        "revenue": revenue,
        "compute": compute,
        "hosting_vcpu": vcpu,
        "storage": storage,
        "network": network,
        "operations": operations,
        "fte": fte,
        "other": other,
        "cost": cost,
        "profit": revenue - cost,
        "margin": (revenue - cost) / revenue if revenue else float("-inf"),
        "cost_per_customer": cost / customers,
    }


def break_even_customers(a: dict, fee: float, limit: int = 100000) -> int | None:
    for n in range(1, limit):
        if vendor_month(a, n, fee)["profit"] >= 0:
            return n
    return None


def initial_investment(a: dict) -> float:
    inv, st = a["vendor"]["initial_investment"], a["staff"]
    hourly = st["fte_usd_per_month"] / st["hours_per_fte_month"]
    return (
        inv["development_hours"] * hourly
        + inv["security_review_usd"]
        + inv["legal_and_company_usd"]
        + inv["pilot_cloud_usd"]
    )


# --------------------------------------------------------------------------- cloud provider


def provider_month(a: dict, utilisation: float, with_spot: bool) -> dict:
    c, mp = a["cloud_provider"], a["model_prices"]
    hours = mp["hours_per_month"]
    od_price = mp["on_demand_usd_per_vcpu_hour"]
    spot_price = od_price * (1 - mp["spot_discount"])
    pool = c["pool_vcpu"]
    od = pool * utilisation
    spot = (pool - od) * c["spot_fill_of_idle"] if with_spot else 0.0
    displaced = (pool - od) * c["spot_fill_of_idle"] * c["displacement_fraction"]
    if not with_spot:
        od += displaced  # those buyers pay on-demand when no spot market exists
    used = od + spot
    revenue_od = od * od_price * hours
    revenue_spot = spot * spot_price * hours
    fixed = pool * (c["fully_loaded_cost_usd_per_vcpu_hour"] - c["marginal_cost_usd_per_vcpu_hour"])
    cost = (fixed + used * c["marginal_cost_usd_per_vcpu_hour"]) * hours
    revenue = revenue_od + revenue_spot
    return {
        "on_demand_vcpu": od,
        "spot_vcpu": spot,
        "idle_vcpu": pool - used,
        "revenue_on_demand": revenue_od,
        "revenue_spot": revenue_spot,
        "revenue": revenue,
        "cost": cost,
        "profit": revenue - cost,
        "margin": (revenue - cost) / revenue,
    }


def provider_break_even_displacement(a: dict) -> float:
    mp, c = a["model_prices"], a["cloud_provider"]
    od = mp["on_demand_usd_per_vcpu_hour"]
    spot = od * (1 - mp["spot_discount"])
    marginal = c["marginal_cost_usd_per_vcpu_hour"]
    return (spot - marginal) / (od - marginal)


# --------------------------------------------------------------------------- build


def build(a: dict, regimes: dict) -> dict:
    pols = regimes["policies"]
    p1c = pols["p1"]["monthly_usd"]
    cust = {
        "p1": customer_cloud(a, pols["p1"], p1c, "Cloud, on-demand autoscaling (P1)", False),
        "p3": customer_cloud(a, pols["p3"], p1c, "Cloud + orchestrator, P3 (official)", True),
        "p3plus2": customer_cloud(
            a, pols["p3plus2"], p1c, "Cloud + orchestrator, P3+ v2 (exploratory)", True
        ),
    }
    private = customer_private(a, cust["p1"]["requests_per_month"])
    regime_cpm = {k: regime_cost_per_million(a, cust[k], pols[k]) for k in cust}
    regime_cpm["private"] = private_regime_cost(private, pols["p1"]["regimes"])

    migration = (
        a["migration"]["engineer_hours"]
        * a["staff"]["fte_usd_per_month"]
        / a["staff"]["hours_per_fte_month"]
        + a["migration"]["staging_cloud_usd"]
    )
    net = {k: cust["p1"]["total"] - cust[k]["total"] for k in ("p3", "p3plus2")}
    payback = {k: (migration / v if v > 0 else None) for k, v in net.items()}

    base_d = a["model_prices"]["spot_discount"]
    v = a["vendor"]
    sens = []
    for d in DISCOUNTS:
        p3 = p3_cost_at_discount(pols["p3"], d, base_d)
        saving = p1c - p3
        fee = max(v["fee_floor_usd_per_cluster_month"], v["fee_share_of_verified_saving"] * saving)
        extra = cust["p3"]["total"] - cust["p3"]["compute_nodes"] - cust["p3"]["vendor_fee"]
        extra -= cust["p1"]["total"] - cust["p1"]["compute_nodes"]
        customer_net = saving - fee - extra
        sens.append(
            {
                "discount": d,
                "p3_node_cost": p3,
                "compute_saving": saving,
                "compute_saving_pct": saving / p1c,
                "fee": fee,
                "customer_net_saving": customer_net,
                "vendor_break_even_customers": break_even_customers(a, fee),
                "advice": "turn spot off (below break-even)" if saving <= 0 else "hedge",
            }
        )
    # discount at which the customer's total (incl. fee and churn costs) equals P1
    lo, hi = 0.17, 0.95
    for _ in range(60):
        mid = (lo + hi) / 2
        p3 = p3_cost_at_discount(pols["p3"], mid, base_d)
        fee = max(
            v["fee_floor_usd_per_cluster_month"], v["fee_share_of_verified_saving"] * (p1c - p3)
        )
        extra = (cust["p3"]["total"] - cust["p3"]["compute_nodes"] - cust["p3"]["vendor_fee"]) - (
            cust["p1"]["total"] - cust["p1"]["compute_nodes"]
        )
        if p1c - p3 - fee - extra > 0:
            hi = mid
        else:
            lo = mid
    customer_total_break_even_discount = hi

    ps = a["private_sensitivity"]
    private_cases = {}
    for name, change in (
        ("base", {}),
        ("24x7 on-call (1.0 FTE)", {"staff.customer_fte_private": ps["ops_fte_24x7"]}),
        ("server capex -30 %", {"private.server_capex_usd": ps["capex_factor_low"]}),
        ("server capex +30 %", {"private.server_capex_usd": ps["capex_factor_high"]}),
        ("36-month refresh", {"private.amortisation_months": ps["amortisation_months_short"]}),
    ):
        b = json.loads(json.dumps(a))
        for key, value in change.items():
            section, field = key.split(".")
            section = "private_alternative" if section == "private" else section
            if field == "server_capex_usd":
                b[section][field] *= value
            else:
                b[section][field] = value
        case = customer_private(b, cust["p1"]["requests_per_month"])
        private_cases[name] = {
            "total": case["total"],
            "capex_upfront": case["capex_upfront"],
            "p3_minus_private": cust["p3"]["total"] - case["total"],
        }

    fee_ref = cust["p3"]["vendor_fee"]
    vend = {k: vendor_month(a, n, fee_ref) for k, n in v["scenarios_customers"].items()}
    rec = v["recommended_pricing"]
    fee_rec = (
        rec["platform_fee_usd_per_cluster_month"]
        + rec["share_of_verified_saving"] * cust["p3"]["compute_saving_vs_p1"]
    )
    vend_rec = {k: vendor_month(a, n, fee_rec) for k, n in v["scenarios_customers"].items()}
    invest = initial_investment(a)
    fte_sens = {}
    for factor in (0.5, 1.0, 1.5):
        b = json.loads(json.dumps(a))
        b["staff"]["fte_usd_per_month"] *= factor
        fte_sens[f"{factor:.1f}x"] = break_even_customers(b, fee_ref)
    size_sens = {f"{s:.1f}x": break_even_customers(a, fee_ref * s) for s in (0.5, 1.0, 2.0)}

    t = a["termination"]
    hourly = a["staff"]["fte_usd_per_month"] / a["staff"]["hours_per_fte_month"]
    days_per_month = a["model_prices"]["hours_per_month"] / 24.0
    node_gap = pols["p1"]["monthly_usd"] - pols["p3"]["monthly_usd"]
    termination = {
        "customer_exit": t["customer_exit_engineer_hours"] * hourly
        + t["transition_days_on_demand"] / days_per_month * node_gap,
        "customer_exit_transition_premium": t["transition_days_on_demand"]
        / days_per_month
        * node_gap,
        "vendor_exit_per_customer": t["vendor_exit_support_hours"] * hourly,
        "migration_second_cluster": t["migration_engineer_hours"] * hourly
        + t["migration_overlap_days"] / days_per_month * pols["p1"]["monthly_usd"],
        "migration_overlap_capacity": t["migration_overlap_days"]
        / days_per_month
        * pols["p1"]["monthly_usd"],
        "decision_log_mb_per_month": a["workload"]["decision_record_kb"]
        * a["model_prices"]["hours_per_month"]
        * 60
        / 1000.0,
    }

    prov = {}
    for k, u in a["cloud_provider"]["on_demand_utilisation"].items():
        with_spot = provider_month(a, u, True)
        without = provider_month(a, u, False)
        prov[k] = {
            "utilisation": u,
            "with_spot": with_spot,
            "without_spot": without,
            "spot_gain": with_spot["profit"] - without["profit"],
        }

    return {
        "customer": {
            **cust,
            "private": private,
            "regime_cost_per_million_requests": regime_cpm,
            "migration_one_time": migration,
            "net_saving_vs_p1": net,
            "payback_months": payback,
            "net_saving_vs_private": {k: private["total"] - cust[k]["total"] for k in cust},
            "discount_sensitivity": sens,
            "total_cost_break_even_discount": customer_total_break_even_discount,
            "private_sensitivity": private_cases,
            "net_saving_vs_p1_recommended_pricing": net["p3"] + fee_ref - fee_rec,
        },
        "vendor": {
            "fee_per_reference_customer": fee_ref,
            "scenarios": vend,
            "recommended": {
                "fee_per_reference_customer": fee_rec,
                "scenarios": vend_rec,
                "break_even_customers": break_even_customers(a, fee_rec),
                "payback_months_normal": invest / vend_rec["normal"]["profit"]
                if vend_rec["normal"]["profit"] > 0
                else None,
                "break_even_by_customer_size": {
                    f"{s:.1f}x": break_even_customers(
                        a,
                        rec["platform_fee_usd_per_cluster_month"]
                        + rec["share_of_verified_saving"] * cust["p3"]["compute_saving_vs_p1"] * s,
                    )
                    for s in (0.5, 1.0, 2.0)
                },
            },
            "break_even_customers": break_even_customers(a, fee_ref),
            "initial_investment": invest,
            "payback_months_normal": invest / vend["normal"]["profit"]
            if vend["normal"]["profit"] > 0
            else None,
            "break_even_by_fte_cost": fte_sens,
            "break_even_by_customer_size": size_sens,
        },
        "termination": termination,
        "cloud_provider": {
            "scenarios": prov,
            "break_even_displacement": provider_break_even_displacement(a),
        },
    }


def markdown(e: dict) -> str:
    c, v, p = e["customer"], e["vendor"], e["cloud_provider"]
    keys = ("p1", "p3", "p3plus2", "private")
    lines = ["<!-- generated by scripts/a2_economics.py; do not edit by hand -->", ""]
    lines += ["### Customer: monthly operating cost (C_monthly)", ""]
    lines += ["| Component | " + " | ".join(c[k]["label"] for k in keys) + " |"]
    lines += ["|---|" + "---:|" * len(keys)]
    for comp in ("compute", "storage", "network", "operations", "other", "total"):
        name = "**Total**" if comp == "total" else f"C_{comp}"
        lines += [f"| {name} | " + " | ".join(money(c[k][comp]) for k in keys) + " |"]
    lines += [
        "| Cost per million requests | "
        + " | ".join(money(c[k]["cost_per_million_requests"]) for k in keys)
        + " |",
        "",
    ]
    lines += ["### Customer: cost per million requests by demand regime", ""]
    lines += ["| Regime | " + " | ".join(c[k]["label"] for k in keys) + " |"]
    lines += ["|---|" + "---:|" * len(keys)]
    for r in ("low", "normal", "peak"):
        cpm = c["regime_cost_per_million_requests"]
        lines += [f"| {r} | " + " | ".join(money(cpm[k][r]) for k in keys) + " |"]
    lines += ["", "### Customer: spot-discount sensitivity (P3, official)", ""]
    lines += [
        "| Discount | P3 node cost | Compute saving vs P1 | Vendor fee | Customer net saving "
        "| Vendor break-even customers |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for s in c["discount_sensitivity"]:
        lines += [
            f"| {s['discount']:.0%} | {money(s['p3_node_cost'])} | {money(s['compute_saving'])} "
            f"({s['compute_saving_pct']:.1%}) | {money(s['fee'])} | "
            f"{money(s['customer_net_saving'])} | {s['vendor_break_even_customers']} |"
        ]
    lines += ["", "### Customer: private-cluster sensitivity", ""]
    lines += [
        "| Case | Private total / month | Upfront capex | P3 total minus private |",
        "|---|---:|---:|---:|",
    ]
    for name, s in c["private_sensitivity"].items():
        lines += [
            f"| {name} | {money(s['total'])} | {money(s['capex_upfront'])} | "
            f"{money(s['p3_minus_private'])} |"
        ]
    lines += [
        "",
        f"### Vendor: monthly P&L, A1 pricing (20 % of saving, "
        f"{money(v['fee_per_reference_customer'])} per reference customer)",
        "",
    ]
    lines += vendor_table(v["scenarios"])
    r = v["recommended"]
    lines += [
        "",
        f"### Vendor: monthly P&L, recommended pricing ($99 + 15 % of saving, "
        f"{money(r['fee_per_reference_customer'])} per reference customer)",
        "",
    ]
    lines += vendor_table(r["scenarios"])
    lines += ["", "### Cloud provider: 10,000-vCPU pool, monthly", ""]
    lines += [
        "| Scenario | On-demand util. | Spot vCPU | Revenue (OD + spot) | Profit with spot "
        "| Profit without spot | Gain from spot | Margin with spot |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, s in p["scenarios"].items():
        w = s["with_spot"]
        lines += [
            f"| {k} | {s['utilisation']:.0%} | {w['spot_vcpu']:,.0f} | {money(w['revenue'])} | "
            f"{money(w['profit'])} | {money(s['without_spot']['profit'])} | "
            f"{money(s['spot_gain'])} | {w['margin']:.1%} |"
        ]
    return "\n".join(lines) + "\n"


def vendor_table(sc: dict) -> list[str]:
    lines = ["| | Low | Normal | Peak |", "|---|---:|---:|---:|"]
    rows = [
        ("Customers", lambda x: f"{x['customers']}"),
        ("R_monthly", lambda x: money(x["revenue"])),
        ("C_compute", lambda x: money(x["compute"])),
        ("C_storage", lambda x: money(x["storage"])),
        ("C_network", lambda x: money(x["network"])),
        ("C_operations", lambda x: money(x["operations"])),
        ("C_other", lambda x: money(x["other"])),
        ("C_monthly", lambda x: money(x["cost"])),
        ("**Profit**", lambda x: money(x["profit"])),
        ("Margin", lambda x: f"{x['margin']:.1%}"),
        ("Cost per customer", lambda x: money(x["cost_per_customer"])),
    ]
    for name, f in rows:
        lines += [f"| {name} | " + " | ".join(f(sc[k]) for k in ("low", "normal", "peak")) + " |"]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--assumptions", default=str(ROOT / "experiments/configs/a2_economics.yaml")
    )
    parser.add_argument("--regimes", default=str(ROOT / "experiments/results/a2_regimes.json"))
    parser.add_argument("--out", default=str(ROOT / "experiments/results/a2_economics.json"))
    parser.add_argument("--tables", default=str(ROOT / "docs/assignment2/generated-economics.md"))
    args = parser.parse_args(argv)

    assumptions = yaml.safe_load(Path(args.assumptions).read_text())
    regimes = json.loads(Path(args.regimes).read_text())
    result = build(assumptions, regimes)
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n")
    tables = Path(args.tables)
    tables.parent.mkdir(parents=True, exist_ok=True)
    tables.write_text(markdown(result), encoding="utf-8")
    print(markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
