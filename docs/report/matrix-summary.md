# M5 evaluation report

Generated from **2,820 simulated runs** of 30 days each (ablation 240, headroom 900, primary 1200, sensitivity 360, volatile 120). Trace hash: `7eb8f5f2ff45`.

All means are over seeds with a 95 % CI; savings are paired per seed with a 10,000-resample bootstrap CI (docs/03 §9). Costs are normalised to a 730-hour month.

## Hypotheses

| ID | Pre-registered claim | Verdict | Evidence |
|---|---|---|---|
| H1 | >= 30 % cheaper than P1 at a 65 % discount, discrete packing (CI lower bound >= 30 % in every scenario) | **FAIL** | correlated: 26.05 % [26.05, 26.05]; independent: 26.15 % [26.14, 26.16]; peak: 26.05 % [26.05, 26.05] |
| H2 | 30 % is NOT reached at 65 % but IS reached at a deeper discount (predicted >= 75 %) | **PASS** | correlated: mean reaches 30 % at 68.4 %; independent: mean reaches 30 % at 68.3 %; peak: mean reaches 30 % at 68.4 % |
| A2 | >= 30 % saving at some discount in 61-80 %, with the whole CI above 30 % | **PASS** | correlated: CI lower bound reaches 30 % at 68.4 %; independent: CI lower bound reaches 30 % at 68.3 %; peak: CI lower bound reaches 30 % at 68.4 % |
| H3 / A3 | P3 availability >= 99.9 % and <= 43.2 violation min under I1 and I2 at q <= 1/2 | **FAIL** | independent q=1/6 (primary): 99.978 % (worst seed 99.976 %), 60 violation min (worst 63); correlated q=1/6 (primary): 99.980 % (worst seed 99.979 %), 58 violation min (worst 58); correlated q=0.1667 (sensitivity): 99.980 % (worst seed 99.980 %), 58 violation min (worst 58); correlated q=0.3333 (sensitivity): 99.980 % (worst seed 99.979 %), 58 violation min (worst 59); correlated q=0.5 (sensitivity): 99.980 % (worst seed 99.979 %), 59 violation min (worst 60) (5 of 5 case(s) miss a target on the mean, 5 on the worst seed) |
| H4 / A4 (simulated) | in-flight loss > 0 with 0 s notice; zero with >= 30 s notice | **PASS** | notice 0 s, q=0.1667: 113.7 req; notice 0 s, q=0.3333: 206.1 req; notice 0 s, q=0.5: 305.2 req; notice 0 s, q=1: 611.5 req; notice 30 s, q=0.1667: 0.0 req; notice 30 s, q=0.3333: 0.0 req; notice 30 s, q=0.5: 0.0 req; notice 30 s, q=1: 0.0 req; notice 120 s, q=0.1667: 0.0 req; notice 120 s, q=0.3333: 0.0 req; notice 120 s, q=0.5: 0.0 req; notice 120 s, q=1: 0.0 req |

## Primary comparison (h = 0.15, assumed q = 1/6, 120 s notice)

### Paired saving of P3 vs P1

| Scenario | Discount | Mean saving (95 % CI) | Seeds ≥ 30 % | Δ availability (pp) |
|---|---|---|---|---|
| correlated | 40 % | -2.96 % [-2.96, -2.96] | 0 % | +0.234 |
| correlated | 50 % | 8.64 % [8.64, 8.64] | 0 % | +0.234 |
| correlated | 65 % | 26.05 % [26.05, 26.05] | 0 % | +0.234 |
| correlated | 75 % | 37.65 % [37.65, 37.65] | 100 % | +0.234 |
| correlated | 80 % | 43.45 % [43.45, 43.45] | 100 % | +0.234 |
| independent | 40 % | -2.77 % [-2.78, -2.76] | 0 % | +0.233 |
| independent | 50 % | 8.80 % [8.78, 8.81] | 0 % | +0.233 |
| independent | 65 % | 26.15 % [26.14, 26.16] | 0 % | +0.233 |
| independent | 75 % | 37.71 % [37.71, 37.72] | 100 % | +0.233 |
| independent | 80 % | 43.50 % [43.49, 43.50] | 100 % | +0.233 |
| peak | 40 % | -2.96 % [-2.96, -2.96] | 0 % | +0.234 |
| peak | 50 % | 8.64 % [8.64, 8.65] | 0 % | +0.234 |
| peak | 65 % | 26.05 % [26.05, 26.05] | 0 % | +0.234 |
| peak | 75 % | 37.66 % [37.65, 37.66] | 100 % | +0.234 |
| peak | 80 % | 43.46 % [43.46, 43.46] | 100 % | +0.234 |

