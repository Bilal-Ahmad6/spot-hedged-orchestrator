# Final spend report

Generated 2026-11-14T19:38:38Z.

## Actual spend (money paid)

- Laptop tiers (T0-T3): **$0.00**
- Live cloud (T4): **$0.00** - no live-cloud run (laptop tiers only)
- **Total: $0.00**

## Modelled spend of the local cluster (illustrative)

| Pool | Nodes | vCPU-hours | Modelled USD |
|---|---|---|---|
| control-plane | 1 | 16.93 | $0.68 |
| on-demand | 1 | 16.87 | $0.67 |
| spot-a | 1 | 16.87 | $0.24 |
| spot-b | 1 | 16.87 | $0.24 |
| **total** | | | **$1.82** |

## Simulated monthly spend per policy (recorded results)

| Policy | Monthly USD | Availability | Source |
|---|---|---|---|
| P0-static-peak | $5,139.20 | 100.000 % | `baseline_p0.json` |
| P1-ondemand-hpa | $2,667.01 | 99.745 % | `baseline_p1.json` |
| P2-fixed-ratio | $1,534.08 | 99.892 % | `baseline_p2.json` |
| P3-hedged | $1,969.17 | 99.978 % | `hedged_p3.json` |

_Only actual_spend is money paid. Modelled and simulated figures use the project price table (US$0.04/vCPU-h on-demand) and are not vendor quotes._
