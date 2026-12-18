# Spot-Hedged Elastic Orchestrator — Final Report (Deliverable 3)

**SE-315 Cloud Computing — Track A: Solutions for Cloud**  
**Team:** Amina Nauman (505389), Bilal Ahmad (501603), Mahnoor Amjad (503202), Rabia Ashfaq (501656)

This report bundles the complete Deliverable 3 evidence: the generated M5
matrix report and figures, the live T3 kind experiments (workload/elasticity,
graceful drain, rolling update), the KWOK controller demonstration, the
economic validation, every gate result, screenshots and animated visualisations.

> **Honesty note.** Where a pre-registered target is missed it is shown as
> missed (e.g. H1 at 65 % discount: 26.2 % vs 30 %; A3: 58–60 violation minutes
> vs the 43.2-minute budget). P3+ v2 is exploratory and is not presented as
> confirmed. No live AWS run was attempted; actual cloud spend is $0.00.

## 0. At a glance

| Metric | Value | Qualification |
|---|---|---|
| M5 matrix cells | 2,820 | 0 errors; resumable runner |
| P3 vs P1 compute saving at 65 % discount | **26.2 %** | 20-seed paired: 26.15 % ± 0.01 pp |
| Discount where 30 % is reached | **68.4 %** | H2; A1 continuous estimate was ~61 % |
| P3 request-weighted availability | **99.978 %** | P1: 99.745 % |
| P3 SLO violation minutes | **58–60 min/month** | Budget 43.2 → A3 fails; P1: 1,224 min |
| P3 monthly node cost | **$1,969.17** | P1: $2,667.01; P0: $5,139.20; P2: $1,534.08 |
| Live T3 low/normal/peak | **0 failures** | p95 47.25 / 24.36 / 19.51 ms at 20/100/250 rps |
| Graceful drain / rolling update | **0 / 3,000 failures each** | p95 30.36 / 20.51 ms |
| Abrupt node kill | **10 / 10 / 10 lost** | Little's-law prediction 7.8–8.9 |
| G3 2-hour KWOK soak | **719 / 719 records** | 3/3 reclaims drained; 682/682 replays identical; 37 fail-static ticks |
| Actual cloud spend | **$0.00** | modelled live 3-worker topology $0.372/h ($271.56/month) |
| Verification | **143 tests passed** | ruff clean; verify.py PASSED; clean-clone check PASSED |

## 1. What was built (implementation overview)

- **T1 simulator:** deterministic time-stepped engine, policies P0–P3 (+ exploratory
  P3+ v2), interruption models I1–I4, 2,820-cell matrix runner, report/figures builder.
- **T2 control plane:** `HedgedService` CRD, `ControllerRuntime`, kopf operator,
  KWOK node actuator, Karpenter NodeClaim actuator, EventBridge/SQS consumer,
  replayable decision records, fail-static, manual on-demand override.
- **T3 data plane:** kind cluster (1 control plane + on-demand / spot-a / spot-b
  workers), FastAPI reference service, Service + headless Service, PDB
  `minAvailable=3`, readiness probes + preStop hook, in-cluster load generator,
  Prometheus exporter, Grafana dashboards, OpenCost parser.
- **Demo UI:** read-only dashboard over decision logs and result JSON.
- **Economics:** Assignment 2 customer/vendor/provider model + live assumption
  measurements and modelled cost of the local topology.

## 2. Live T3 workload and elasticity experiment

Run today on kind (`scripts/elasticity_experiment.py`): 30 s per scenario through
`Service/checkout`, in-cluster load generator with 20 workers, manual scale of
`svc-spot` 1 → 2 → 4 replicas (3 → 4 → 6 app pods). Node CPU from `docker stats`;
pod memory from `/proc/1/status` RSS (metrics-server is not installed on kind).

| Scenario | Target rps | Achieved rps | Requests | Failures | Mean ms | p95 ms | p99 ms | Pods | CPU cores (% pod limit) | Pod RSS MiB | Cost $/h | $/M req |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Low | 20 | 20.02 | 600 | 0 | 19.84 | **47.25** | 88.47 | 3 | 0.457 (30.44 %) | 43.7 | $0.372 | $5.162 |
| Normal | 100 | 100.26 | 3,000 | 0 | 15.93 | **24.36** | 55.69 | 4 | 1.001 (50.06 %) | 43.6 | $0.372 | $1.031 |
| Peak | 250 | 249.48 | 7,500 | 0 | 14.29 | **19.51** | 29.08 | 6 | 1.917 (63.91 %) | 43.5 | $0.372 | $0.414 |

Little's-law concurrency: low 0.4, normal 1.6, peak 3.57 concurrent requests. Worker memory (mean per worker): low 289.4 MiB, normal 302.6 MiB, peak 325.0 MiB. Cleanup after peak: 4 pods running (scale-up released).

![T3 elasticity chart](assets/chart-t3-elasticity.png)

![T3 elasticity animation](assets/anim-t3-elasticity.gif)

The low-load p95 (47.25 ms) is higher than normal/peak because 20 workers each send
only 1 request/s and open a fresh connection per request; all scenarios remain well
below the 150 ms p95 SLO. Scaling is manual in the kind demo; automatic node-level
scaling is demonstrated on KWOK and in the simulator.

### Animated correlated reclaim event (M5 exemplar)

![Correlated event animation](assets/anim-correlated-event.gif)

The animation replays the 3-hour window around the largest reclaim event of the
exemplar P3 run (seed 3, q = 1/3, 65 % discount): top panel shows on-demand, spot
and pending capacity against demand; bottom panel shows p95 latency against the
150 ms SLO. Red vertical lines mark reclaim ticks.

## 3. Live operational feasibility

Run today on kind (`scripts/ops_feasibility.py`): 60 s in-cluster load at 50 rps;
one infrastructure change (graceful node drain) and one software/service change
(rolling restart of `svc-spot`).

| Scenario | Change | Requests | Failures | Mean ms | p95 ms | p99 ms | Achieved rps | Change duration s | Result |
|---|---|---|---|---|---|---|---|---|---|
| graceful-drain | infrastructure change (node drain) | 3,000 | **0** | 17.84 | 30.36 | 73.59 | 50.5 | 31.61 | PASS |
| rolling-update | software/service modification (rolling restart of svc-spot) | 3,000 | **0** | 14.87 | 20.51 | 28.13 | 50.09 | 8.83 | PASS |

![T3 operations chart](assets/chart-t3-ops.png)

**Graceful drain details:** victim node `dataplane-worker2`, victim pod `svc-spot-6d7576b846-g2x6v`; pods before ['svc-spot-6d7576b846-g2x6v', 'svc-spot-6d7576b846-lmv5s'], after ['svc-spot-6d7576b846-lmv5s', 'svc-spot-6d7576b846-s6d4p'].

**Rolling update details:** pods before ['svc-spot-6d7576b846-lmv5s', 'svc-spot-6d7576b846-s6d4p'], after ['svc-spot-6489ff45-4pqzl', 'svc-spot-6489ff45-5n292'] (replaced: ['svc-spot-6489ff45-4pqzl', 'svc-spot-6489ff45-5n292']).

**Earlier committed gate evidence:**

| Gate / test | Result | Source |
|---|---|---|
| G2 paired comparison | P3 saves 26.15 % vs P1 | `g2_comparison.json` |
| G3 2-hour soak | 719/719 records, 3 reclaims, 682/682 replays, 37 fail-static ticks | `g3_soak_summary.json` |
| G4 graceful drain (earlier run) | 3,000 requests, 0 failures, p95 24.16 ms | `g4_summary.json` |
| H4 abrupt node kill | 10 / 10 / 10 in-flight lost vs Little's law 7.8–8.9 | `h4_abrupt_summary.json` |
| MILP gap | single 4-vCPU 1.125×, mixed 8+2 1.063× | `milp_gap.json` |

Fresh KWOK controller demonstration today (`experiments/results/controller_final_demo.log`):

```text
tick    1 | demand   40.1 | capacity   77.7 | nodes  18 | launched  0 | drained  3 | slack   11.9 | COST_MIN_SUBJECT_TO_SURVIVAL
tick    2 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick    3 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick    4 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick    5 | demand   40.0 | capacity   77.7 | nodes  21 | launched  3 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick    6 | demand   40.2 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.6 | HOLD_WITHIN_BAND
tick    7 | demand   40.2 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.6 | HOLD_WITHIN_BAND
tick    8 | demand   40.1 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.7 | HOLD_WITHIN_BAND
tick    9 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick   10 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick   11 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
tick   12 | demand   40.0 | capacity   77.7 | nodes  21 | launched  0 | drained  0 | slack   21.8 | HOLD_WITHIN_BAND
```

## 4. Measured assumptions and economic validation

### 4.1 A2 assumptions vs measured live values

| Quantity | A2 assumption | Measured live | Implication |
|---|---|---|---|
| Pod memory | 512 MiB requested (A2) | 43.6 MiB RSS (max 43.7 MiB) | Memory not the bottleneck; A2 sizing conservative for this reference app |
| HTTP response size | ~2 KB per response (A2 egress estimate) | 2 B body / 154 B wire | A2 egress estimate is an upper bound for this tiny API |
| HTTP request size | — | 83 B wire | negligible |
| Container image | — | 49.49 MiB (51.89 MB) | small image pull / root-volume cost |
| Pod start-up / lead time | 90 s AWS lead time (simulator) | 4.404 s kind scale-to-ready | kind has no EC2 boot; 90 s remains the AWS planning assumption |
| Local spend | — | $0.00 actual; $1.82 modelled earlier session | no cloud bill; cloud costs modelled from published list prices |
| Live 3-worker topology | — | $0.372/h ($271.56/month) modelled | 1 on-demand + 2 spot 4-vCPU workers + EKS $0.10/h |

### 4.2 Customer, vendor and provider economics

![Policy costs](assets/chart-policy-costs.png)

![Economics sensitivity](assets/chart-economics.png)

**Discount sensitivity (A2 model, P3 official):**

| Discount % | Compute saving vs P1 % | All-in net saving vs P1 % |
|---|---|---|
| 40 | -2.7 | -8.36 |
| 50 | 8.8 | -1.26 |
| 65 | 26.2 | 7.3 |
| 75 | 37.7 | 12.98 |
| 80 | 43.5 | 15.81 |

**Key economics figures (from Assignment 2, 154/154 number audit):**

| Perspective | Result |
|---|---|
| Customer (P1 → P3) | Node cost $2,667.01 → $1,969.17/month (−26.2 %); all-in $4,345.16 → $4,028.03/month (−7.3 %, $317.13/month); cost per million requests $1.18 → $1.09 |
| Customer break-even | All-in break-even discount 52.1 %; compute-only break-even 16.7 %; 30 % compute saving reached at 68.4 % |
| Customer regimes | P3 cost per million requests: low $1.41, normal $1.11, peak $0.82; violation minutes 2 / 6 / 6 inside regimes |
| Vendor pricing | $99/cluster/month + 15 % of verified savings = $203.68 per reference customer; break-even 32 reference-sized clusters (19 at double size); payback ~10 months |
| Vendor P&L | 40 customers: revenue $8,147.02, profit $1,254.23, margin 15.4 %; 120 customers: profit $12,656.25, margin 51.8 %; A1 20 % share model needed 56 customers to break even |
| Cloud provider | 10,000-vCPU pool: spot profit gain $7,482.50 / $5,986.00 / $3,741.25 across low / normal / peak (≈5.5–9.2 %); cannibalisation threshold 31.6 % |
| Live local cost | $0.00 actual spend; modelled $0.372/h ($271.56/month) for the 3-worker kind topology; $5.16 / $1.03 / $0.41 per million requests at 20 / 100 / 250 rps |

The full Assignment 2 economics tables are in `docs/generated-economics.md`; the
number audit is in `docs/audit.md` (154/154 checks pass).

## 5. Dashboard screenshot

![Read-only dashboard](assets/ui-dashboard.png)

The dashboard shows the live decision stream (reason codes, Eq. (1) survival
terms, node plan), official P1 vs P3 comparison, discount sensitivity, demand
regimes and cluster evidence. Start it with:

```powershell
.venv\Scripts\python.exe ui\serve.py --runs experiments/runs/demo --results experiments/results --port 8080
```

## 6. Reproducibility and verification

```powershell
.venv\Scripts\python.exe -m spothedge doctor
.venv\Scripts\python.exe -m pytest                 # 143 passed
.venv\Scripts\python.exe verify.py                 # trace, fairness, determinism, regression
.venv\Scripts\python.exe verify.py --full          # + recorded-30d reproduction
.venv\Scripts\python.exe -m spothedge sim matrix --matrix experiments/configs/primary.yaml --out experiments/runs/m5
.venv\Scripts\python.exe -m spothedge report build --runs experiments/runs/m5 --out report
.venv\Scripts\python.exe scripts\build_final_report.py
```

A fresh local clone of the submission commit was checked outside the working
copy: `verify.py` PASSED and `pytest` 143 passed. The clean-clone check and the
full gate table are in `docs/PROGRESS.md`.

## 7. Limitations / what is not met

- **H1 at 65 % discount not met:** 26.2 % saving vs the 30 % target; 30 % is
  reached at 68.4 % discount (pre-registered H2). A1's continuous model gave
  33.1 % / ~61 %; discrete packing + headroom + fair P1 baseline changed it.
- **A3 violation-minute budget not met:** request-weighted availability 99.978 %
  passes, but 58–60 violation minutes/month exceed 43.2. P3+ v2 (6–8 min) is
  exploratory and not confirmed.
- **No live AWS run (T4):** actual spend $0.00; Karpenter NodeClaim actuator and
  EventBridge/SQS consumer are implemented/unit-tested but not run on AWS.
- **Live OpenCost/Prometheus/Grafana stack not deployed:** manifests, exporter,
  dashboards and offline OpenCost parser exist; the live stack was not run.
- **T3 scale/fidelity:** 4-node laptop kind cluster, manual pod scaling,
  metrics-server absent (pod RSS from `/proc`, node CPU from `docker stats`).
- **kopf timer on Windows:** demo uses `scripts/run_controller.py` driving the
  same `ControllerRuntime`.
- **Forecast P90 coverage 79.7 % vs 90 % target; P3 churn 11,499 launches/month**
  (vs 2,773 for P1); **P4 oracle not implemented**; P3+ v2 confirmatory run pending.

## 8. Animations, screenshots and asset index

- `assets/ui-dashboard.png` — read-only dashboard screenshot.
- `assets/anim-t3-elasticity.gif` — animated live elasticity bars (low/normal/peak).
- `assets/anim-correlated-event.gif` — animated 3-hour correlated reclaim event from
  the exemplar P3 seed-3 q=1/3 run (capacity mix, demand, p95).
- `assets/chart-t3-elasticity.png`, `chart-t3-ops.png`, `chart-economics.png`,
  `chart-policy-costs.png` — live/economic summary charts.
- `figures/fig_a_*` … `figures/fig_f_*` — the six generated M5 matrix figures.
- `matrix-summary.md`, `matrix-summary.json` — full generated M5 report and
  machine-readable summary.

## 9. Full generated M5 matrix report

The following is the complete `report/summary.md` generated from the 2,820-cell
matrix (all tables, verdicts, failure classification and figures a–f).

---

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



---

## 10. Raw statistics appendix

Machine-readable files are copied alongside this report:

- `matrix-summary.json` — all M5 summary statistics and verdicts.
- `raw/t3_elasticity.json`, `raw/t3_ops_feasibility.json`, `raw/t3_assumptions.json`.
- `raw/g2_comparison.json`, `raw/g3_soak_summary.json`, `raw/g4_summary.json`,
  `raw/h4_abrupt_summary.json`, `raw/milp_gap.json`, `raw/spend_report.json`.