### Discount needed for a 30 % saving

| Scenario | Mean reaches 30 % at | CI lower bound reaches 30 % at | Best mean saving in sweep |
|---|---|---|---|
| correlated | 68.4 % | 68.4 % | 43.5 % |
| independent | 68.3 % | 68.3 % | 43.5 % |
| peak | 68.4 % | 68.4 % | 43.5 % |

### All policies at the 65 % base discount

| Scenario | Policy | Monthly cost | Availability (worst seed) | Violation min | p95 of p95 (ms) | SLO fail rate | Launches |
|---|---|---|---|---|---|---|---|
| correlated | P0 static peak | $5,139 ± 0 | 100.000 % (100.000 %) | 0 | 46 | 0 % | 11 |
| correlated | P1 on-demand HPA+CA | $2,667 ± 0 | 99.745 % (99.745 %) | 1224 | 55 | 100 % | 2,735 |
| correlated | P2 fixed 70/30 | $1,534 ± 0 | 99.894 % (99.893 %) | 299 | 46 | 100 % | 4,646 |
| correlated | P3 hedged | $1,972 ± 0 | 99.980 % (99.979 %) | 58 | 46 | 100 % | 11,023 |
| independent | P0 static peak | $5,139 ± 0 | 100.000 % (100.000 %) | 0 | 46 | 0 % | 11 |
| independent | P1 on-demand HPA+CA | $2,667 ± 0 | 99.745 % (99.745 %) | 1224 | 55 | 100 % | 2,735 |
| independent | P2 fixed 70/30 | $1,534 ± 0 | 99.893 % (99.892 %) | 301 | 46 | 100 % | 4,847 |
| independent | P3 hedged | $1,970 ± 0 | 99.978 % (99.976 %) | 60 | 46 | 100 % | 11,498 |
| peak | P0 static peak | $5,139 ± 0 | 100.000 % (100.000 %) | 0 | 46 | 0 % | 11 |
| peak | P1 on-demand HPA+CA | $2,667 ± 0 | 99.745 % (99.745 %) | 1224 | 55 | 100 % | 2,735 |
| peak | P2 fixed 70/30 | $1,534 ± 0 | 99.894 % (99.894 %) | 297 | 46 | 100 % | 4,620 |
| peak | P3 hedged | $1,972 ± 0 | 99.980 % (99.980 %) | 58 | 46 | 100 % | 10,972 |

## Headroom and drain-headroom (H2), I2 correlated

