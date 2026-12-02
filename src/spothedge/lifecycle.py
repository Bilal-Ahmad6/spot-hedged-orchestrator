"""End-of-life: the final spend report (objective 5, acceptance criterion A8).

The proposal's local exit workflow is: stop new requests, drain replicas,
export experiment and configuration data, delete cluster resources, and produce
a final spend report. ``scripts/teardown.py`` performs the cluster steps; this
module computes the report, kept pure so it is testable without a cluster.

The report separates three kinds of money, because conflating them is the
easiest way to mislead a reader:

* **actual spend** - what was paid. For the laptop tiers this is $0; the
  optional live-cloud run is entered by hand from the provider's bill;
* **modelled cluster spend** - what the local cluster's nodes *would* have cost
  at the project's price table for as long as they existed (pool from the
  ``spothedge.io/pool`` label, spot discounted). This is an illustration, not a
  charge;
* **simulated spend** - the modelled monthly cost of each policy from the
  recorded simulator results, i.e. the project's actual findings.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from spothedge.model.types import Pool, PriceTable

POOL_LABEL = "spothedge.io/pool"


@dataclass(frozen=True, slots=True)
class NodeLifetime:
    name: str
    pool: str
    vcpu: float
    created: datetime


def parse_kubectl_nodes(payload: Mapping[str, Any] | str) -> list[NodeLifetime]:
    """Nodes from ``kubectl get nodes -o json`` (pool label, CPU capacity, creation time)."""

    if isinstance(payload, str):
        payload = json.loads(payload)
    nodes = []
    for item in payload.get("items", []):
        meta = item.get("metadata", {})
        labels = meta.get("labels") or {}
        capacity = (item.get("status") or {}).get("capacity") or {}
        cpu = str(capacity.get("cpu", "0"))
        vcpu = float(cpu[:-1]) / 1000.0 if cpu.endswith("m") else float(cpu)
        created = datetime.fromisoformat(meta["creationTimestamp"].replace("Z", "+00:00"))
        nodes.append(
            NodeLifetime(
                name=meta.get("name", "?"),
                pool=labels.get(POOL_LABEL, "control-plane"),
                vcpu=vcpu,
                created=created,
            )
        )
    return nodes


def modelled_cluster_spend(
    nodes: Iterable[NodeLifetime], now: datetime, prices: PriceTable
) -> dict[str, Any]:
    """Price each node's lifetime at the project price table, grouped by pool.

    Nodes without a pool label (the kind control plane) are priced as
    on-demand: a managed control plane is excluded from the policy comparison,
    but it is still capacity someone pays for, so it is shown, not hidden.
    """

    by_pool: dict[str, dict[str, float]] = {}
    for node in nodes:
        hours = max(0.0, (now - node.created).total_seconds() / 3600.0)
        try:
            pool = Pool(node.pool)
        except ValueError:
            pool = Pool.ON_DEMAND
        usd = node.vcpu * hours * prices.usd_per_vcpu_hour(pool)
        entry = by_pool.setdefault(node.pool, {"nodes": 0, "vcpu_hours": 0.0, "usd": 0.0})
        entry["nodes"] += 1
        entry["vcpu_hours"] += node.vcpu * hours
        entry["usd"] += usd
    total = sum(entry["usd"] for entry in by_pool.values())
    return {
        "by_pool": {k: {kk: round(vv, 4) for kk, vv in v.items()} for k, v in by_pool.items()},
        "total_usd": round(total, 4),
    }


def simulated_spend(results_dir: Path) -> list[dict[str, Any]]:
    """Recorded 30-day policy results, normalised to a 730-hour month."""

    rows = []
    for path in sorted(results_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict) or "cost_usd" not in data or "policy" not in data:
            continue
        hours = data.get("ticks", 43_200) / 60.0
        rows.append(
            {
                "source": path.name,
                "policy": data["policy"],
                "cost_usd": round(data["cost_usd"], 2),
                "monthly_usd": round(data["cost_usd"] / hours * 730.0, 2),
                "availability": data.get("availability"),
            }
        )
    return rows


def spend_report(
    cluster: dict[str, Any] | None,
    simulated: list[dict[str, Any]],
    cloud_spend_usd: float = 0.0,
    cloud_note: str = "no live-cloud run (laptop tiers only)",
    now: datetime | None = None,
) -> dict[str, Any]:
    return {
        "generated_at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "actual_spend_usd": {
            "laptop_tiers": 0.0,
            "live_cloud": round(cloud_spend_usd, 2),
            "total": round(cloud_spend_usd, 2),
            "note": cloud_note,
        },
        "modelled_cluster_spend": cluster,
        "simulated_monthly_spend": simulated,
        "disclaimer": "Only actual_spend is money paid. Modelled and simulated figures use "
        "the project price table (US$0.04/vCPU-h on-demand) and are not vendor quotes.",
    }


def render_spend_markdown(report: dict[str, Any]) -> str:
    actual = report["actual_spend_usd"]
    lines = [
        "# Final spend report",
        "",
        f"Generated {report['generated_at']}.",
        "",
        "## Actual spend (money paid)",
        "",
        f"- Laptop tiers (T0-T3): **${actual['laptop_tiers']:.2f}**",
        f"- Live cloud (T4): **${actual['live_cloud']:.2f}** - {actual['note']}",
        f"- **Total: ${actual['total']:.2f}**",
        "",
    ]
    cluster = report.get("modelled_cluster_spend")
    if cluster:
        lines += [
            "## Modelled spend of the local cluster (illustrative)",
            "",
            "| Pool | Nodes | vCPU-hours | Modelled USD |",
            "|---|---|---|---|",
        ]
        for pool, entry in sorted(cluster["by_pool"].items()):
            lines.append(
                f"| {pool} | {entry['nodes']:g} | {entry['vcpu_hours']:.2f} | ${entry['usd']:.2f} |"
            )
        lines += [f"| **total** | | | **${cluster['total_usd']:.2f}** |", ""]
    if report.get("simulated_monthly_spend"):
        lines += [
            "## Simulated monthly spend per policy (recorded results)",
            "",
            "| Policy | Monthly USD | Availability | Source |",
            "|---|---|---|---|",
        ]
        for row in report["simulated_monthly_spend"]:
            avail = row["availability"]
            avail_text = f"{avail * 100:.3f} %" if avail is not None else "n/a"
            lines.append(
                f"| {row['policy']} | ${row['monthly_usd']:,.2f} | {avail_text} | "
                f"`{row['source']}` |"
            )
        lines.append("")
    lines += [f"_{report['disclaimer']}_", ""]
    return "\n".join(lines)