- `raw/a2_economics.json`, `raw/a2_regimes.json`, `raw/demo_summary.json`.

### Key M5 summary values (JSON)

```json
{
  "cells": 2820,
  "verdicts": [
    {
      "id": "H1",
      "claim": ">= 30 % cheaper than P1 at a 65 % discount, discrete packing (CI lower bound >= 30 % in every scenario)",
      "verdict": "FAIL",
      "evidence": {
        "correlated": "26.05 % [26.05, 26.05]",
        "independent": "26.15 % [26.14, 26.16]",
        "peak": "26.05 % [26.05, 26.05]"
      }
    },
    {
      "id": "H2",
      "claim": "30 % is NOT reached at 65 % but IS reached at a deeper discount (predicted >= 75 %)",
      "verdict": "PASS",
      "evidence": {
        "correlated": "mean reaches 30 % at 68.4 %",
        "independent": "mean reaches 30 % at 68.3 %",
        "peak": "mean reaches 30 % at 68.4 %"
      }
    },
    {
      "id": "A2",
      "claim": ">= 30 % saving at some discount in 61-80 %, with the whole CI above 30 %",
      "verdict": "PASS",
      "evidence": {
        "correlated": "CI lower bound reaches 30 % at 68.4 %",
        "independent": "CI lower bound reaches 30 % at 68.3 %",
        "peak": "CI lower bound reaches 30 % at 68.4 %"
      }
    },
    {
      "id": "H3 / A3",
      "claim": "P3 availability >= 99.9 % and <= 43.2 violation min under I1 and I2 at q <= 1/2",
      "verdict": "FAIL",
      "evidence": {
        "independent q=1/6 (primary)": "99.978 % (worst seed 99.976 %), 60 violation min (worst 63)",
        "correlated q=1/6 (primary)": "99.980 % (worst seed 99.979 %), 58 violation min (worst 58)",
        "correlated q=0.1667 (sensitivity)": "99.980 % (worst seed 99.980 %), 58 violation min (worst 58)",
        "correlated q=0.3333 (sensitivity)": "99.980 % (worst seed 99.979 %), 58 violation min (worst 59)",
        "correlated q=0.5 (sensitivity)": "99.980 % (worst seed 99.979 %), 59 violation min (worst 60)"
      },
      "note": "5 of 5 case(s) miss a target on the mean, 5 on the worst seed"
    },
    {
      "id": "H4 / A4 (simulated)",
      "claim": "in-flight loss > 0 with 0 s notice; zero with >= 30 s notice",
      "verdict": "PASS",
      "evidence": {
        "notice 0 s, q=0.1667": "113.7 req",
        "notice 0 s, q=0.3333": "206.1 req",
        "notice 0 s, q=0.5": "305.2 req",
        "notice 0 s, q=1": "611.5 req",
        "notice 30 s, q=0.1667": "0.0 req",
        "notice 30 s, q=0.3333": "0.0 req",
        "notice 30 s, q=0.5": "0.0 req",
        "notice 30 s, q=1": "0.0 req",
        "notice 120 s, q=0.1667": "0.0 req",
        "notice 120 s, q=0.3333": "0.0 req",
        "notice 120 s, q=0.5": "0.0 req",
        "notice 120 s, q=1": "0.0 req"
      }
    }
  ],
  "primary": {
    "table": [
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.698953,
          "ci95": [
            2034.689629,
            2034.708277
          ],
          "worst": 2034.741077,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2745.968433,
          "ci95": [
            2745.909517,
            2746.027348
          ],
          "worst": 2746.238731,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1834.564848,
          "ci95": [
            1834.557077,
            1834.572618
          ],
          "worst": 1834.599951,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2436.514489,
          "ci95": [
            2436.461819,
            2436.567158
          ],
          "worst": 2436.735494,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1534.36369,
          "ci95": [
            1534.35825,
            1534.369129
          ],
          "worst": 1534.388262,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1972.333573,
          "ci95": [
            1972.289119,
            1972.378026
          ],
          "worst": 1972.520968,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1334.229584,
          "ci95": [
            1334.225699,
            1334.233469
          ],
          "worst": 1334.247136,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1662.879629,
          "ci95": [
            1662.839516,
            1662.919741
          ],
          "worst": 1663.06054,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1234.162532,
          "ci95": [
            1234.159424,
            1234.16564
          ],
          "worst": 1234.176573,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1508.152657,
          "ci95": [
            1508.114252,
            1508.191061
          ],
          "worst": 1508.330326,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.234781,
          "ci95": [
            2034.220929,
            2034.248633
          ],
          "worst": 2034.29118,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2740.890084,
          "ci95": [
            2740.498823,
            2741.281345
          ],
          "worst": 2742.88019,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1834.178038,
          "ci95": [
            1834.166494,
            1834.189581
          ],
          "worst": 1834.225037,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2432.402651,
          "ci95": [
            2432.062759,
            2432.742542
          ],
          "worst": 2434.107043,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1534.092923,
          "ci95": [
            1534.084842,
            1534.101003
          ],
          "worst": 1534.125822,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1969.671501,
          "ci95": [
            1969.405618,
            1969.937385
          ],
          "worst": 1970.947323,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1334.036179,
          "ci95": [
            1334.030408,
            1334.041951
          ],
          "worst": 1334.059679,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1661.184068,
          "ci95": [
            1660.963895,
            1661.404242
          ],
          "worst": 1662.174176,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1234.007808,
          "ci95": [
            1234.00319,
            1234.012425
          ],
          "worst": 1234.026607,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1506.940352,
          "ci95": [
            1506.741181,
            1507.139523
          ],
          "worst": 1507.787602,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.754433,
          "ci95": [
            2034.750539,
            2034.758327
          ],
          "worst": 2034.764869,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2745.926796,
          "ci95": [
            2745.903706,
            2745.949885
          ],
          "worst": 2746.073625,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
        
```

### Full matrix summary JSON