| Drain headroom (vCPU) | h | Discount | P3 saving vs P1 | Δ availability (pp) |
|---|---|---|---|---|
| 0 | 0 | 40 % | 5.6 % | +1.471 |
| 0 | 0 | 50 % | 16.2 % | +1.471 |
| 0 | 0 | 65 % | 32.1 % | +1.471 |
| 0 | 0 | 75 % | 42.7 % | +1.471 |
| 0 | 0 | 80 % | 48.0 % | +1.471 |
| 0 | 0.15 | 40 % | 4.6 % | +0.203 |
| 0 | 0.15 | 50 % | 15.3 % | +0.203 |
| 0 | 0.15 | 65 % | 31.4 % | +0.203 |
| 0 | 0.15 | 75 % | 42.1 % | +0.203 |
| 0 | 0.15 | 80 % | 47.5 % | +0.203 |
| 0 | 0.3 | 40 % | 4.4 % | +0.067 |
| 0 | 0.3 | 50 % | 15.2 % | +0.067 |
| 0 | 0.3 | 65 % | 31.4 % | +0.067 |
| 0 | 0.3 | 75 % | 42.2 % | +0.067 |
| 0 | 0.3 | 80 % | 47.5 % | +0.067 |
| 8 | 0 | 40 % | -3.0 % | +1.568 |
| 8 | 0 | 50 % | 8.6 % | +1.568 |
| 8 | 0 | 65 % | 26.0 % | +1.568 |
| 8 | 0 | 75 % | 37.5 % | +1.568 |
| 8 | 0 | 80 % | 43.3 % | +1.568 |
| 8 | 0.15 | 40 % | -3.0 % | +0.234 |
| 8 | 0.15 | 50 % | 8.6 % | +0.234 |
| 8 | 0.15 | 65 % | 26.0 % | +0.234 |
| 8 | 0.15 | 75 % | 37.7 % | +0.234 |
| 8 | 0.15 | 80 % | 43.5 % | +0.234 |
| 8 | 0.3 | 40 % | -2.3 % | +0.078 |
| 8 | 0.3 | 50 % | 9.2 % | +0.078 |
| 8 | 0.3 | 65 % | 26.5 % | +0.078 |
| 8 | 0.3 | 75 % | 38.1 % | +0.078 |
| 8 | 0.3 | 80 % | 43.8 % | +0.078 |
| 16 | 0 | 40 % | -11.5 % | +1.597 |
| 16 | 0 | 50 % | 1.1 % | +1.597 |
| 16 | 0 | 65 % | 19.9 % | +1.597 |
| 16 | 0 | 75 % | 32.4 % | +1.597 |
| 16 | 0 | 80 % | 38.7 % | +1.597 |
| 16 | 0.15 | 40 % | -10.3 % | +0.244 |
| 16 | 0.15 | 50 % | 2.2 % | +0.244 |
| 16 | 0.15 | 65 % | 20.8 % | +0.244 |
| 16 | 0.15 | 75 % | 33.2 % | +0.244 |
| 16 | 0.15 | 80 % | 39.4 % | +0.244 |
| 16 | 0.3 | 40 % | -8.9 % | +0.085 |
| 16 | 0.3 | 50 % | 3.4 % | +0.085 |
| 16 | 0.3 | 65 % | 21.8 % | +0.085 |
| 16 | 0.3 | 75 % | 34.1 % | +0.085 |
| 16 | 0.3 | 80 % | 40.3 % | +0.085 |

## Availability under stress (A3, P3)

| Case | Mean availability | Worst seed | Violation min (worst) |
|---|---|---|---|
| independent q=1/6 (primary) | 99.9782 % | 99.9757 % | 60 (63) |
| correlated q=1/6 (primary) | 99.9798 % | 99.9793 % | 58 (58) |
| correlated q=0.1667 (sensitivity) | 99.9799 % | 99.9799 % | 58 (58) |
| correlated q=0.3333 (sensitivity) | 99.9798 % | 99.9794 % | 58 (59) |
| correlated q=0.5 (sensitivity) | 99.9797 % | 99.9791 % | 59 (60) |

## Sensitivity (P3, I2): realised q × lead time × notice

