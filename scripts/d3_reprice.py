"""Re-price P1 and P3 at the published list-price anchor (Deliverable 3 economics).

    python scripts/d3_reprice.py --run evidence/d3_<stamp>

The project's model price table is US$0.04 per on-demand vCPU-hour with a 65 %
spot discount (configs/base.yaml). The published anchor in prices/anchors.json
(Azure Retail Prices API, eastus, Dsv5) is US$0.048 per vCPU-hour on-demand and a
78.9 % spot discount. This script runs the same 30-day simulations under both
price tables and writes reprice_published.json next to the other evidence.
Only the price table changes; trace, seed and interruption model are fixed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spothedge.config import parse_config  # noqa: E402
from spothedge.simulate.interruptions import InterruptionConfig  # noqa: E402
from spothedge.simulate.runner import build_policy, load_demand  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from d3_evidence import regime_summary, simulate  # noqa: E402


def run(raw: dict, demand, seed: int) -> dict:
    config = parse_config(raw)
    out = {}
    for key in ("p1", "p3"):
        _, result, frame = simulate(
            config,
            demand,
            build_policy(key, config),
            InterruptionConfig(
                model="independent",
                correlated_q=config.policy.loss_fraction_q,
                notice_seconds=config.policy.notice_seconds,
            ),
            seed,
        )
        regimes = regime_summary(frame, config.workload.requests_per_vcpu_second, 60.0)
        out[key] = {
            "monthly_usd": result.cost_usd * 730.0 / 720.0,
            "availability": result.availability,
            "violation_minutes": result.violation_seconds / 60.0,
            "cost_per_hour_usd": {g: regimes[g]["cost_per_hour_usd"] for g in regimes},
            "cost_per_million_requests_usd": {
                g: regimes[g]["cost_per_million_requests_usd"] for g in regimes
            },
        }
        print(f"  {key}: ${out[key]['monthly_usd']:,.2f}/month", flush=True)
    out["saving_pct"] = (1 - out["p3"]["monthly_usd"] / out["p1"]["monthly_usd"]) * 100
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    base = yaml.safe_load((ROOT / "configs/base.yaml").read_text(encoding="utf-8"))
    anchors = json.loads((ROOT / "prices/anchors.json").read_text(encoding="utf-8"))
    sku = next(s for s in anchors["referenceSkus"] if s["armSkuName"] == "Standard_D4s_v5")
    demand = load_demand(ROOT / base["workload"]["demandCsv"])

    payload = {
        "anchor": {
            "source": anchors["source"],
            "region": anchors["region"],
            "fetchedAt": anchors["fetchedAt"],
            "sku": sku["armSkuName"],
            "on_demand_usd_per_hour": sku["onDemandUsdPerHour"],
            "spot_usd_per_hour": sku["spotUsdPerHour"],
            "on_demand_usd_per_vcpu_hour": sku["onDemandUsdPerVcpuHour"],
            "implied_spot_discount": sku["impliedSpotDiscount"],
        }
    }
    print("model price table ($0.04/vCPU-h, 65 % discount)")
    payload["model"] = run(base, demand, args.seed)
    published = json.loads(json.dumps(base))
    published["price"]["onDemandUsdPerVcpuHour"] = sku["onDemandUsdPerVcpuHour"]
    published["price"]["spotDiscount"] = round(sku["impliedSpotDiscount"], 4)
    print(
        f"published anchor (${sku['onDemandUsdPerVcpuHour']}/vCPU-h, "
        f"{sku['impliedSpotDiscount']:.1%} discount)"
    )
    payload["published"] = run(published, demand, args.seed)
    out = Path(args.run) / "reprice_published.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {out}; saving model {payload['model']['saving_pct']:.1f} % -> "
        f"published {payload['published']['saving_pct']:.1f} %"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