```json
{
  "cells": 2820,
  "horizon_days": 30.0,
  "slices": {
    "ablation": 240,
    "headroom": 900,
    "primary": 1200,
    "sensitivity": 360,
    "volatile": 120
  },
  "demand_sha256": [
    "7eb8f5f2ff455bcbe840af462fe170741bbef3551c893c48a2a4a89f94425148"
  ],
  "primary": {
    "table": [
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.698953,
          "ci95": [
            2034.689629,
            2034.708277
          ],
          "worst": 2034.741077,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2745.968433,
          "ci95": [
            2745.909517,
            2746.027348
          ],
          "worst": 2746.238731,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1834.564848,
          "ci95": [
            1834.557077,
            1834.572618
          ],
          "worst": 1834.599951,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2436.514489,
          "ci95": [
            2436.461819,
            2436.567158
          ],
          "worst": 2436.735494,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1534.36369,
          "ci95": [
            1534.35825,
            1534.369129
          ],
          "worst": 1534.388262,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1972.333573,
          "ci95": [
            1972.289119,
            1972.378026
          ],
          "worst": 1972.520968,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1334.229584,
          "ci95": [
            1334.225699,
            1334.233469
          ],
          "worst": 1334.247136,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1662.879629,
          "ci95": [
            1662.839516,
            1662.919741
          ],
          "worst": 1663.06054,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1234.162532,
          "ci95": [
            1234.159424,
            1234.16564
          ],
          "worst": 1234.176573,
          "n": 20
        },
        "availability": {
          "mean": 0.998937,
          "ci95": [
            0.998936,
            0.998938
          ],
          "worst": 0.998932,
          "n": 20
        },
        "violation_minutes": {
          "mean": 298.8,
          "ci95": [
            298.139145,
            299.460855
          ],
          "worst": 303.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.042207,
          "ci95": [
            46.042038,
            46.042376
          ],
          "worst": 46.04274,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4645.5,
          "ci95": [
            4641.340997,
            4649.659003
          ],
          "worst": 4667.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1508.152657,
          "ci95": [
            1508.114252,
            1508.191061
          ],
          "worst": 1508.330326,
          "n": 20
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999798,
            0.999799
          ],
          "worst": 0.999793,
          "n": 20
        },
        "violation_minutes": {
          "mean": 57.9,
          "ci95": [
            57.765104,
            58.034896
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11023.45,
          "ci95": [
            11013.675332,
            11033.224668
          ],
          "worst": 11051.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.234781,
          "ci95": [
            2034.220929,
            2034.248633
          ],
          "worst": 2034.29118,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2740.890084,
          "ci95": [
            2740.498823,
            2741.281345
          ],
          "worst": 2742.88019,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1834.178038,
          "ci95": [
            1834.166494,
            1834.189581
          ],
          "worst": 1834.225037,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2432.402651,
          "ci95": [
            2432.062759,
            2432.742542
          ],
          "worst": 2434.107043,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1534.092923,
          "ci95": [
            1534.084842,
            1534.101003
          ],
          "worst": 1534.125822,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1969.671501,
          "ci95": [
            1969.405618,
            1969.937385
          ],
          "worst": 1970.947323,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1334.036179,
          "ci95": [
            1334.030408,
            1334.041951
          ],
          "worst": 1334.059679,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1661.184068,
          "ci95": [
            1660.963895,
            1661.404242
          ],
          "worst": 1662.174176,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1234.007808,
          "ci95": [
            1234.00319,
            1234.012425
          ],
          "worst": 1234.026607,
          "n": 20
        },
        "availability": {
          "mean": 0.99893,
          "ci95": [
            0.998928,
            0.998933
          ],
          "worst": 0.998919,
          "n": 20
        },
        "violation_minutes": {
          "mean": 301.2,
          "ci95": [
            300.351593,
            302.048407
          ],
          "worst": 306.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.045486,
          "ci95": [
            46.0452,
            46.045773
          ],
          "worst": 46.046814,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4846.6,
          "ci95": [
            4839.637751,
            4853.562249
          ],
          "worst": 4867.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1506.940352,
          "ci95": [
            1506.741181,
            1507.139523
          ],
          "worst": 1507.787602,
          "n": 20
        },
        "availability": {
          "mean": 0.999782,
          "ci95": [
            0.999776,
            0.999788
          ],
          "worst": 0.999757,
          "n": 20
        },
        "violation_minutes": {
          "mean": 59.8,
          "ci95": [
            59.013425,
            60.586575
          ],
          "worst": 63.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000002,
          "ci95": [
            46.000001,
            46.000002
          ],
          "worst": 46.000002,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11497.8,
          "ci95": [
            11479.234319,
            11516.365681
          ],
          "worst": 11572.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2034.754433,
          "ci95": [
            2034.750539,
            2034.758327
          ],
          "worst": 2034.764869,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2745.926796,
          "ci95": [
            2745.903706,
            2745.949885
          ],
          "worst": 2746.073625,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1834.611081,
          "ci95": [
            1834.607836,
            1834.614326
          ],
          "worst": 1834.619778,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2436.446964,
          "ci95": [
            2436.42675,
            2436.467177
          ],
          "worst": 2436.568315,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1534.396053,
          "ci95": [
            1534.393781,
            1534.398325
          ],
          "worst": 1534.402141,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1972.227216,
          "ci95": [
            1972.210194,
            1972.244237
          ],
          "worst": 1972.31035,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1334.252701,
          "ci95": [
            1334.251078,
            1334.254324
          ],
          "worst": 1334.257049,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1662.747384,
          "ci95": [
            1662.731391,
            1662.763376
          ],
          "worst": 1662.821488,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "policy": "p0",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 5139.2,
          "ci95": [
            5139.2,
            5139.2
          ],
          "worst": 5139.2,
          "n": 20
        },
        "availability": {
          "mean": 1.0,
          "ci95": [
            1.0,
            1.0
          ],
          "worst": 1.0,
          "n": 20
        },
        "violation_minutes": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000348,
          "ci95": [
            46.000348,
            46.000348
          ],
          "worst": 46.000348,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 11.0,
          "ci95": [
            11.0,
            11.0
          ],
          "worst": 11.0,
          "n": 20
        },
        "slo_failure_rate": 0.0
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "policy": "p1",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 20
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 20
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "policy": "p2",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1234.181025,
          "ci95": [
            1234.179727,
            1234.182323
          ],
          "worst": 1234.184504,
          "n": 20
        },
        "availability": {
          "mean": 0.998939,
          "ci95": [
            0.998939,
            0.998939
          ],
          "worst": 0.998939,
          "n": 20
        },
        "violation_minutes": {
          "mean": 297.0,
          "ci95": [
            297.0,
            297.0
          ],
          "worst": 297.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.041372,
          "ci95": [
            46.041361,
            46.041382
          ],
          "worst": 46.041472,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 4620.45,
          "ci95": [
            4618.88927,
            4622.01073
          ],
          "worst": 4630.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "policy": "p3",
        "seeds": 20,
        "monthly_cost_usd": {
          "mean": 1508.007468,
          "ci95": [
            1507.991582,
            1508.023353
          ],
          "worst": 1508.090958,
          "n": 20
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 20
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 20
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 20
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 20
        },
        "node_launches": {
          "mean": 10971.55,
          "ci95": [
            10966.847988,
            10976.252012
          ],
          "worst": 11001.0,
          "n": 20
        },
        "slo_failure_rate": 1.0
      }
    ],
    "savings_p3_vs_p1": [
      {
        "interruption": "correlated",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.029606,
          "ci95": [
            -0.029629,
            -0.029585
          ],
          "worst": -0.029707,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.23438,
          "ci95": [
            0.234322,
            0.234413
          ],
          "worst": 0.233856,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.086424,
          "ci95": [
            0.086404,
            0.086443
          ],
          "worst": 0.086341,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.23438,
          "ci95": [
            0.234322,
            0.234413
          ],
          "worst": 0.233856,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.26047,
          "ci95": [
            0.260453,
            0.260485
          ],
          "worst": 0.2604,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.23438,
          "ci95": [
            0.234322,
            0.234413
          ],
          "worst": 0.233856,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.3765,
          "ci95": [
            0.376485,
            0.376514
          ],
          "worst": 0.376432,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.23438,
          "ci95": [
            0.234322,
            0.234413
          ],
          "worst": 0.233856,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.434515,
          "ci95": [
            0.434501,
            0.434529
          ],
          "worst": 0.434449,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.23438,
          "ci95": [
            0.234322,
            0.234413
          ],
          "worst": 0.233856,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.027702,
          "ci95": [
            -0.027844,
            -0.027561
          ],
          "worst": -0.028448,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.232723,
          "ci95": [
            0.232121,
            0.233309
          ],
          "worst": 0.230223,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.087966,
          "ci95": [
            0.087842,
            0.088088
          ],
          "worst": 0.087327,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.232723,
          "ci95": [
            0.232121,
            0.233309
          ],
          "worst": 0.230223,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.261468,
          "ci95": [
            0.26137,
            0.261564
          ],
          "worst": 0.26099,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.232723,
          "ci95": [
            0.232121,
            0.233309
          ],
          "worst": 0.230223,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.377136,
          "ci95": [
            0.377056,
            0.377215
          ],
          "worst": 0.376765,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.232723,
          "ci95": [
            0.232121,
            0.233309
          ],
          "worst": 0.230223,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.43497,
          "ci95": [
            0.434898,
            0.435042
          ],
          "worst": 0.434652,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.232723,
          "ci95": [
            0.232121,
            0.233309
          ],
          "worst": 0.230223,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.02959,
          "ci95": [
            -0.029599,
            -0.029582
          ],
          "worst": -0.029645,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.08645,
          "ci95": [
            0.086442,
            0.086457
          ],
          "worst": 0.086404,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.26051,
          "ci95": [
            0.260503,
            0.260516
          ],
          "worst": 0.260479,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.37655,
          "ci95": [
            0.376544,
            0.376555
          ],
          "worst": 0.376522,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.43457,
          "ci95": [
            0.434564,
            0.434575
          ],
          "worst": 0.434538,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 20
        }
      }
    ],
    "savings_p2_vs_p1": [
      {
        "interruption": "correlated",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.237086,
          "ci95": [
            0.237083,
            0.237089
          ],
          "worst": 0.23707,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.148256,
          "ci95": [
            0.148147,
            0.148351
          ],
          "worst": 0.147744,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.312126,
          "ci95": [
            0.312124,
            0.312129
          ],
          "worst": 0.312113,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148256,
          "ci95": [
            0.148147,
            0.148351
          ],
          "worst": 0.147744,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.424687,
          "ci95": [
            0.424686,
            0.424689
          ],
          "worst": 0.424678,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148256,
          "ci95": [
            0.148147,
            0.148351
          ],
          "worst": 0.147744,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.499728,
          "ci95": [
            0.499727,
            0.49973
          ],
          "worst": 0.499722,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148256,
          "ci95": [
            0.148147,
            0.148351
          ],
          "worst": 0.147744,
          "n": 20
        }
      },
      {
        "interruption": "correlated",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.537248,
          "ci95": [
            0.537247,
            0.53725
          ],
          "worst": 0.537243,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148256,
          "ci95": [
            0.148147,
            0.148351
          ],
          "worst": 0.147744,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.23726,
          "ci95": [
            0.237255,
            0.237265
          ],
          "worst": 0.237239,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.147564,
          "ci95": [
            0.147331,
            0.147783
          ],
          "worst": 0.146457,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.312272,
          "ci95": [
            0.312267,
            0.312276
          ],
          "worst": 0.312254,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.147564,
          "ci95": [
            0.147331,
            0.147783
          ],
          "worst": 0.146457,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.424789,
          "ci95": [
            0.424786,
            0.424792
          ],
          "worst": 0.424777,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.147564,
          "ci95": [
            0.147331,
            0.147783
          ],
          "worst": 0.146457,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.499801,
          "ci95": [
            0.499799,
            0.499803
          ],
          "worst": 0.499792,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.147564,
          "ci95": [
            0.147331,
            0.147783
          ],
          "worst": 0.146457,
          "n": 20
        }
      },
      {
        "interruption": "independent",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.537306,
          "ci95": [
            0.537305,
            0.537308
          ],
          "worst": 0.537299,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.147564,
          "ci95": [
            0.147331,
            0.147783
          ],
          "worst": 0.146457,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.237065,
          "ci95": [
            0.237064,
            0.237067
          ],
          "worst": 0.237061,
          "n": 20
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.148441,
          "ci95": [
            0.148441,
            0.148441
          ],
          "worst": 0.148441,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.312109,
          "ci95": [
            0.312108,
            0.31211
          ],
          "worst": 0.312106,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148441,
          "ci95": [
            0.148441,
            0.148441
          ],
          "worst": 0.148441,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.424675,
          "ci95": [
            0.424675,
            0.424676
          ],
          "worst": 0.424673,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148441,
          "ci95": [
            0.148441,
            0.148441
          ],
          "worst": 0.148441,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.499719,
          "ci95": [
            0.499719,
            0.49972
          ],
          "worst": 0.499718,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148441,
          "ci95": [
            0.148441,
            0.148441
          ],
          "worst": 0.148441,
          "n": 20
        }
      },
      {
        "interruption": "peak",
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p2",
        "saving": {
          "mean": 0.537242,
          "ci95": [
            0.537241,
            0.537242
          ],
          "worst": 0.53724,
          "n": 20
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.148441,
          "ci95": [
            0.148441,
            0.148441
          ],
          "worst": 0.148441,
          "n": 20
        }
      }
    ],
    "thresholds_p3_vs_p1": [
      {
        "interruption": "correlated",
        "discount_at_mean": 0.6840687753167285,
        "discount_at_ci_low": 0.6840828392167678,
        "max_mean_saving": 0.434515,
        "swept": [
          0.4,
          0.5,
          0.65,
          0.75,
          0.8
        ]
      },
      {
        "interruption": "independent",
        "discount_at_mean": 0.6833125842929765,
        "discount_at_ci_low": 0.6833921131338277,
        "max_mean_saving": 0.43497,
        "swept": [
          0.4,
          0.5,
          0.65,
          0.75,
          0.8
        ]
      },
      {
        "interruption": "peak",
        "discount_at_mean": 0.6840313684936229,
        "discount_at_ci_low": 0.6840371075740471,
        "max_mean_saving": 0.43457,
        "swept": [
          0.4,
          0.5,
          0.65,
          0.75,
          0.8
        ]
      }
    ]
  },
  "headroom": {
    "table": [
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2358.121704,
          "ci95": [
            2358.121704,
            2358.121704
          ],
          "worst": 2358.121704,
          "n": 10
        },
        "availability": {
          "mean": 0.983791,
          "ci95": [
            0.983791,
            0.983791
          ],
          "worst": 0.983791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 9106.0,
          "ci95": [
            9106.0,
            9106.0
          ],
          "worst": 9106.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 10000.0,
          "ci95": [
            10000.0,
            10000.0
          ],
          "worst": 10000.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2226.0,
          "ci95": [
            2226.0,
            2226.0
          ],
          "worst": 2226.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2667.009037,
          "ci95": [
            2667.009037,
            2667.009037
          ],
          "worst": 2667.009037,
          "n": 10
        },
        "availability": {
          "mean": 0.997455,
          "ci95": [
            0.997455,
            0.997455
          ],
          "worst": 0.997455,
          "n": 10
        },
        "violation_minutes": {
          "mean": 1224.0,
          "ci95": [
            1224.0,
            1224.0
          ],
          "worst": 1224.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 54.950422,
          "ci95": [
            54.950422,
            54.950422
          ],
          "worst": 54.950422,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 2735.0,
          "ci95": [
            2735.0,
            2735.0
          ],
          "worst": 2735.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p1",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2994.180617,
          "ci95": [
            2994.180617,
            2994.180617
          ],
          "worst": 2994.180617,
          "n": 10
        },
        "availability": {
          "mean": 0.999112,
          "ci95": [
            0.999112,
            0.999112
          ],
          "worst": 0.999112,
          "n": 10
        },
        "violation_minutes": {
          "mean": 242.0,
          "ci95": [
            242.0,
            242.0
          ],
          "worst": 242.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.072093,
          "ci95": [
            46.072093,
            46.072093
          ],
          "worst": 46.072093,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 3097.0,
          "ci95": [
            3097.0,
            3097.0
          ],
          "worst": 3097.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2226.594323,
          "ci95": [
            2226.507867,
            2226.680779
          ],
          "worst": 2226.827148,
          "n": 10
        },
        "availability": {
          "mean": 0.998498,
          "ci95": [
            0.998496,
            0.9985
          ],
          "worst": 0.998493,
          "n": 10
        },
        "violation_minutes": {
          "mean": 485.2,
          "ci95": [
            484.333255,
            486.066745
          ],
          "worst": 488.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 47.035728,
          "ci95": [
            47.033036,
            47.03842
          ],
          "worst": 47.040942,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9722.8,
          "ci95": [
            9711.518691,
            9734.081309
          ],
          "worst": 9755.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.376315,
          "ci95": [
            1976.300075,
            1976.452554
          ],
          "worst": 1976.578642,
          "n": 10
        },
        "availability": {
          "mean": 0.998498,
          "ci95": [
            0.998496,
            0.9985
          ],
          "worst": 0.998493,
          "n": 10
        },
        "violation_minutes": {
          "mean": 485.2,
          "ci95": [
            484.333255,
            486.066745
          ],
          "worst": 488.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 47.035728,
          "ci95": [
            47.033036,
            47.03842
          ],
          "worst": 47.040942,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9722.8,
          "ci95": [
            9711.518691,
            9734.081309
          ],
          "worst": 9755.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1601.049302,
          "ci95": [
            1600.988053,
            1601.110552
          ],
          "worst": 1601.205883,
          "n": 10
        },
        "availability": {
          "mean": 0.998498,
          "ci95": [
            0.998496,
            0.9985
          ],
          "worst": 0.998493,
          "n": 10
        },
        "violation_minutes": {
          "mean": 485.2,
          "ci95": [
            484.333255,
            486.066745
          ],
          "worst": 488.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 47.035728,
          "ci95": [
            47.033036,
            47.03842
          ],
          "worst": 47.040942,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9722.8,
          "ci95": [
            9711.518691,
            9734.081309
          ],
          "worst": 9755.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1350.831294,
          "ci95": [
            1350.779663,
            1350.882925
          ],
          "worst": 1350.957377,
          "n": 10
        },
        "availability": {
          "mean": 0.998498,
          "ci95": [
            0.998496,
            0.9985
          ],
          "worst": 0.998493,
          "n": 10
        },
        "violation_minutes": {
          "mean": 485.2,
          "ci95": [
            484.333255,
            486.066745
          ],
          "worst": 488.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 47.035728,
          "ci95": [
            47.033036,
            47.03842
          ],
          "worst": 47.040942,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9722.8,
          "ci95": [
            9711.518691,
            9734.081309
          ],
          "worst": 9755.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1225.72229,
          "ci95": [
            1225.675286,
            1225.769293
          ],
          "worst": 1225.833123,
          "n": 10
        },
        "availability": {
          "mean": 0.998498,
          "ci95": [
            0.998496,
            0.9985
          ],
          "worst": 0.998493,
          "n": 10
        },
        "violation_minutes": {
          "mean": 485.2,
          "ci95": [
            484.333255,
            486.066745
          ],
          "worst": 488.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 47.035728,
          "ci95": [
            47.033036,
            47.03842
          ],
          "worst": 47.040942,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9722.8,
          "ci95": [
            9711.518691,
            9734.081309
          ],
          "worst": 9755.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2545.381845,
          "ci95": [
            2545.322336,
            2545.441353
          ],
          "worst": 2545.508738,
          "n": 10
        },
        "availability": {
          "mean": 0.999484,
          "ci95": [
            0.999481,
            0.999486
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.3,
          "ci95": [
            150.427998,
            154.172002
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000946,
          "ci95": [
            46.000937,
            46.000954
          ],
          "worst": 46.000975,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11166.8,
          "ci95": [
            11156.751402,
            11176.848598
          ],
          "worst": 11190.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2259.384517,
          "ci95": [
            2259.331567,
            2259.437467
          ],
          "worst": 2259.506815,
          "n": 10
        },
        "availability": {
          "mean": 0.999484,
          "ci95": [
            0.999481,
            0.999486
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.3,
          "ci95": [
            150.427998,
            154.172002
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000946,
          "ci95": [
            46.000937,
            46.000954
          ],
          "worst": 46.000975,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11166.8,
          "ci95": [
            11156.751402,
            11176.848598
          ],
          "worst": 11190.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1830.388527,
          "ci95": [
            1830.344141,
            1830.432912
          ],
          "worst": 1830.50393,
          "n": 10
        },
        "availability": {
          "mean": 0.999484,
          "ci95": [
            0.999481,
            0.999486
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.3,
          "ci95": [
            150.427998,
            154.172002
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000946,
          "ci95": [
            46.000937,
            46.000954
          ],
          "worst": 46.000975,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11166.8,
          "ci95": [
            11156.751402,
            11176.848598
          ],
          "worst": 11190.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1544.391199,
          "ci95": [
            1544.351249,
            1544.43115
          ],
          "worst": 1544.502006,
          "n": 10
        },
        "availability": {
          "mean": 0.999484,
          "ci95": [
            0.999481,
            0.999486
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.3,
          "ci95": [
            150.427998,
            154.172002
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000946,
          "ci95": [
            46.000937,
            46.000954
          ],
          "worst": 46.000975,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11166.8,
          "ci95": [
            11156.751402,
            11176.848598
          ],
          "worst": 11190.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1401.392536,
          "ci95": [
            1401.354279,
            1401.430793
          ],
          "worst": 1401.501044,
          "n": 10
        },
        "availability": {
          "mean": 0.999484,
          "ci95": [
            0.999481,
            0.999486
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.3,
          "ci95": [
            150.427998,
            154.172002
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000946,
          "ci95": [
            46.000937,
            46.000954
          ],
          "worst": 46.000975,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11166.8,
          "ci95": [
            11156.751402,
            11176.848598
          ],
          "worst": 11190.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2861.095381,
          "ci95": [
            2860.971542,
            2861.219219
          ],
          "worst": 2861.355585,
          "n": 10
        },
        "availability": {
          "mean": 0.999777,
          "ci95": [
            0.999777,
            0.999777
          ],
          "worst": 0.999777,
          "n": 10
        },
        "violation_minutes": {
          "mean": 64.0,
          "ci95": [
            64.0,
            64.0
          ],
          "worst": 64.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12665.7,
          "ci95": [
            12656.68471,
            12674.71529
          ],
          "worst": 12682.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2538.500243,
          "ci95": [
            2538.389893,
            2538.610592
          ],
          "worst": 2538.754346,
          "n": 10
        },
        "availability": {
          "mean": 0.999777,
          "ci95": [
            0.999777,
            0.999777
          ],
          "worst": 0.999777,
          "n": 10
        },
        "violation_minutes": {
          "mean": 64.0,
          "ci95": [
            64.0,
            64.0
          ],
          "worst": 64.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12665.7,
          "ci95": [
            12656.68471,
            12674.71529
          ],
          "worst": 12682.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2054.607535,
          "ci95": [
            2054.516202,
            2054.698868
          ],
          "worst": 2054.852486,
          "n": 10
        },
        "availability": {
          "mean": 0.999777,
          "ci95": [
            0.999777,
            0.999777
          ],
          "worst": 0.999777,
          "n": 10
        },
        "violation_minutes": {
          "mean": 64.0,
          "ci95": [
            64.0,
            64.0
          ],
          "worst": 64.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12665.7,
          "ci95": [
            12656.68471,
            12674.71529
          ],
          "worst": 12682.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1732.012397,
          "ci95": [
            1731.932479,
            1732.092316
          ],
          "worst": 1732.251247,
          "n": 10
        },
        "availability": {
          "mean": 0.999777,
          "ci95": [
            0.999777,
            0.999777
          ],
          "worst": 0.999777,
          "n": 10
        },
        "violation_minutes": {
          "mean": 64.0,
          "ci95": [
            64.0,
            64.0
          ],
          "worst": 64.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12665.7,
          "ci95": [
            12656.68471,
            12674.71529
          ],
          "worst": 12682.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1570.714828,
          "ci95": [
            1570.64006,
            1570.789596
          ],
          "worst": 1570.950627,
          "n": 10
        },
        "availability": {
          "mean": 0.999777,
          "ci95": [
            0.999777,
            0.999777
          ],
          "worst": 0.999777,
          "n": 10
        },
        "violation_minutes": {
          "mean": 64.0,
          "ci95": [
            64.0,
            64.0
          ],
          "worst": 64.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12665.7,
          "ci95": [
            12656.68471,
            12674.71529
          ],
          "worst": 12682.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2428.68938,
          "ci95": [
            2428.645454,
            2428.733306
          ],
          "worst": 2428.802106,
          "n": 10
        },
        "availability": {
          "mean": 0.999471,
          "ci95": [
            0.999469,
            0.999472
          ],
          "worst": 0.999467,
          "n": 10
        },
        "violation_minutes": {
          "mean": 153.5,
          "ci95": [
            153.061731,
            153.938269
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.001808,
          "ci95": [
            46.0018,
            46.001816
          ],
          "worst": 46.001813,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9783.2,
          "ci95": [
            9773.219598,
            9793.180402
          ],
          "worst": 9807.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2155.55139,
          "ci95": [
            2155.512555,
            2155.590226
          ],
          "worst": 2155.659809,
          "n": 10
        },
        "availability": {
          "mean": 0.999471,
          "ci95": [
            0.999469,
            0.999472
          ],
          "worst": 0.999467,
          "n": 10
        },
        "violation_minutes": {
          "mean": 153.5,
          "ci95": [
            153.061731,
            153.938269
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.001808,
          "ci95": [
            46.0018,
            46.001816
          ],
          "worst": 46.001813,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9783.2,
          "ci95": [
            9773.219598,
            9793.180402
          ],
          "worst": 9807.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1745.844406,
          "ci95": [
            1745.81031,
            1745.878501
          ],
          "worst": 1745.946362,
          "n": 10
        },
        "availability": {
          "mean": 0.999471,
          "ci95": [
            0.999469,
            0.999472
          ],
          "worst": 0.999467,
          "n": 10
        },
        "violation_minutes": {
          "mean": 153.5,
          "ci95": [
            153.061731,
            153.938269
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.001808,
          "ci95": [
            46.0018,
            46.001816
          ],
          "worst": 46.001813,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9783.2,
          "ci95": [
            9773.219598,
            9793.180402
          ],
          "worst": 9807.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1472.706416,
          "ci95": [
            1472.672906,
            1472.739926
          ],
          "worst": 1472.804065,
          "n": 10
        },
        "availability": {
          "mean": 0.999471,
          "ci95": [
            0.999469,
            0.999472
          ],
          "worst": 0.999467,
          "n": 10
        },
        "violation_minutes": {
          "mean": 153.5,
          "ci95": [
            153.061731,
            153.938269
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.001808,
          "ci95": [
            46.0018,
            46.001816
          ],
          "worst": 46.001813,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9783.2,
          "ci95": [
            9773.219598,
            9793.180402
          ],
          "worst": 9807.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1336.137421,
          "ci95": [
            1336.103358,
            1336.171485
          ],
          "worst": 1336.232916,
          "n": 10
        },
        "availability": {
          "mean": 0.999471,
          "ci95": [
            0.999469,
            0.999472
          ],
          "worst": 0.999467,
          "n": 10
        },
        "violation_minutes": {
          "mean": 153.5,
          "ci95": [
            153.061731,
            153.938269
          ],
          "worst": 155.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.001808,
          "ci95": [
            46.0018,
            46.001816
          ],
          "worst": 46.001813,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9783.2,
          "ci95": [
            9773.219598,
            9793.180402
          ],
          "worst": 9807.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2745.947236,
          "ci95": [
            2745.85597,
            2746.038501
          ],
          "worst": 2746.17204,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2436.49509,
          "ci95": [
            2436.409512,
            2436.580667
          ],
          "worst": 2436.711611,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.31687,
          "ci95": [
            1972.239411,
            1972.39433
          ],
          "worst": 1972.520968,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1662.864724,
          "ci95": [
            1662.79233,
            1662.937119
          ],
          "worst": 1663.06054,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1508.138651,
          "ci95": [
            1508.068662,
            1508.208641
          ],
          "worst": 1508.330326,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 3062.797355,
          "ci95": [
            3062.683688,
            3062.911022
          ],
          "worst": 3063.010966,
          "n": 10
        },
        "availability": {
          "mean": 0.999888,
          "ci95": [
            0.999886,
            0.999889
          ],
          "worst": 0.999887,
          "n": 10
        },
        "violation_minutes": {
          "mean": 34.5,
          "ci95": [
            33.830533,
            35.169467
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12518.1,
          "ci95": [
            12505.429881,
            12530.770119
          ],
          "worst": 12539.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2717.557752,
          "ci95": [
            2717.459453,
            2717.656051
          ],
          "worst": 2717.752148,
          "n": 10
        },
        "availability": {
          "mean": 0.999888,
          "ci95": [
            0.999886,
            0.999889
          ],
          "worst": 0.999887,
          "n": 10
        },
        "violation_minutes": {
          "mean": 34.5,
          "ci95": [
            33.830533,
            35.169467
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12518.1,
          "ci95": [
            12505.429881,
            12530.770119
          ],
          "worst": 12539.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2199.698347,
          "ci95": [
            2199.622059,
            2199.774636
          ],
          "worst": 2199.863922,
          "n": 10
        },
        "availability": {
          "mean": 0.999888,
          "ci95": [
            0.999886,
            0.999889
          ],
          "worst": 0.999887,
          "n": 10
        },
        "violation_minutes": {
          "mean": 34.5,
          "ci95": [
            33.830533,
            35.169467
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12518.1,
          "ci95": [
            12505.429881,
            12530.770119
          ],
          "worst": 12539.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1854.458744,
          "ci95": [
            1854.395864,
            1854.521625
          ],
          "worst": 1854.605105,
          "n": 10
        },
        "availability": {
          "mean": 0.999888,
          "ci95": [
            0.999886,
            0.999889
          ],
          "worst": 0.999887,
          "n": 10
        },
        "violation_minutes": {
          "mean": 34.5,
          "ci95": [
            33.830533,
            35.169467
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12518.1,
          "ci95": [
            12505.429881,
            12530.770119
          ],
          "worst": 12539.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1681.838943,
          "ci95": [
            1681.782112,
            1681.895774
          ],
          "worst": 1681.975696,
          "n": 10
        },
        "availability": {
          "mean": 0.999888,
          "ci95": [
            0.999886,
            0.999889
          ],
          "worst": 0.999887,
          "n": 10
        },
        "violation_minutes": {
          "mean": 34.5,
          "ci95": [
            33.830533,
            35.169467
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12518.1,
          "ci95": [
            12505.429881,
            12530.770119
          ],
          "worst": 12539.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2628.798007,
          "ci95": [
            2628.706987,
            2628.889027
          ],
          "worst": 2629.068504,
          "n": 10
        },
        "availability": {
          "mean": 0.999763,
          "ci95": [
            0.999763,
            0.999763
          ],
          "worst": 0.999763,
          "n": 10
        },
        "violation_minutes": {
          "mean": 70.0,
          "ci95": [
            70.0,
            70.0
          ],
          "worst": 70.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000004,
          "ci95": [
            46.000004,
            46.000004
          ],
          "worst": 46.000005,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9782.6,
          "ci95": [
            9773.443072,
            9791.756928
          ],
          "worst": 9802.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2332.882179,
          "ci95": [
            2332.799595,
            2332.964763
          ],
          "worst": 2333.122358,
          "n": 10
        },
        "availability": {
          "mean": 0.999763,
          "ci95": [
            0.999763,
            0.999763
          ],
          "worst": 0.999763,
          "n": 10
        },
        "violation_minutes": {
          "mean": 70.0,
          "ci95": [
            70.0,
            70.0
          ],
          "worst": 70.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000004,
          "ci95": [
            46.000004,
            46.000004
          ],
          "worst": 46.000005,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9782.6,
          "ci95": [
            9773.443072,
            9791.756928
          ],
          "worst": 9802.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1889.008437,
          "ci95": [
            1888.937652,
            1889.079221
          ],
          "worst": 1889.203139,
          "n": 10
        },
        "availability": {
          "mean": 0.999763,
          "ci95": [
            0.999763,
            0.999763
          ],
          "worst": 0.999763,
          "n": 10
        },
        "violation_minutes": {
          "mean": 70.0,
          "ci95": [
            70.0,
            70.0
          ],
          "worst": 70.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000004,
          "ci95": [
            46.000004,
            46.000004
          ],
          "worst": 46.000005,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9782.6,
          "ci95": [
            9773.443072,
            9791.756928
          ],
          "worst": 9802.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1593.092609,
          "ci95": [
            1593.028873,
            1593.156344
          ],
          "worst": 1593.256994,
          "n": 10
        },
        "availability": {
          "mean": 0.999763,
          "ci95": [
            0.999763,
            0.999763
          ],
          "worst": 0.999763,
          "n": 10
        },
        "violation_minutes": {
          "mean": 70.0,
          "ci95": [
            70.0,
            70.0
          ],
          "worst": 70.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000004,
          "ci95": [
            46.000004,
            46.000004
          ],
          "worst": 46.000005,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9782.6,
          "ci95": [
            9773.443072,
            9791.756928
          ],
          "worst": 9802.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1445.134695,
          "ci95": [
            1445.074152,
            1445.195238
          ],
          "worst": 1445.283921,
          "n": 10
        },
        "availability": {
          "mean": 0.999763,
          "ci95": [
            0.999763,
            0.999763
          ],
          "worst": 0.999763,
          "n": 10
        },
        "violation_minutes": {
          "mean": 70.0,
          "ci95": [
            70.0,
            70.0
          ],
          "worst": 70.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000004,
          "ci95": [
            46.000004,
            46.000004
          ],
          "worst": 46.000005,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 9782.6,
          "ci95": [
            9773.443072,
            9791.756928
          ],
          "worst": 9802.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2940.497823,
          "ci95": [
            2940.395804,
            2940.599842
          ],
          "worst": 2940.704242,
          "n": 10
        },
        "availability": {
          "mean": 0.999891,
          "ci95": [
            0.999891,
            0.999892
          ],
          "worst": 0.999891,
          "n": 10
        },
        "violation_minutes": {
          "mean": 28.9,
          "ci95": [
            28.704,
            29.096
          ],
          "worst": 29.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11075.0,
          "ci95": [
            11058.816312,
            11091.183688
          ],
          "worst": 11117.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2609.374636,
          "ci95": [
            2609.282139,
            2609.467133
          ],
          "worst": 2609.583722,
          "n": 10
        },
        "availability": {
          "mean": 0.999891,
          "ci95": [
            0.999891,
            0.999892
          ],
          "worst": 0.999891,
          "n": 10
        },
        "violation_minutes": {
          "mean": 28.9,
          "ci95": [
            28.704,
            29.096
          ],
          "worst": 29.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11075.0,
          "ci95": [
            11058.816312,
            11091.183688
          ],
          "worst": 11117.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2112.689855,
          "ci95": [
            2112.60944,
            2112.770269
          ],
          "worst": 2112.902943,
          "n": 10
        },
        "availability": {
          "mean": 0.999891,
          "ci95": [
            0.999891,
            0.999892
          ],
          "worst": 0.999891,
          "n": 10
        },
        "violation_minutes": {
          "mean": 28.9,
          "ci95": [
            28.704,
            29.096
          ],
          "worst": 29.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11075.0,
          "ci95": [
            11058.816312,
            11091.183688
          ],
          "worst": 11117.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1781.566667,
          "ci95": [
            1781.492282,
            1781.641053
          ],
          "worst": 1781.782423,
          "n": 10
        },
        "availability": {
          "mean": 0.999891,
          "ci95": [
            0.999891,
            0.999892
          ],
          "worst": 0.999891,
          "n": 10
        },
        "violation_minutes": {
          "mean": 28.9,
          "ci95": [
            28.704,
            29.096
          ],
          "worst": 29.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11075.0,
          "ci95": [
            11058.816312,
            11091.183688
          ],
          "worst": 11117.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1616.005074,
          "ci95": [
            1615.932932,
            1616.077215
          ],
          "worst": 1616.222163,
          "n": 10
        },
        "availability": {
          "mean": 0.999891,
          "ci95": [
            0.999891,
            0.999892
          ],
          "worst": 0.999891,
          "n": 10
        },
        "violation_minutes": {
          "mean": 28.9,
          "ci95": [
            28.704,
            29.096
          ],
          "worst": 29.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11075.0,
          "ci95": [
            11058.816312,
            11091.183688
          ],
          "worst": 11117.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.4,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 3260.013957,
          "ci95": [
            3259.923559,
            3260.104354
          ],
          "worst": 3260.207938,
          "n": 10
        },
        "availability": {
          "mean": 0.999958,
          "ci95": [
            0.999958,
            0.999958
          ],
          "worst": 0.999958,
          "n": 10
        },
        "violation_minutes": {
          "mean": 12.0,
          "ci95": [
            12.0,
            12.0
          ],
          "worst": 12.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12848.2,
          "ci95": [
            12839.911159,
            12856.488841
          ],
          "worst": 12868.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.5,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2892.031447,
          "ci95": [
            2891.952902,
            2892.109992
          ],
          "worst": 2892.20142,
          "n": 10
        },
        "availability": {
          "mean": 0.999958,
          "ci95": [
            0.999958,
            0.999958
          ],
          "worst": 0.999958,
          "n": 10
        },
        "violation_minutes": {
          "mean": 12.0,
          "ci95": [
            12.0,
            12.0
          ],
          "worst": 12.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12848.2,
          "ci95": [
            12839.911159,
            12856.488841
          ],
          "worst": 12868.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.65,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 2340.057682,
          "ci95": [
            2339.995462,
            2340.119903
          ],
          "worst": 2340.191642,
          "n": 10
        },
        "availability": {
          "mean": 0.999958,
          "ci95": [
            0.999958,
            0.999958
          ],
          "worst": 0.999958,
          "n": 10
        },
        "violation_minutes": {
          "mean": 12.0,
          "ci95": [
            12.0,
            12.0
          ],
          "worst": 12.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12848.2,
          "ci95": [
            12839.911159,
            12856.488841
          ],
          "worst": 12868.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.75,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.075173,
          "ci95": [
            1972.022163,
            1972.128182
          ],
          "worst": 1972.198642,
          "n": 10
        },
        "availability": {
          "mean": 0.999958,
          "ci95": [
            0.999958,
            0.999958
          ],
          "worst": 0.999958,
          "n": 10
        },
        "violation_minutes": {
          "mean": 12.0,
          "ci95": [
            12.0,
            12.0
          ],
          "worst": 12.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12848.2,
          "ci95": [
            12839.911159,
            12856.488841
          ],
          "worst": 12868.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "policy": "p3",
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.8,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1788.083918,
          "ci95": [
            1788.03472,
            1788.133116
          ],
          "worst": 1788.208361,
          "n": 10
        },
        "availability": {
          "mean": 0.999958,
          "ci95": [
            0.999958,
            0.999958
          ],
          "worst": 0.999958,
          "n": 10
        },
        "violation_minutes": {
          "mean": 12.0,
          "ci95": [
            12.0,
            12.0
          ],
          "worst": 12.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 12848.2,
          "ci95": [
            12839.911159,
            12856.488841
          ],
          "worst": 12868.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      }
    ],
    "savings_p3_vs_p1": [
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.055776,
          "ci95": [
            0.055741,
            0.055811
          ],
          "worst": 0.055678,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.470658,
          "ci95": [
            1.470488,
            1.470871
          ],
          "worst": 1.470178,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.161885,
          "ci95": [
            0.161855,
            0.161916
          ],
          "worst": 0.1618,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.470658,
          "ci95": [
            1.470488,
            1.470871
          ],
          "worst": 1.470178,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.321049,
          "ci95": [
            0.321024,
            0.321073
          ],
          "worst": 0.320983,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.470658,
          "ci95": [
            1.470488,
            1.470871
          ],
          "worst": 1.470178,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.427158,
          "ci95": [
            0.427137,
            0.427179
          ],
          "worst": 0.427104,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.470658,
          "ci95": [
            1.470488,
            1.470871
          ],
          "worst": 1.470178,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.0,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.480212,
          "ci95": [
            0.480194,
            0.480231
          ],
          "worst": 0.480165,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.470658,
          "ci95": [
            1.470488,
            1.470871
          ],
          "worst": 1.470178,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.045604,
          "ci95": [
            0.045584,
            0.045626
          ],
          "worst": 0.045557,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.202893,
          "ci95": [
            0.202646,
            0.203177
          ],
          "worst": 0.202323,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.15284,
          "ci95": [
            0.152821,
            0.152859
          ],
          "worst": 0.152794,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.202893,
          "ci95": [
            0.202646,
            0.203177
          ],
          "worst": 0.202323,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.313692,
          "ci95": [
            0.313677,
            0.313708
          ],
          "worst": 0.313649,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.202893,
          "ci95": [
            0.202646,
            0.203177
          ],
          "worst": 0.202323,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.420928,
          "ci95": [
            0.420913,
            0.420942
          ],
          "worst": 0.420886,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.202893,
          "ci95": [
            0.202646,
            0.203177
          ],
          "worst": 0.202323,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.15,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.474545,
          "ci95": [
            0.474532,
            0.474559
          ],
          "worst": 0.474505,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.202893,
          "ci95": [
            0.202646,
            0.203177
          ],
          "worst": 0.202323,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.044448,
          "ci95": [
            0.044411,
            0.044489
          ],
          "worst": 0.044361,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.066515,
          "ci95": [
            0.066515,
            0.066515
          ],
          "worst": 0.066515,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.152189,
          "ci95": [
            0.152155,
            0.152225
          ],
          "worst": 0.152104,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.066515,
          "ci95": [
            0.066515,
            0.066515
          ],
          "worst": 0.066515,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.3138,
          "ci95": [
            0.313771,
            0.313829
          ],
          "worst": 0.313718,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.066515,
          "ci95": [
            0.066515,
            0.066515
          ],
          "worst": 0.066515,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.42154,
          "ci95": [
            0.421515,
            0.421566
          ],
          "worst": 0.421461,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.066515,
          "ci95": [
            0.066515,
            0.066515
          ],
          "worst": 0.066515,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 0,
        "headroomH": 0.3,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.475411,
          "ci95": [
            0.475387,
            0.475434
          ],
          "worst": 0.475332,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.066515,
          "ci95": [
            0.066515,
            0.066515
          ],
          "worst": 0.066515,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.029925,
          "ci95": [
            -0.029942,
            -0.029907
          ],
          "worst": -0.029973,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.567947,
          "ci95": [
            1.567804,
            1.568084
          ],
          "worst": 1.567581,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.085903,
          "ci95": [
            0.085888,
            0.085919
          ],
          "worst": 0.085857,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.567947,
          "ci95": [
            1.567804,
            1.568084
          ],
          "worst": 1.567581,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.259646,
          "ci95": [
            0.259633,
            0.25966
          ],
          "worst": 0.259603,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.567947,
          "ci95": [
            1.567804,
            1.568084
          ],
          "worst": 1.567581,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.375475,
          "ci95": [
            0.375461,
            0.375488
          ],
          "worst": 0.375433,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.567947,
          "ci95": [
            1.567804,
            1.568084
          ],
          "worst": 1.567581,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.0,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.433389,
          "ci95": [
            0.433375,
            0.433402
          ],
          "worst": 0.433349,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.567947,
          "ci95": [
            1.567804,
            1.568084
          ],
          "worst": 1.567581,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.029598,
          "ci95": [
            -0.029631,
            -0.029566
          ],
          "worst": -0.029682,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.086432,
          "ci95": [
            0.0864,
            0.086461
          ],
          "worst": 0.08635,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.260476,
          "ci95": [
            0.260447,
            0.260503
          ],
          "worst": 0.2604,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.376506,
          "ci95": [
            0.376479,
            0.376531
          ],
          "worst": 0.376432,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.15,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.434521,
          "ci95": [
            0.434494,
            0.434544
          ],
          "worst": 0.434449,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.234404,
          "ci95": [
            0.234404,
            0.234404
          ],
          "worst": 0.234404,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.022917,
          "ci95": [
            -0.02295,
            -0.022878
          ],
          "worst": -0.022988,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.07754,
          "ci95": [
            0.077437,
            0.077689
          ],
          "worst": 0.077437,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.092387,
          "ci95": [
            0.092358,
            0.09242
          ],
          "worst": 0.092322,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.07754,
          "ci95": [
            0.077437,
            0.077689
          ],
          "worst": 0.077437,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.265342,
          "ci95": [
            0.265319,
            0.265367
          ],
          "worst": 0.265287,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.07754,
          "ci95": [
            0.077437,
            0.077689
          ],
          "worst": 0.077437,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.380646,
          "ci95": [
            0.380627,
            0.380666
          ],
          "worst": 0.380597,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.07754,
          "ci95": [
            0.077437,
            0.077689
          ],
          "worst": 0.077437,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 8,
        "headroomH": 0.3,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.438297,
          "ci95": [
            0.43828,
            0.438316
          ],
          "worst": 0.438252,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.07754,
          "ci95": [
            0.077437,
            0.077689
          ],
          "worst": 0.077437,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.114785,
          "ci95": [
            -0.11482,
            -0.114749
          ],
          "worst": -0.114899,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.597156,
          "ci95": [
            1.597156,
            1.597156
          ],
          "worst": 1.597156,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.010703,
          "ci95": [
            0.010671,
            0.010736
          ],
          "worst": 0.010601,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.597156,
          "ci95": [
            1.597156,
            1.597156
          ],
          "worst": 1.597156,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.198935,
          "ci95": [
            0.198907,
            0.198964
          ],
          "worst": 0.198853,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 1.597156,
          "ci95": [
            1.597156,
            1.597156
          ],
          "worst": 1.597156,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.324423,
          "ci95": [
            0.324398,
            0.324449
          ],
          "worst": 0.324353,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.597156,
          "ci95": [
            1.597156,
            1.597156
          ],
          "worst": 1.597156,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.0,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.387167,
          "ci95": [
            0.387143,
            0.387192
          ],
          "worst": 0.387104,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 1.597156,
          "ci95": [
            1.597156,
            1.597156
          ],
          "worst": 1.597156,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.102545,
          "ci95": [
            -0.10258,
            -0.102509
          ],
          "worst": -0.102623,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.243682,
          "ci95": [
            0.243656,
            0.243732
          ],
          "worst": 0.243656,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.02161,
          "ci95": [
            0.021577,
            0.021642
          ],
          "worst": 0.021532,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.243682,
          "ci95": [
            0.243656,
            0.243732
          ],
          "worst": 0.243656,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.207843,
          "ci95": [
            0.207814,
            0.20787
          ],
          "worst": 0.207763,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.243682,
          "ci95": [
            0.243656,
            0.243732
          ],
          "worst": 0.243656,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.331998,
          "ci95": [
            0.331971,
            0.332023
          ],
          "worst": 0.331917,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.243682,
          "ci95": [
            0.243656,
            0.243732
          ],
          "worst": 0.243656,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.15,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.394076,
          "ci95": [
            0.394049,
            0.3941
          ],
          "worst": 0.393994,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.243682,
          "ci95": [
            0.243656,
            0.243732
          ],
          "worst": 0.243656,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.4,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": -0.088783,
          "ci95": [
            -0.088811,
            -0.088754
          ],
          "worst": -0.088848,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.084588,
          "ci95": [
            0.084588,
            0.084588
          ],
          "worst": 0.084588,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.5,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.034116,
          "ci95": [
            0.034092,
            0.034141
          ],
          "worst": 0.034059,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.084588,
          "ci95": [
            0.084588,
            0.084588
          ],
          "worst": 0.084588,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.65,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.218465,
          "ci95": [
            0.218445,
            0.218485
          ],
          "worst": 0.21842,
          "n": 10
        },
        "seeds_reaching_target": 0.0,
        "availability_delta_pp": {
          "mean": 0.084588,
          "ci95": [
            0.084588,
            0.084588
          ],
          "worst": 0.084588,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.75,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.341364,
          "ci95": [
            0.341347,
            0.341381
          ],
          "worst": 0.341323,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.084588,
          "ci95": [
            0.084588,
            0.084588
          ],
          "worst": 0.084588,
          "n": 10
        }
      },
      {
        "drainHeadroomVcpu": 16,
        "headroomH": 0.3,
        "discount": 0.8,
        "baseline": "p1",
        "candidate": "p3",
        "saving": {
          "mean": 0.402814,
          "ci95": [
            0.402798,
            0.402829
          ],
          "worst": 0.402772,
          "n": 10
        },
        "seeds_reaching_target": 1.0,
        "availability_delta_pp": {
          "mean": 0.084588,
          "ci95": [
            0.084588,
            0.084588
          ],
          "worst": 0.084588,
          "n": 10
        }
      }
    ]
  },
  "sensitivity": {
    "table": [
      {
        "q": 0.1667,
        "leadTimeSeconds": 30,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.19397,
          "ci95": [
            1963.151369,
            1963.236572
          ],
          "worst": 1963.323735,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 110.91016,
          "ci95": [
            92.042951,
            129.777369
          ],
          "worst": 146.720987,
          "n": 10
        },
        "node_launches": {
          "mean": 10708.3,
          "ci95": [
            10696.800405,
            10719.799595
          ],
          "worst": 10737.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 30,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.307589,
          "ci95": [
            1963.256078,
            1963.3591
          ],
          "worst": 1963.449637,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10719.1,
          "ci95": [
            10706.285836,
            10731.914164
          ],
          "worst": 10747.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 30,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.307589,
          "ci95": [
            1963.256078,
            1963.3591
          ],
          "worst": 1963.449637,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10719.1,
          "ci95": [
            10706.285836,
            10731.914164
          ],
          "worst": 10747.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 90,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.087529,
          "ci95": [
            1972.058058,
            1972.117
          ],
          "worst": 1972.150651,
          "n": 10
        },
        "availability": {
          "mean": 0.999796,
          "ci95": [
            0.999793,
            0.9998
          ],
          "worst": 0.99978,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.1,
          "ci95": [
            57.904,
            58.296
          ],
          "worst": 59.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 113.721743,
          "ci95": [
            94.672211,
            132.771274
          ],
          "worst": 156.772008,
          "n": 10
        },
        "node_launches": {
          "mean": 11008.7,
          "ci95": [
            10997.830096,
            11019.569904
          ],
          "worst": 11038.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 90,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.316222,
          "ci95": [
            1972.2386,
            1972.393843
          ],
          "worst": 1972.520968,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 90,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.31687,
          "ci95": [
            1972.239411,
            1972.39433
          ],
          "worst": 1972.520968,
          "n": 10
        },
        "availability": {
          "mean": 0.999799,
          "ci95": [
            0.999799,
            0.999799
          ],
          "worst": 0.999799,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.0,
          "ci95": [
            58.0,
            58.0
          ],
          "worst": 58.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11023.0,
          "ci95": [
            11009.045559,
            11036.954441
          ],
          "worst": 11051.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 180,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1975.935922,
          "ci95": [
            1975.882903,
            1975.988941
          ],
          "worst": 1976.076294,
          "n": 10
        },
        "availability": {
          "mean": 0.999513,
          "ci95": [
            0.99951,
            0.999516
          ],
          "worst": 0.999502,
          "n": 10
        },
        "violation_minutes": {
          "mean": 143.0,
          "ci95": [
            140.680897,
            145.319103
          ],
          "worst": 146.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.00001,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 108.780714,
          "ci95": [
            92.198411,
            125.363017
          ],
          "worst": 146.293959,
          "n": 10
        },
        "node_launches": {
          "mean": 11641.5,
          "ci95": [
            11634.020831,
            11648.979169
          ],
          "worst": 11657.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 180,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.108729,
          "ci95": [
            1976.041197,
            1976.176262
          ],
          "worst": 1976.289391,
          "n": 10
        },
        "availability": {
          "mean": 0.999513,
          "ci95": [
            0.999512,
            0.999514
          ],
          "worst": 0.999508,
          "n": 10
        },
        "violation_minutes": {
          "mean": 145.2,
          "ci95": [
            144.938667,
            145.461333
          ],
          "worst": 146.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.00001,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11651.5,
          "ci95": [
            11641.928053,
            11661.071947
          ],
          "worst": 11669.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.1667,
        "leadTimeSeconds": 180,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.109928,
          "ci95": [
            1976.041933,
            1976.177923
          ],
          "worst": 1976.289391,
          "n": 10
        },
        "availability": {
          "mean": 0.999514,
          "ci95": [
            0.999513,
            0.999514
          ],
          "worst": 0.999513,
          "n": 10
        },
        "violation_minutes": {
          "mean": 145.2,
          "ci95": [
            144.938667,
            145.461333
          ],
          "worst": 146.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.00001,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11651.6,
          "ci95": [
            11642.001557,
            11661.198443
          ],
          "worst": 11669.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 30,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.148012,
          "ci95": [
            1963.092319,
            1963.203705
          ],
          "worst": 1963.317606,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999965,
            0.999966
          ],
          "worst": 0.999964,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.1,
          "ci95": [
            18.904,
            19.296
          ],
          "worst": 20.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 199.563263,
          "ci95": [
            164.980298,
            234.146228
          ],
          "worst": 267.376648,
          "n": 10
        },
        "node_launches": {
          "mean": 10753.8,
          "ci95": [
            10733.688791,
            10773.911209
          ],
          "worst": 10802.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 30,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.491112,
          "ci95": [
            1963.424606,
            1963.557618
          ],
          "worst": 1963.706264,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10775.6,
          "ci95": [
            10753.465206,
            10797.734794
          ],
          "worst": 10818.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 30,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.491112,
          "ci95": [
            1963.424606,
            1963.557618
          ],
          "worst": 1963.706264,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10775.6,
          "ci95": [
            10753.465206,
            10797.734794
          ],
          "worst": 10818.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 90,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.037343,
          "ci95": [
            1971.988548,
            1972.086139
          ],
          "worst": 1972.139025,
          "n": 10
        },
        "availability": {
          "mean": 0.999795,
          "ci95": [
            0.999789,
            0.9998
          ],
          "worst": 0.99977,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.5,
          "ci95": [
            57.897656,
            59.102344
          ],
          "worst": 61.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 206.114582,
          "ci95": [
            170.203054,
            242.02611
          ],
          "worst": 285.613278,
          "n": 10
        },
        "node_launches": {
          "mean": 11059.4,
          "ci95": [
            11041.338671,
            11077.461329
          ],
          "worst": 11105.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 90,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.434874,
          "ci95": [
            1972.340929,
            1972.528818
          ],
          "worst": 1972.663364,
          "n": 10
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999797,
            0.999799
          ],
          "worst": 0.999794,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.1,
          "ci95": [
            57.904,
            58.296
          ],
          "worst": 59.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11078.1,
          "ci95": [
            11057.715477,
            11098.484523
          ],
          "worst": 11109.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 90,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.436347,
          "ci95": [
            1972.342914,
            1972.52978
          ],
          "worst": 1972.663364,
          "n": 10
        },
        "availability": {
          "mean": 0.999798,
          "ci95": [
            0.999797,
            0.999799
          ],
          "worst": 0.999794,
          "n": 10
        },
        "violation_minutes": {
          "mean": 58.1,
          "ci95": [
            57.904,
            58.296
          ],
          "worst": 59.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11078.1,
          "ci95": [
            11057.715477,
            11098.484523
          ],
          "worst": 11109.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 180,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1975.920777,
          "ci95": [
            1975.852501,
            1975.989052
          ],
          "worst": 1976.089272,
          "n": 10
        },
        "availability": {
          "mean": 0.999508,
          "ci95": [
            0.999502,
            0.999514
          ],
          "worst": 0.999486,
          "n": 10
        },
        "violation_minutes": {
          "mean": 143.4,
          "ci95": [
            140.170127,
            146.629873
          ],
          "worst": 149.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 197.2375,
          "ci95": [
            165.647543,
            228.827458
          ],
          "worst": 262.060194,
          "n": 10
        },
        "node_launches": {
          "mean": 11682.9,
          "ci95": [
            11668.034836,
            11697.765164
          ],
          "worst": 11706.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 180,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.24336,
          "ci95": [
            1976.144956,
            1976.341764
          ],
          "worst": 1976.473198,
          "n": 10
        },
        "availability": {
          "mean": 0.999511,
          "ci95": [
            0.999508,
            0.999514
          ],
          "worst": 0.999501,
          "n": 10
        },
        "violation_minutes": {
          "mean": 144.7,
          "ci95": [
            143.180385,
            146.219615
          ],
          "worst": 147.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11704.9,
          "ci95": [
            11686.213182,
            11723.586818
          ],
          "worst": 11737.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.3333,
        "leadTimeSeconds": 180,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.245271,
          "ci95": [
            1976.145494,
            1976.345047
          ],
          "worst": 1976.486761,
          "n": 10
        },
        "availability": {
          "mean": 0.999512,
          "ci95": [
            0.99951,
            0.999514
          ],
          "worst": 0.999501,
          "n": 10
        },
        "violation_minutes": {
          "mean": 144.6,
          "ci95": [
            142.891312,
            146.308688
          ],
          "worst": 147.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11704.9,
          "ci95": [
            11686.213182,
            11723.586818
          ],
          "worst": 11737.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 30,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.119767,
          "ci95": [
            1963.05833,
            1963.181204
          ],
          "worst": 1963.317606,
          "n": 10
        },
        "availability": {
          "mean": 0.999954,
          "ci95": [
            0.999951,
            0.999958
          ],
          "worst": 0.999945,
          "n": 10
        },
        "violation_minutes": {
          "mean": 24.7,
          "ci95": [
            23.391701,
            26.008299
          ],
          "worst": 27.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 296.225767,
          "ci95": [
            244.4168,
            348.034735
          ],
          "worst": 398.636442,
          "n": 10
        },
        "node_launches": {
          "mean": 10806.7,
          "ci95": [
            10777.868747,
            10835.531253
          ],
          "worst": 10873.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 30,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.719791,
          "ci95": [
            1963.624881,
            1963.814701
          ],
          "worst": 1963.95568,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10838.5,
          "ci95": [
            10806.11252,
            10870.88748
          ],
          "worst": 10903.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 30,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.719791,
          "ci95": [
            1963.624881,
            1963.814701
          ],
          "worst": 1963.95568,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 10838.5,
          "ci95": [
            10806.11252,
            10870.88748
          ],
          "worst": 10903.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 90,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.044315,
          "ci95": [
            1972.002011,
            1972.086618
          ],
          "worst": 1972.134564,
          "n": 10
        },
        "availability": {
          "mean": 0.999768,
          "ci95": [
            0.999759,
            0.999777
          ],
          "worst": 0.999738,
          "n": 10
        },
        "violation_minutes": {
          "mean": 69.3,
          "ci95": [
            66.669573,
            71.930427
          ],
          "worst": 76.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 305.185021,
          "ci95": [
            252.202182,
            358.16786
          ],
          "worst": 423.633908,
          "n": 10
        },
        "node_launches": {
          "mean": 11112.7,
          "ci95": [
            11085.999441,
            11139.400559
          ],
          "worst": 11177.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 90,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.720033,
          "ci95": [
            1972.597276,
            1972.84279
          ],
          "worst": 1972.983572,
          "n": 10
        },
        "availability": {
          "mean": 0.999797,
          "ci95": [
            0.999796,
            0.999799
          ],
          "worst": 0.999791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 59.0,
          "ci95": [
            58.49393,
            59.50607
          ],
          "worst": 60.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11145.8,
          "ci95": [
            11112.568767,
            11179.031233
          ],
          "worst": 11219.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 90,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1972.742789,
          "ci95": [
            1972.632024,
            1972.853555
          ],
          "worst": 1973.002498,
          "n": 10
        },
        "availability": {
          "mean": 0.999797,
          "ci95": [
            0.999796,
            0.999799
          ],
          "worst": 0.999791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 59.0,
          "ci95": [
            58.49393,
            59.50607
          ],
          "worst": 60.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11146.1,
          "ci95": [
            11112.838403,
            11179.361597
          ],
          "worst": 11219.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 180,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1975.887219,
          "ci95": [
            1975.803876,
            1975.970563
          ],
          "worst": 1976.057007,
          "n": 10
        },
        "availability": {
          "mean": 0.99947,
          "ci95": [
            0.999454,
            0.999485
          ],
          "worst": 0.999425,
          "n": 10
        },
        "violation_minutes": {
          "mean": 159.7,
          "ci95": [
            155.650914,
            163.749086
          ],
          "worst": 169.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 291.673136,
          "ci95": [
            245.393722,
            337.95255
          ],
          "worst": 387.940181,
          "n": 10
        },
        "node_launches": {
          "mean": 11737.2,
          "ci95": [
            11715.869292,
            11758.530708
          ],
          "worst": 11770.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 180,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.459602,
          "ci95": [
            1976.329996,
            1976.589209
          ],
          "worst": 1976.77074,
          "n": 10
        },
        "availability": {
          "mean": 0.999498,
          "ci95": [
            0.999491,
            0.999504
          ],
          "worst": 0.999478,
          "n": 10
        },
        "violation_minutes": {
          "mean": 152.0,
          "ci95": [
            149.662564,
            154.337436
          ],
          "worst": 159.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11767.0,
          "ci95": [
            11739.600474,
            11794.399526
          ],
          "worst": 11818.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 0.5,
        "leadTimeSeconds": 180,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1976.472053,
          "ci95": [
            1976.339748,
            1976.604358
          ],
          "worst": 1976.799625,
          "n": 10
        },
        "availability": {
          "mean": 0.99951,
          "ci95": [
            0.999507,
            0.999512
          ],
          "worst": 0.999503,
          "n": 10
        },
        "violation_minutes": {
          "mean": 148.8,
          "ci95": [
            147.259463,
            150.340537
          ],
          "worst": 153.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11767.2,
          "ci95": [
            11739.645439,
            11794.754561
          ],
          "worst": 11819.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 30,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1963.115946,
          "ci95": [
            1963.042362,
            1963.18953
          ],
          "worst": 1963.317606,
          "n": 10
        },
        "availability": {
          "mean": 0.999797,
          "ci95": [
            0.999767,
            0.999828
          ],
          "worst": 0.999738,
          "n": 10
        },
        "violation_minutes": {
          "mean": 31.2,
          "ci95": [
            29.138115,
            33.261885
          ],
          "worst": 35.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 577.350425,
          "ci95": [
            477.701095,
            676.999755
          ],
          "worst": 777.651803,
          "n": 10
        },
        "node_launches": {
          "mean": 10966.4,
          "ci95": [
            10911.29785,
            11021.50215
          ],
          "worst": 11100.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 30,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1964.586481,
          "ci95": [
            1964.411696,
            1964.761266
          ],
          "worst": 1964.924688,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11024.6,
          "ci95": [
            10960.5752,
            11088.6248
          ],
          "worst": 11165.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 30,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1964.586481,
          "ci95": [
            1964.411696,
            1964.761266
          ],
          "worst": 1964.924688,
          "n": 10
        },
        "availability": {
          "mean": 0.999966,
          "ci95": [
            0.999966,
            0.999966
          ],
          "worst": 0.999966,
          "n": 10
        },
        "violation_minutes": {
          "mean": 19.0,
          "ci95": [
            19.0,
            19.0
          ],
          "worst": 19.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.0,
          "ci95": [
            46.0,
            46.0
          ],
          "worst": 46.0,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11024.6,
          "ci95": [
            10960.5752,
            11088.6248
          ],
          "worst": 11165.0,
          "n": 10
        },
        "slo_failure_rate": 0.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 90,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1971.976019,
          "ci95": [
            1971.866135,
            1972.085903
          ],
          "worst": 1972.216577,
          "n": 10
        },
        "availability": {
          "mean": 0.999434,
          "ci95": [
            0.999366,
            0.999502
          ],
          "worst": 0.999272,
          "n": 10
        },
        "violation_minutes": {
          "mean": 83.9,
          "ci95": [
            79.753006,
            88.046994
          ],
          "worst": 92.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 611.521322,
          "ci95": [
            499.631734,
            723.410911
          ],
          "worst": 872.364373,
          "n": 10
        },
        "node_launches": {
          "mean": 11281.2,
          "ci95": [
            11224.502259,
            11337.897741
          ],
          "worst": 11413.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 90,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1973.673048,
          "ci95": [
            1973.411411,
            1973.934686
          ],
          "worst": 1974.519231,
          "n": 10
        },
        "availability": {
          "mean": 0.999797,
          "ci95": [
            0.999795,
            0.999798
          ],
          "worst": 0.999791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 59.6,
          "ci95": [
            58.933728,
            60.266272
          ],
          "worst": 62.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11332.0,
          "ci95": [
            11267.648822,
            11396.351178
          ],
          "worst": 11472.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 90,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1973.926367,
          "ci95": [
            1973.615733,
            1974.237001
          ],
          "worst": 1974.793161,
          "n": 10
        },
        "availability": {
          "mean": 0.999797,
          "ci95": [
            0.999795,
            0.999798
          ],
          "worst": 0.999791,
          "n": 10
        },
        "violation_minutes": {
          "mean": 59.6,
          "ci95": [
            58.933728,
            60.266272
          ],
          "worst": 62.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000001,
          "ci95": [
            46.000001,
            46.000001
          ],
          "worst": 46.000001,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11331.7,
          "ci95": [
            11267.739334,
            11395.660666
          ],
          "worst": 11471.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 180,
        "noticeSeconds": 0,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1975.8274,
          "ci95": [
            1975.780815,
            1975.873985
          ],
          "worst": 1975.974184,
          "n": 10
        },
        "availability": {
          "mean": 0.999005,
          "ci95": [
            0.99892,
            0.999089
          ],
          "worst": 0.99882,
          "n": 10
        },
        "violation_minutes": {
          "mean": 182.0,
          "ci95": [
            175.598667,
            188.401333
          ],
          "worst": 193.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000012
          ],
          "worst": 46.000012,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 559.187678,
          "ci95": [
            463.835443,
            654.539913
          ],
          "worst": 775.598083,
          "n": 10
        },
        "node_launches": {
          "mean": 11885.7,
          "ci95": [
            11837.570081,
            11933.829919
          ],
          "worst": 11976.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 180,
        "noticeSeconds": 30,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1977.336918,
          "ci95": [
            1977.089356,
            1977.58448
          ],
          "worst": 1977.922563,
          "n": 10
        },
        "availability": {
          "mean": 0.999354,
          "ci95": [
            0.999325,
            0.999383
          ],
          "worst": 0.999288,
          "n": 10
        },
        "violation_minutes": {
          "mean": 157.7,
          "ci95": [
            155.325423,
            160.074577
          ],
          "worst": 164.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11940.9,
          "ci95": [
            11888.560333,
            11993.239667
          ],
          "worst": 12070.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      },
      {
        "q": 1.0,
        "leadTimeSeconds": 180,
        "noticeSeconds": 120,
        "seeds": 10,
        "monthly_cost_usd": {
          "mean": 1977.490425,
          "ci95": [
            1977.247519,
            1977.733332
          ],
          "worst": 1977.977268,
          "n": 10
        },
        "availability": {
          "mean": 0.999507,
          "ci95": [
            0.999503,
            0.999511
          ],
          "worst": 0.999492,
          "n": 10
        },
        "violation_minutes": {
          "mean": 150.0,
          "ci95": [
            147.813528,
            152.186472
          ],
          "worst": 158.0,
          "n": 10
        },
        "p95_p95_ms": {
          "mean": 46.000011,
          "ci95": [
            46.000011,
            46.000011
          ],
          "worst": 46.000011,
          "n": 10
        },
        "lost_in_flight": {
          "mean": 0.0,
          "ci95": [
            0.0,
            0.0
          ],
          "worst": 0.0,
          "n": 10
        },
        "node_launches": {
          "mean": 11945.5,
          "ci95": [
            11892.485512,
            11998.514488
          ],
          "worst": 12065.0,
          "n": 10
        },
        "slo_failure_rate": 1.0
      }
    ]
  },
  "abrupt_loss_a4": [
    {
      "noticeSeconds": 0,
      "q": 0.1667,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.087529,
        "ci95": [
          1972.058058,
          1972.117
        ],
        "worst": 1972.150651,
        "n": 10
      },
      "availability": {
        "mean": 0.999796,
        "ci95": [
          0.999793,
          0.9998
        ],
        "worst": 0.99978,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.1,
        "ci95": [
          57.904,
          58.296
        ],
        "worst": 59.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 113.721743,
        "ci95": [
          94.672211,
          132.771274
        ],
        "worst": 156.772008,
        "n": 10
      },
      "node_launches": {
        "mean": 11008.7,
        "ci95": [
          10997.830096,
          11019.569904
        ],
        "worst": 11038.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 0,
      "q": 0.3333,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.037343,
        "ci95": [
          1971.988548,
          1972.086139
        ],
        "worst": 1972.139025,
        "n": 10
      },
      "availability": {
        "mean": 0.999795,
        "ci95": [
          0.999789,
          0.9998
        ],
        "worst": 0.99977,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.5,
        "ci95": [
          57.897656,
          59.102344
        ],
        "worst": 61.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 206.114582,
        "ci95": [
          170.203054,
          242.02611
        ],
        "worst": 285.613278,
        "n": 10
      },
      "node_launches": {
        "mean": 11059.4,
        "ci95": [
          11041.338671,
          11077.461329
        ],
        "worst": 11105.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 0,
      "q": 0.5,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.044315,
        "ci95": [
          1972.002011,
          1972.086618
        ],
        "worst": 1972.134564,
        "n": 10
      },
      "availability": {
        "mean": 0.999768,
        "ci95": [
          0.999759,
          0.999777
        ],
        "worst": 0.999738,
        "n": 10
      },
      "violation_minutes": {
        "mean": 69.3,
        "ci95": [
          66.669573,
          71.930427
        ],
        "worst": 76.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 305.185021,
        "ci95": [
          252.202182,
          358.16786
        ],
        "worst": 423.633908,
        "n": 10
      },
      "node_launches": {
        "mean": 11112.7,
        "ci95": [
          11085.999441,
          11139.400559
        ],
        "worst": 11177.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 0,
      "q": 1.0,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1971.976019,
        "ci95": [
          1971.866135,
          1972.085903
        ],
        "worst": 1972.216577,
        "n": 10
      },
      "availability": {
        "mean": 0.999434,
        "ci95": [
          0.999366,
          0.999502
        ],
        "worst": 0.999272,
        "n": 10
      },
      "violation_minutes": {
        "mean": 83.9,
        "ci95": [
          79.753006,
          88.046994
        ],
        "worst": 92.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 611.521322,
        "ci95": [
          499.631734,
          723.410911
        ],
        "worst": 872.364373,
        "n": 10
      },
      "node_launches": {
        "mean": 11281.2,
        "ci95": [
          11224.502259,
          11337.897741
        ],
        "worst": 11413.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 30,
      "q": 0.1667,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.316222,
        "ci95": [
          1972.2386,
          1972.393843
        ],
        "worst": 1972.520968,
        "n": 10
      },
      "availability": {
        "mean": 0.999799,
        "ci95": [
          0.999799,
          0.999799
        ],
        "worst": 0.999799,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.0,
        "ci95": [
          58.0,
          58.0
        ],
        "worst": 58.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11023.0,
        "ci95": [
          11009.045559,
          11036.954441
        ],
        "worst": 11051.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 30,
      "q": 0.3333,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.434874,
        "ci95": [
          1972.340929,
          1972.528818
        ],
        "worst": 1972.663364,
        "n": 10
      },
      "availability": {
        "mean": 0.999798,
        "ci95": [
          0.999797,
          0.999799
        ],
        "worst": 0.999794,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.1,
        "ci95": [
          57.904,
          58.296
        ],
        "worst": 59.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11078.1,
        "ci95": [
          11057.715477,
          11098.484523
        ],
        "worst": 11109.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 30,
      "q": 0.5,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.720033,
        "ci95": [
          1972.597276,
          1972.84279
        ],
        "worst": 1972.983572,
        "n": 10
      },
      "availability": {
        "mean": 0.999797,
        "ci95": [
          0.999796,
          0.999799
        ],
        "worst": 0.999791,
        "n": 10
      },
      "violation_minutes": {
        "mean": 59.0,
        "ci95": [
          58.49393,
          59.50607
        ],
        "worst": 60.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11145.8,
        "ci95": [
          11112.568767,
          11179.031233
        ],
        "worst": 11219.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 30,
      "q": 1.0,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1973.673048,
        "ci95": [
          1973.411411,
          1973.934686
        ],
        "worst": 1974.519231,
        "n": 10
      },
      "availability": {
        "mean": 0.999797,
        "ci95": [
          0.999795,
          0.999798
        ],
        "worst": 0.999791,
        "n": 10
      },
      "violation_minutes": {
        "mean": 59.6,
        "ci95": [
          58.933728,
          60.266272
        ],
        "worst": 62.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11332.0,
        "ci95": [
          11267.648822,
          11396.351178
        ],
        "worst": 11472.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 120,
      "q": 0.1667,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.31687,
        "ci95": [
          1972.239411,
          1972.39433
        ],
        "worst": 1972.520968,
        "n": 10
      },
      "availability": {
        "mean": 0.999799,
        "ci95": [
          0.999799,
          0.999799
        ],
        "worst": 0.999799,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.0,
        "ci95": [
          58.0,
          58.0
        ],
        "worst": 58.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11023.0,
        "ci95": [
          11009.045559,
          11036.954441
        ],
        "worst": 11051.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 120,
      "q": 0.3333,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.436347,
        "ci95": [
          1972.342914,
          1972.52978
        ],
        "worst": 1972.663364,
        "n": 10
      },
      "availability": {
        "mean": 0.999798,
        "ci95": [
          0.999797,
          0.999799
        ],
        "worst": 0.999794,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.1,
        "ci95": [
          57.904,
          58.296
        ],
        "worst": 59.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11078.1,
        "ci95": [
          11057.715477,
          11098.484523
        ],
        "worst": 11109.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 120,
      "q": 0.5,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1972.742789,
        "ci95": [
          1972.632024,
          1972.853555
        ],
        "worst": 1973.002498,
        "n": 10
      },
      "availability": {
        "mean": 0.999797,
        "ci95": [
          0.999796,
          0.999799
        ],
        "worst": 0.999791,
        "n": 10
      },
      "violation_minutes": {
        "mean": 59.0,
        "ci95": [
          58.49393,
          59.50607
        ],
        "worst": 60.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11146.1,
        "ci95": [
          11112.838403,
          11179.361597
        ],
        "worst": 11219.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    },
    {
      "noticeSeconds": 120,
      "q": 1.0,
      "seeds": 10,
      "monthly_cost_usd": {
        "mean": 1973.926367,
        "ci95": [
          1973.615733,
          1974.237001
        ],
        "worst": 1974.793161,
        "n": 10
      },
      "availability": {
        "mean": 0.999797,
        "ci95": [
          0.999795,
          0.999798
        ],
        "worst": 0.999791,
        "n": 10
      },
      "violation_minutes": {
        "mean": 59.6,
        "ci95": [
          58.933728,
          60.266272
        ],
        "worst": 62.0,
        "n": 10
      },
      "p95_p95_ms": {
        "mean": 46.000001,
        "ci95": [
          46.000001,
          46.000001
        ],
        "worst": 46.000001,
        "n": 10
      },
      "lost_in_flight": {
        "mean": 0.0,
        "ci95": [
          0.0,
          0.0
        ],
        "worst": 0.0,
        "n": 10
      },
      "node_launches": {
        "mean": 11331.7,
        "ci95": [
          11267.739334,
          11395.660666
        ],
        "worst": 11471.0,
        "n": 10
      },
      "slo_failure_rate": 1.0
    }
  ],
  "availability_a3": [
    {
      "case": "independent q=1/6 (primary)",
      "availability": {
        "mean": 0.999782,
        "ci95": [
          0.999776,
          0.999788
        ],
        "worst": 0.999757,
        "n": 20
      },
      "violation_minutes": {
        "mean": 59.8,
        "ci95": [
          59.013425,
          60.586575
        ],
        "worst": 63.0,
        "n": 20
      }
    },
    {
      "case": "correlated q=1/6 (primary)",
      "availability": {
        "mean": 0.999798,
        "ci95": [
          0.999798,
          0.999799
        ],
        "worst": 0.999793,
        "n": 20
      },
      "violation_minutes": {
        "mean": 57.9,
        "ci95": [
          57.765104,
          58.034896
        ],
        "worst": 58.0,
        "n": 20
      }
    },
    {
      "case": "correlated q=0.1667 (sensitivity)",
      "availability": {
        "mean": 0.999799,
        "ci95": [
          0.999799,
          0.999799
        ],
        "worst": 0.999799,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.0,
        "ci95": [
          58.0,
          58.0
        ],
        "worst": 58.0,
        "n": 10
      }
    },
    {
      "case": "correlated q=0.3333 (sensitivity)",
      "availability": {
        "mean": 0.999798,
        "ci95": [
          0.999797,
          0.999799
        ],
        "worst": 0.999794,
        "n": 10
      },
      "violation_minutes": {
        "mean": 58.1,
        "ci95": [
          57.904,
          58.296
        ],
        "worst": 59.0,
        "n": 10
      }
    },
    {
      "case": "correlated q=0.5 (sensitivity)",
      "availability": {
        "mean": 0.999797,
        "ci95": [
          0.999796,
          0.999799
        ],
        "worst": 0.999791,
        "n": 10
      },
      "violation_minutes": {
        "mean": 59.0,
        "ci95": [
          58.49393,
          59.50607
        ],
        "worst": 60.0,
        "n": 10
      }
    }
  ],
  "volatile": [
    {
      "policy": "p2",
      "discount": 0.5,
      "metric": "monthly_cost_usd",
      "reference_mean": 1834.1780376596012,
      "mean": 1833.553051200489,
      "delta": {
        "mean": -0.624986,
        "ci95": [
          -0.626433,
          -0.623389
        ],
        "worst": -0.630146,
        "n": 20
      }
    },
    {
      "policy": "p2",
      "discount": 0.65,
      "metric": "monthly_cost_usd",
      "reference_mean": 1534.0929226510814,
      "mean": 1533.6554321365513,
      "delta": {
        "mean": -0.437491,
        "ci95": [
          -0.438503,
          -0.436372
        ],
        "worst": -0.441102,
        "n": 20
      }
    },
    {
      "policy": "p2",
      "discount": 0.8,
      "metric": "monthly_cost_usd",
      "reference_mean": 1234.0078076564846,
      "mean": 1233.757813071345,
      "delta": {
        "mean": -0.249995,
        "ci95": [
          -0.250573,
          -0.249356
        ],
        "worst": -0.252058,
        "n": 20
      }
    },
    {
      "policy": "p3",
      "discount": 0.5,
      "metric": "monthly_cost_usd",
      "reference_mean": 2432.4026509396244,
      "mean": 2432.366476526681,
      "delta": {
        "mean": -0.036174,
        "ci95": [
          -0.062842,
          -0.010589
        ],
        "worst": -0.145083,
        "n": 20
      }
    },
    {
      "policy": "p3",
      "discount": 0.65,
      "metric": "monthly_cost_usd",
      "reference_mean": 1969.671501360785,
      "mean": 1969.6461793082963,
      "delta": {
        "mean": -0.025322,
        "ci95": [
          -0.043989,
          -0.007412
        ],
        "worst": -0.101558,
        "n": 20
      }
    },
    {
      "policy": "p3",
      "discount": 0.8,
      "metric": "monthly_cost_usd",
      "reference_mean": 1506.940351872911,
      "mean": 1506.9258820879334,
      "delta": {
        "mean": -0.01447,
        "ci95": [
          -0.025137,
          -0.004236
        ],
        "worst": -0.058033,
        "n": 20
      }
    }
  ],
  "ablation": {
    "monthly_cost_usd": [
      {
        "variant": "no-diversity",
        "discount": 0.5,
        "metric": "monthly_cost_usd",
        "reference_mean": 2436.5144885936043,
        "mean": 2404.827396620848,
        "delta": {
          "mean": -31.687092,
          "ci95": [
            -31.765747,
            -31.617877
          ],
          "worst": -32.055111,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.65,
        "metric": "monthly_cost_usd",
        "reference_mean": 1972.33357253342,
        "mean": 1949.652977225968,
        "delta": {
          "mean": -22.680595,
          "ci95": [
            -22.748269,
            -22.621442
          ],
          "worst": -22.989142,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.8,
        "metric": "monthly_cost_usd",
        "reference_mean": 1508.1526565643412,
        "mean": 1494.4785579217776,
        "delta": {
          "mean": -13.674099,
          "ci95": [
            -13.731311,
            -13.623331
          ],
          "worst": -13.946605,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.5,
        "metric": "monthly_cost_usd",
        "reference_mean": 2436.5144885936043,
        "mean": 2259.556495397008,
        "delta": {
          "mean": -176.957993,
          "ci95": [
            -177.090792,
            -176.824607
          ],
          "worst": -177.406673,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.65,
        "metric": "monthly_cost_usd",
        "reference_mean": 1972.33357253342,
        "mean": 1830.5308922914799,
        "delta": {
          "mean": -141.80268,
          "ci95": [
            -141.911762,
            -141.694528
          ],
          "worst": -142.209182,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.8,
        "metric": "monthly_cost_usd",
        "reference_mean": 1508.1526565643412,
        "mean": 1401.5052892767978,
        "delta": {
          "mean": -106.647367,
          "ci95": [
            -106.733049,
            -106.562741
          ],
          "worst": -107.011691,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.5,
        "metric": "monthly_cost_usd",
        "reference_mean": 2436.5144885936043,
        "mean": 2329.72882687112,
        "delta": {
          "mean": -106.785662,
          "ci95": [
            -106.872611,
            -106.704121
          ],
          "worst": -107.122543,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.65,
        "metric": "monthly_cost_usd",
        "reference_mean": 1972.33357253342,
        "mean": 1820.4517417280472,
        "delta": {
          "mean": -151.881831,
          "ci95": [
            -151.952978,
            -151.815119
          ],
          "worst": -152.171925,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.8,
        "metric": "monthly_cost_usd",
        "reference_mean": 1508.1526565643412,
        "mean": 1311.17465668463,
        "delta": {
          "mean": -196.978,
          "ci95": [
            -197.034959,
            -196.925097
          ],
          "worst": -197.221306,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.5,
        "metric": "monthly_cost_usd",
        "reference_mean": 2436.5144885936043,
        "mean": 2417.1394774839546,
        "delta": {
          "mean": -19.375011,
          "ci95": [
            -19.438956,
            -19.315214
          ],
          "worst": -19.686117,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.65,
        "metric": "monthly_cost_usd",
        "reference_mean": 1972.33357253342,
        "mean": 1956.5255442005655,
        "delta": {
          "mean": -15.808028,
          "ci95": [
            -15.861096,
            -15.7579
          ],
          "worst": -16.035982,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.8,
        "metric": "monthly_cost_usd",
        "reference_mean": 1508.1526565643412,
        "mean": 1495.9116110083933,
        "delta": {
          "mean": -12.241046,
          "ci95": [
            -12.286263,
            -12.197235
          ],
          "worst": -12.469662,
          "n": 20
        }
      }
    ],
    "availability": [
      {
        "variant": "no-diversity",
        "discount": 0.5,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9997593031650183,
        "delta": {
          "mean": -3.9e-05,
          "ci95": [
            -4e-05,
            -3.8e-05
          ],
          "worst": -4.1e-05,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.65,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9997593031650183,
        "delta": {
          "mean": -3.9e-05,
          "ci95": [
            -4e-05,
            -3.8e-05
          ],
          "worst": -4.1e-05,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.8,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9997593031650183,
        "delta": {
          "mean": -3.9e-05,
          "ci95": [
            -4e-05,
            -3.8e-05
          ],
          "worst": -4.1e-05,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.5,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9994834999371663,
        "delta": {
          "mean": -0.000315,
          "ci95": [
            -0.000316,
            -0.000313
          ],
          "worst": -0.000321,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.65,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9994834999371663,
        "delta": {
          "mean": -0.000315,
          "ci95": [
            -0.000316,
            -0.000313
          ],
          "worst": -0.000321,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.8,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9994834999371663,
        "delta": {
          "mean": -0.000315,
          "ci95": [
            -0.000316,
            -0.000313
          ],
          "worst": -0.000321,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.5,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998243297105797,
        "delta": {
          "mean": 2.6e-05,
          "ci95": [
            2.6e-05,
            2.7e-05
          ],
          "worst": 2.5e-05,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.65,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998243297105797,
        "delta": {
          "mean": 2.6e-05,
          "ci95": [
            2.6e-05,
            2.7e-05
          ],
          "worst": 2.5e-05,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.8,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998243297105797,
        "delta": {
          "mean": 2.6e-05,
          "ci95": [
            2.6e-05,
            2.7e-05
          ],
          "worst": 2.5e-05,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.5,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998123312248994,
        "delta": {
          "mean": 1.4e-05,
          "ci95": [
            1.3e-05,
            1.5e-05
          ],
          "worst": 1.1e-05,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.65,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998123312248994,
        "delta": {
          "mean": 1.4e-05,
          "ci95": [
            1.3e-05,
            1.5e-05
          ],
          "worst": 1.1e-05,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.8,
        "metric": "availability",
        "reference_mean": 0.9997984004557827,
        "mean": 0.9998123312248994,
        "delta": {
          "mean": 1.4e-05,
          "ci95": [
            1.3e-05,
            1.5e-05
          ],
          "worst": 1.1e-05,
          "n": 20
        }
      }
    ],
    "violation_minutes": [
      {
        "variant": "no-diversity",
        "discount": 0.5,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 57.05,
        "delta": {
          "mean": -0.85,
          "ci95": [
            -1.0,
            -0.7
          ],
          "worst": -1.0,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.65,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 57.05,
        "delta": {
          "mean": -0.85,
          "ci95": [
            -1.0,
            -0.7
          ],
          "worst": -1.0,
          "n": 20
        }
      },
      {
        "variant": "no-diversity",
        "discount": 0.8,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 57.05,
        "delta": {
          "mean": -0.85,
          "ci95": [
            -1.0,
            -0.7
          ],
          "worst": -1.0,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.5,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 152.2,
        "delta": {
          "mean": 94.3,
          "ci95": [
            93.0,
            95.35
          ],
          "worst": 87.0,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.65,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 152.2,
        "delta": {
          "mean": 94.3,
          "ci95": [
            93.0,
            95.35
          ],
          "worst": 87.0,
          "n": 20
        }
      },
      {
        "variant": "no-drain-headroom",
        "discount": 0.8,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 152.2,
        "delta": {
          "mean": 94.3,
          "ci95": [
            93.0,
            95.35
          ],
          "worst": 87.0,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.5,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 60.05,
        "delta": {
          "mean": 2.15,
          "ci95": [
            2.0,
            2.3
          ],
          "worst": 2.0,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.65,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 60.05,
        "delta": {
          "mean": 2.15,
          "ci95": [
            2.0,
            2.3
          ],
          "worst": 2.0,
          "n": 20
        }
      },
      {
        "variant": "no-floor",
        "discount": 0.8,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 60.05,
        "delta": {
          "mean": 2.15,
          "ci95": [
            2.0,
            2.3
          ],
          "worst": 2.0,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.5,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 54.1,
        "delta": {
          "mean": -3.8,
          "ci95": [
            -3.95,
            -3.6
          ],
          "worst": -4.0,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.65,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 54.1,
        "delta": {
          "mean": -3.8,
          "ci95": [
            -3.95,
            -3.6
          ],
          "worst": -4.0,
          "n": 20
        }
      },
      {
        "variant": "no-lead-shift",
        "discount": 0.8,
        "metric": "violation_minutes",
        "reference_mean": 57.9,
        "mean": 54.1,
        "delta": {
          "mean": -3.8,
          "ci95": [
            -3.95,
            -3.6
          ],
          "worst": -4.0,
          "n": 20
        }
      }
    ]
  },
  "reclaim_response": [
    {
      "interruption": "correlated",
      "policy": "p2",
      "seeds": 20,
      "interruptions": 30.4,
      "events": 13.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 77.33735039470335,
      "reschedule_max_s": 177.0,
      "recovery_mean_s": 182.823912851854,
      "recovery_p95_s": 219.3,
      "recovery_max_s": 255.0,
      "lost_in_flight": 0.0
    },
    {
      "interruption": "correlated",
      "policy": "p3",
      "seeds": 20,
      "interruptions": 66.55,
      "events": 13.75,
      "unrecovered": 0.0,
      "reschedule_mean_s": 84.47550611153552,
      "reschedule_max_s": 168.0,
      "recovery_mean_s": 120.22462978198271,
      "recovery_p95_s": 173.99999999999997,
      "recovery_max_s": 204.0,
      "lost_in_flight": 0.0
    },
    {
      "interruption": "independent",
      "policy": "p2",
      "seeds": 20,
      "interruptions": 242.0,
      "events": 241.3,
      "unrecovered": 0.0,
      "reschedule_mean_s": 68.06115052063993,
      "reschedule_max_s": 201.0,
      "recovery_mean_s": 165.7243412583853,
      "recovery_p95_s": 180.0,
      "recovery_max_s": 354.0,
      "lost_in_flight": 0.0
    },
    {
      "interruption": "independent",
      "policy": "p3",
      "seeds": 20,
      "interruptions": 744.3,
      "events": 737.2,
      "unrecovered": 0.0,
      "reschedule_mean_s": 61.4312488153177,
      "reschedule_max_s": 228.0,
      "recovery_mean_s": 78.62147527335111,
      "recovery_p95_s": 120.0,
      "recovery_max_s": 276.0,
      "lost_in_flight": 0.0
    },
    {
      "interruption": "peak",
      "policy": "p2",
      "seeds": 20,
      "interruptions": 4.75,
      "events": 1.45,
      "unrecovered": 0.0,
      "reschedule_mean_s": 70.23529411764706,
      "reschedule_max_s": 81.17647058823529,
      "recovery_mean_s": 181.76470588235293,
      "recovery_p95_s": 189.7058823529412,
      "recovery_max_s": 190.58823529411765,
      "lost_in_flight": 0.0
    },
    {
      "interruption": "peak",
      "policy": "p3",
      "seeds": 20,
      "interruptions": 11.5,
      "events": 1.35,
      "unrecovered": 0.0,
      "reschedule_mean_s": 75.88235294117646,
      "reschedule_max_s": 84.70588235294117,
      "recovery_mean_s": 125.29411764705883,
      "recovery_p95_s": 133.23529411764707,
      "recovery_max_s": 134.11764705882354,
      "lost_in_flight": 0.0
    }
  ],
  "reclaim_response_sensitivity": [
    {
      "policy": "p3",
      "noticeSeconds": 0,
      "q": 0.1667,
      "seeds": 10,
      "interruptions": 62.3,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 75.46435623200327,
      "reschedule_max_s": 126.0,
      "recovery_mean_s": 111.0012605042017,
      "recovery_p95_s": 145.79999999999995,
      "recovery_max_s": 180.0,
      "lost_in_flight": 113.72174254491063
    },
    {
      "policy": "p3",
      "noticeSeconds": 0,
      "q": 0.3333,
      "seeds": 10,
      "interruptions": 113.0,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 85.73389404712934,
      "reschedule_max_s": 162.0,
      "recovery_mean_s": 122.98367367926191,
      "recovery_p95_s": 167.39999999999995,
      "recovery_max_s": 210.0,
      "lost_in_flight": 206.1145815723533
    },
    {
      "policy": "p3",
      "noticeSeconds": 0,
      "q": 0.5,
      "seeds": 10,
      "interruptions": 167.1,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 87.40956837280366,
      "reschedule_max_s": 132.0,
      "recovery_mean_s": 124.65934800493623,
      "recovery_p95_s": 149.39999999999995,
      "recovery_max_s": 192.0,
      "lost_in_flight": 305.18502091228106
    },
    {
      "policy": "p3",
      "noticeSeconds": 0,
      "q": 1.0,
      "seeds": 10,
      "interruptions": 344.0,
      "events": 13.0,
      "unrecovered": 0.0,
      "reschedule_mean_s": 102.08087206910736,
      "reschedule_max_s": 192.0,
      "recovery_mean_s": 134.9236013986014,
      "recovery_p95_s": 183.89999999999995,
      "recovery_max_s": 216.0,
      "lost_in_flight": 611.5213222532351
    },
    {
      "policy": "p3",
      "noticeSeconds": 30,
      "q": 0.1667,
      "seeds": 10,
      "interruptions": 62.3,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 82.57718017276841,
      "reschedule_max_s": 150.0,
      "recovery_mean_s": 120.90944643591702,
      "recovery_p95_s": 164.09999999999997,
      "recovery_max_s": 186.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 30,
      "q": 0.3333,
      "seeds": 10,
      "interruptions": 112.8,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 86.06617940882646,
      "reschedule_max_s": 186.0,
      "recovery_mean_s": 129.20842392901216,
      "recovery_p95_s": 176.7,
      "recovery_max_s": 204.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 30,
      "q": 0.5,
      "seeds": 10,
      "interruptions": 167.3,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 82.23284950343773,
      "reschedule_max_s": 180.0,
      "recovery_mean_s": 133.27838485044367,
      "recovery_p95_s": 187.49999999999997,
      "recovery_max_s": 240.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 30,
      "q": 1.0,
      "seeds": 10,
      "interruptions": 325.4,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 73.21106540518305,
      "reschedule_max_s": 156.0,
      "recovery_mean_s": 128.92761797026503,
      "recovery_p95_s": 166.19999999999996,
      "recovery_max_s": 192.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 120,
      "q": 0.1667,
      "seeds": 10,
      "interruptions": 62.3,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 82.57718017276842,
      "reschedule_max_s": 150.0,
      "recovery_mean_s": 120.90944643591703,
      "recovery_p95_s": 164.09999999999997,
      "recovery_max_s": 186.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 120,
      "q": 0.3333,
      "seeds": 10,
      "interruptions": 112.8,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 86.06617940882647,
      "reschedule_max_s": 186.0,
      "recovery_mean_s": 129.20842392901218,
      "recovery_p95_s": 176.7,
      "recovery_max_s": 204.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 120,
      "q": 0.5,
      "seeds": 10,
      "interruptions": 167.3,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 85.10364782276547,
      "reschedule_max_s": 216.0,
      "recovery_mean_s": 137.75632602691425,
      "recovery_p95_s": 216.0,
      "recovery_max_s": 282.0,
      "lost_in_flight": 0.0
    },
    {
      "policy": "p3",
      "noticeSeconds": 120,
      "q": 1.0,
      "seeds": 10,
      "interruptions": 325.4,
      "events": 12.7,
      "unrecovered": 0.0,
      "reschedule_mean_s": 83.78630340247989,
      "reschedule_max_s": 204.0,
      "recovery_mean_s": 141.14991479109128,
      "recovery_p95_s": 213.6,
      "recovery_max_s": 246.0,
      "lost_in_flight": 0.0
    }
  ],
  "failures": [
    {
      "slice": "ablation",
      "policy": "p3",
      "interruption": "correlated",
      "runs": 240,
      "failed": 240,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 240
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 75.79,
        "forecast_miss": 4.79,
        "floor_exhausted": 0.28
      }
    },
    {
      "slice": "headroom",
      "policy": "p1",
      "interruption": "correlated",
      "runs": 450,
      "failed": 450,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 300,
        "under_provisioned": 150
      },
      "mean_violation_minutes_by_cause": {
        "under_provisioned": 1554.67,
        "startup_delay": 1042.33,
        "forecast_miss": 841.67,
        "high_utilisation": 85.33
      }
    },
    {
      "slice": "headroom",
      "policy": "p3",
      "interruption": "correlated",
      "runs": 450,
      "failed": 300,
      "failure_rate": 0.6667,
      "dominant_cause_counts": {
        "startup_delay": 300
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 106.27,
        "forecast_miss": 11.06,
        "floor_exhausted": 0.28
      }
    },
    {
      "slice": "primary",
      "policy": "p0",
      "interruption": "correlated",
      "runs": 100,
      "failed": 0,
      "failure_rate": 0.0,
      "dominant_cause_counts": {},
      "mean_violation_minutes_by_cause": {}
    },
    {
      "slice": "primary",
      "policy": "p0",
      "interruption": "independent",
      "runs": 100,
      "failed": 0,
      "failure_rate": 0.0,
      "dominant_cause_counts": {},
      "mean_violation_minutes_by_cause": {}
    },
    {
      "slice": "primary",
      "policy": "p0",
      "interruption": "peak",
      "runs": 100,
      "failed": 0,
      "failure_rate": 0.0,
      "dominant_cause_counts": {},
      "mean_violation_minutes_by_cause": {}
    },
    {
      "slice": "primary",
      "policy": "p1",
      "interruption": "correlated",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 1186.0,
        "forecast_miss": 24.0,
        "under_provisioned": 10.0,
        "high_utilisation": 4.0
      }
    },
    {
      "slice": "primary",
      "policy": "p1",
      "interruption": "independent",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 1186.0,
        "forecast_miss": 24.0,
        "under_provisioned": 10.0,
        "high_utilisation": 4.0
      }
    },
    {
      "slice": "primary",
      "policy": "p1",
      "interruption": "peak",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 1186.0,
        "forecast_miss": 24.0,
        "under_provisioned": 10.0,
        "high_utilisation": 4.0
      }
    },
    {
      "slice": "primary",
      "policy": "p2",
      "interruption": "correlated",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 296.45,
        "floor_exhausted": 2.35
      }
    },
    {
      "slice": "primary",
      "policy": "p2",
      "interruption": "independent",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 288.7,
        "floor_exhausted": 12.5
      }
    },
    {
      "slice": "primary",
      "policy": "p2",
      "interruption": "peak",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 297.0
      }
    },
    {
      "slice": "primary",
      "policy": "p3",
      "interruption": "correlated",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 57.75,
        "floor_exhausted": 0.15
      }
    },
    {
      "slice": "primary",
      "policy": "p3",
      "interruption": "independent",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 54.25,
        "floor_exhausted": 5.5,
        "forecast_miss": 0.05
      }
    },
    {
      "slice": "primary",
      "policy": "p3",
      "interruption": "peak",
      "runs": 100,
      "failed": 100,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 100
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 58.0
      }
    },
    {
      "slice": "sensitivity",
      "policy": "p3",
      "interruption": "correlated",
      "runs": 360,
      "failed": 240,
      "failure_rate": 0.6667,
      "dominant_cause_counts": {
        "startup_delay": 240
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 68.96,
        "floor_exhausted": 4.35,
        "forecast_miss": 3.84,
        "under_provisioned": 0.66
      }
    },
    {
      "slice": "volatile",
      "policy": "p2",
      "interruption": "independent",
      "runs": 60,
      "failed": 60,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 60
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 288.7,
        "floor_exhausted": 12.5
      }
    },
    {
      "slice": "volatile",
      "policy": "p3",
      "interruption": "independent",
      "runs": 60,
      "failed": 60,
      "failure_rate": 1.0,
      "dominant_cause_counts": {
        "startup_delay": 60
      },
      "mean_violation_minutes_by_cause": {
        "startup_delay": 54.25,
        "floor_exhausted": 5.5,
        "forecast_miss": 0.05
      }
    }
  ],
  "verdicts": [
    {
      "id": "H1",
      "claim": ">= 30 % cheaper than P1 at a 65 % discount, discrete packing (CI lower bound >= 30 % in every scenario)",
      "verdict": "FAIL",
      "evidence": {
        "correlated": "26.05 % [26.05, 26.05]",
        "independent": "26.15 % [26.14, 26.16]",
        "peak": "26.05 % [26.05, 26.05]"
      }
    },
    {
      "id": "H2",
      "claim": "30 % is NOT reached at 65 % but IS reached at a deeper discount (predicted >= 75 %)",
      "verdict": "PASS",
      "evidence": {
        "correlated": "mean reaches 30 % at 68.4 %",
        "independent": "mean reaches 30 % at 68.3 %",
        "peak": "mean reaches 30 % at 68.4 %"
      }
    },
    {
      "id": "A2",
      "claim": ">= 30 % saving at some discount in 61-80 %, with the whole CI above 30 %",
      "verdict": "PASS",
      "evidence": {
        "correlated": "CI lower bound reaches 30 % at 68.4 %",
        "independent": "CI lower bound reaches 30 % at 68.3 %",
        "peak": "CI lower bound reaches 30 % at 68.4 %"
      }
    },
    {
      "id": "H3 / A3",
      "claim": "P3 availability >= 99.9 % and <= 43.2 violation min under I1 and I2 at q <= 1/2",
      "verdict": "FAIL",
      "evidence": {
        "independent q=1/6 (primary)": "99.978 % (worst seed 99.976 %), 60 violation min (worst 63)",
        "correlated q=1/6 (primary)": "99.980 % (worst seed 99.979 %), 58 violation min (worst 58)",
        "correlated q=0.1667 (sensitivity)": "99.980 % (worst seed 99.980 %), 58 violation min (worst 58)",
        "correlated q=0.3333 (sensitivity)": "99.980 % (worst seed 99.979 %), 58 violation min (worst 59)",
        "correlated q=0.5 (sensitivity)": "99.980 % (worst seed 99.979 %), 59 violation min (worst 60)"
      },
      "note": "5 of 5 case(s) miss a target on the mean, 5 on the worst seed"
    },
    {
      "id": "H4 / A4 (simulated)",
      "claim": "in-flight loss > 0 with 0 s notice; zero with >= 30 s notice",
      "verdict": "PASS",
      "evidence": {
        "notice 0 s, q=0.1667": "113.7 req",
        "notice 0 s, q=0.3333": "206.1 req",
        "notice 0 s, q=0.5": "305.2 req",
        "notice 0 s, q=1": "611.5 req",
        "notice 30 s, q=0.1667": "0.0 req",
        "notice 30 s, q=0.3333": "0.0 req",
        "notice 30 s, q=0.5": "0.0 req",
        "notice 30 s, q=1": "0.0 req",
        "notice 120 s, q=0.1667": "0.0 req",
        "notice 120 s, q=0.3333": "0.0 req",
        "notice 120 s, q=0.5": "0.0 req",
        "notice 120 s, q=1": "0.0 req"
      }
    }
  ],
  "exemplar": {
    "p90_coverage": 0.7966619597675872,
    "p90_mape": 0.17115878243632768,
    "slack_negative_fraction": 0.017314814814814814,
    "ticks": 43200
  }
}
```