| q | Lead (s) | Notice (s) | Monthly cost | Availability (worst) | Violation min | Lost in-flight req. |
|---|---|---|---|---|---|---|
| 0.1667 | 30 | 0 | $1,963 ± 0 | 99.997 % (99.997 %) | 19 | 110.9 |
| 0.1667 | 30 | 30 | $1,963 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.1667 | 30 | 120 | $1,963 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.1667 | 90 | 0 | $1,972 ± 0 | 99.980 % (99.978 %) | 58 | 113.7 |
| 0.1667 | 90 | 30 | $1,972 ± 0 | 99.980 % (99.980 %) | 58 | 0.0 |
| 0.1667 | 90 | 120 | $1,972 ± 0 | 99.980 % (99.980 %) | 58 | 0.0 |
| 0.1667 | 180 | 0 | $1,976 ± 0 | 99.951 % (99.950 %) | 143 | 108.8 |
| 0.1667 | 180 | 30 | $1,976 ± 0 | 99.951 % (99.951 %) | 145 | 0.0 |
| 0.1667 | 180 | 120 | $1,976 ± 0 | 99.951 % (99.951 %) | 145 | 0.0 |
| 0.3333 | 30 | 0 | $1,963 ± 0 | 99.997 % (99.996 %) | 19 | 199.6 |
| 0.3333 | 30 | 30 | $1,963 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.3333 | 30 | 120 | $1,963 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.3333 | 90 | 0 | $1,972 ± 0 | 99.980 % (99.977 %) | 58 | 206.1 |
| 0.3333 | 90 | 30 | $1,972 ± 0 | 99.980 % (99.979 %) | 58 | 0.0 |
| 0.3333 | 90 | 120 | $1,972 ± 0 | 99.980 % (99.979 %) | 58 | 0.0 |
| 0.3333 | 180 | 0 | $1,976 ± 0 | 99.951 % (99.949 %) | 143 | 197.2 |
| 0.3333 | 180 | 30 | $1,976 ± 0 | 99.951 % (99.950 %) | 145 | 0.0 |
| 0.3333 | 180 | 120 | $1,976 ± 0 | 99.951 % (99.950 %) | 145 | 0.0 |
| 0.5 | 30 | 0 | $1,963 ± 0 | 99.995 % (99.995 %) | 25 | 296.2 |
| 0.5 | 30 | 30 | $1,964 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.5 | 30 | 120 | $1,964 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 0.5 | 90 | 0 | $1,972 ± 0 | 99.977 % (99.974 %) | 69 | 305.2 |
| 0.5 | 90 | 30 | $1,973 ± 0 | 99.980 % (99.979 %) | 59 | 0.0 |
| 0.5 | 90 | 120 | $1,973 ± 0 | 99.980 % (99.979 %) | 59 | 0.0 |
| 0.5 | 180 | 0 | $1,976 ± 0 | 99.947 % (99.942 %) | 160 | 291.7 |
| 0.5 | 180 | 30 | $1,976 ± 0 | 99.950 % (99.948 %) | 152 | 0.0 |
| 0.5 | 180 | 120 | $1,976 ± 0 | 99.951 % (99.950 %) | 149 | 0.0 |
| 1 | 30 | 0 | $1,963 ± 0 | 99.980 % (99.974 %) | 31 | 577.4 |
| 1 | 30 | 30 | $1,965 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 1 | 30 | 120 | $1,965 ± 0 | 99.997 % (99.997 %) | 19 | 0.0 |
| 1 | 90 | 0 | $1,972 ± 0 | 99.943 % (99.927 %) | 84 | 611.5 |
| 1 | 90 | 30 | $1,974 ± 0 | 99.980 % (99.979 %) | 60 | 0.0 |
| 1 | 90 | 120 | $1,974 ± 0 | 99.980 % (99.979 %) | 60 | 0.0 |
| 1 | 180 | 0 | $1,976 ± 0 | 99.901 % (99.882 %) | 182 | 559.2 |
| 1 | 180 | 30 | $1,977 ± 0 | 99.935 % (99.929 %) | 158 | 0.0 |
| 1 | 180 | 120 | $1,977 ± 0 | 99.951 % (99.949 %) | 150 | 0.0 |

## Ablation (P3, I2): remove one mechanism, paired against the full policy

| Variant | Discount | Δ monthly cost | Δ availability (pp) | Δ violation min |
|---|---|---|---|---|
| no-diversity | 50 % | -32 USD | -0.004 | -1 |
| no-diversity | 65 % | -23 USD | -0.004 | -1 |
| no-diversity | 80 % | -14 USD | -0.004 | -1 |
| no-drain-headroom | 50 % | -177 USD | -0.032 | +94 |
| no-drain-headroom | 65 % | -142 USD | -0.032 | +94 |
| no-drain-headroom | 80 % | -107 USD | -0.032 | +94 |
| no-floor | 50 % | -107 USD | +0.003 | +2 |
| no-floor | 65 % | -152 USD | +0.003 | +2 |
| no-floor | 80 % | -197 USD | +0.003 | +2 |
| no-lead-shift | 50 % | -19 USD | +0.001 | -4 |
| no-lead-shift | 65 % | -16 USD | +0.001 | -4 |
| no-lead-shift | 80 % | -12 USD | +0.001 | -4 |

## Volatile spot price (±20 %, 6 h period), I1

| Policy | Discount | Static-price cost | Volatile-price cost | Δ |
|---|---|---|---|---|
| P2 fixed 70/30 | 50 % | $1,834 | $1,834 | -0.62 USD |
| P2 fixed 70/30 | 65 % | $1,534 | $1,534 | -0.44 USD |
| P2 fixed 70/30 | 80 % | $1,234 | $1,234 | -0.25 USD |
| P3 hedged | 50 % | $2,432 | $2,432 | -0.04 USD |
| P3 hedged | 65 % | $1,970 | $1,970 | -0.03 USD |
| P3 hedged | 80 % | $1,507 | $1,507 | -0.01 USD |

## Reclaim response (Proposal Table 7)

Per 30-day run, mean over seeds. *Notices* are node-level reclaims; an *event* merges the notices of one tick. *Reschedule*: notice until replacement capacity is ordered (committed capacity outside the reclaimed nodes is back to its pre-notice level). *Recovery*: notice until ready capacity outside the reclaimed nodes is back to 99 % of its pre-notice level, or of the current plan if demand has fallen. Times are quantised to the 60 s tick.

| Scenario | Policy | Notices | Events | Reschedule mean / max (s) | Recovery mean / p95 / max (s) | Unrecovered | Lost in flight (req) |
|---|---|---|---|---|---|---|---|
| correlated | P2 fixed 70/30 | 30 | 14 | 77 / 177 | 183 / 219 / 255 | 0.0 | 0.0 |
| correlated | P3 hedged | 67 | 14 | 84 / 168 | 120 / 174 / 204 | 0.0 | 0.0 |
| independent | P2 fixed 70/30 | 242 | 241 | 68 / 201 | 166 / 180 / 354 | 0.0 | 0.0 |
| independent | P3 hedged | 744 | 737 | 61 / 228 | 79 / 120 / 276 | 0.0 | 0.0 |
| peak | P2 fixed 70/30 | 5 | 1 | 70 / 81 | 182 / 190 / 191 | 0.0 | 0.0 |
| peak | P3 hedged | 12 | 1 | 76 / 85 | 125 / 133 / 134 | 0.0 | 0.0 |

### P3 under losses beyond the assumed q (sensitivity slice, lead 90 s)

| Scenario | Policy | Notices | Events | Reschedule mean / max (s) | Recovery mean / p95 / max (s) | Unrecovered | Lost in flight (req) |
|---|---|---|---|---|---|---|---|
|  notice 0 s, q=0.1667 | P3 hedged | 62 | 13 | 75 / 126 | 111 / 146 / 180 | 0.0 | 113.7 |
|  notice 0 s, q=0.3333 | P3 hedged | 113 | 13 | 86 / 162 | 123 / 167 / 210 | 0.0 | 206.1 |
|  notice 0 s, q=0.5 | P3 hedged | 167 | 13 | 87 / 132 | 125 / 149 / 192 | 0.0 | 305.2 |
|  notice 0 s, q=1 | P3 hedged | 344 | 13 | 102 / 192 | 135 / 184 / 216 | 0.0 | 611.5 |
|  notice 30 s, q=0.1667 | P3 hedged | 62 | 13 | 83 / 150 | 121 / 164 / 186 | 0.0 | 0.0 |
|  notice 30 s, q=0.3333 | P3 hedged | 113 | 13 | 86 / 186 | 129 / 177 / 204 | 0.0 | 0.0 |
|  notice 30 s, q=0.5 | P3 hedged | 167 | 13 | 82 / 180 | 133 / 187 / 240 | 0.0 | 0.0 |
|  notice 30 s, q=1 | P3 hedged | 325 | 13 | 73 / 156 | 129 / 166 / 192 | 0.0 | 0.0 |
|  notice 120 s, q=0.1667 | P3 hedged | 62 | 13 | 83 / 150 | 121 / 164 / 186 | 0.0 | 0.0 |
|  notice 120 s, q=0.3333 | P3 hedged | 113 | 13 | 86 / 186 | 129 / 177 / 204 | 0.0 | 0.0 |
|  notice 120 s, q=0.5 | P3 hedged | 167 | 13 | 85 / 216 | 138 / 216 / 282 | 0.0 | 0.0 |
|  notice 120 s, q=1 | P3 hedged | 325 | 13 | 84 / 204 | 141 / 214 / 246 | 0.0 | 0.0 |

## Failure classification

A run fails when availability < 99.9 % or violation minutes exceed the 43.2-min budget. Each violating minute is attributed to one cause (precedence order):

- `floor_exhausted`: spot loss while on-demand capacity alone < demand
- `reclaim_loss`: spot loss absorbed slower than replacement
- `infeasible_constraint`: plan hit the node quota (maxNodes)
- `startup_delay`: ordered capacity still booting (node lead time)
- `forecast_miss`: demand above the P90 forecast issued one lead time earlier
- `under_provisioned`: policy's own plan below demand
- `high_utilisation`: capacity >= demand but queueing p95 above threshold

| Slice | Policy | Scenario | Runs | Failed | Dominant causes of failed runs | Mean violation min by cause (all runs) |
|---|---|---|---|---|---|---|
| ablation | p3 | correlated | 240 | 240 | startup_delay ×240 | startup_delay 75.79, forecast_miss 4.79, floor_exhausted 0.28 |
| headroom | p1 | correlated | 450 | 450 | startup_delay ×300, under_provisioned ×150 | under_provisioned 1554.67, startup_delay 1042.33, forecast_miss 841.67 |
| headroom | p3 | correlated | 450 | 300 | startup_delay ×300 | startup_delay 106.27, forecast_miss 11.06, floor_exhausted 0.28 |
| primary | p0 | correlated | 100 | 0 | – | – |
| primary | p0 | independent | 100 | 0 | – | – |
| primary | p0 | peak | 100 | 0 | – | – |
| primary | p1 | correlated | 100 | 100 | startup_delay ×100 | startup_delay 1186, forecast_miss 24, under_provisioned 10 |
| primary | p1 | independent | 100 | 100 | startup_delay ×100 | startup_delay 1186, forecast_miss 24, under_provisioned 10 |
| primary | p1 | peak | 100 | 100 | startup_delay ×100 | startup_delay 1186, forecast_miss 24, under_provisioned 10 |
| primary | p2 | correlated | 100 | 100 | startup_delay ×100 | startup_delay 296.45, floor_exhausted 2.35 |
| primary | p2 | independent | 100 | 100 | startup_delay ×100 | startup_delay 288.7, floor_exhausted 12.5 |
| primary | p2 | peak | 100 | 100 | startup_delay ×100 | startup_delay 297 |
| primary | p3 | correlated | 100 | 100 | startup_delay ×100 | startup_delay 57.75, floor_exhausted 0.15 |
| primary | p3 | independent | 100 | 100 | startup_delay ×100 | startup_delay 54.25, floor_exhausted 5.5, forecast_miss 0.05 |
| primary | p3 | peak | 100 | 100 | startup_delay ×100 | startup_delay 58 |
| sensitivity | p3 | correlated | 360 | 240 | startup_delay ×240 | startup_delay 68.96, floor_exhausted 4.35, forecast_miss 3.84 |
| volatile | p2 | independent | 60 | 60 | startup_delay ×60 | startup_delay 288.7, floor_exhausted 12.5 |
| volatile | p3 | independent | 60 | 60 | startup_delay ×60 | startup_delay 54.25, floor_exhausted 5.5, forecast_miss 0.05 |

## Forecaster (exemplar run)

P90 coverage **79.7 %** (target 90 %), MAPE of the P90 17.1 %, Eq. (1) slack negative in 1.73 % of ticks.

## Figures

![(a) cost vs discount](figures/fig_a_cost_vs_discount.png)

![(b) cost vs availability](figures/fig_b_pareto.png)

![(c) correlated event](figures/fig_c_event.png)

![(d) savings CDF](figures/fig_d_savings_cdf.png)

![(e) survival slack](figures/fig_e_slack.png)

![(f) forecast vs actual](figures/fig_f_forecast.png)

