# Observability and Evaluation Methodology

This document defines every number the evaluation reports, where it comes from in
each testbed tier, and how the M5 matrix turns raw runs into verdicts. It is the
implementation-level companion to the pre-registered
[experiment protocol](03-experiment-protocol.md): where the protocol says *what*
will be measured, this says *exactly how*, with the code that does it.

---

## 1. Metric definitions

The same definition is used in the simulator (T1) and in the cluster (T3), so the
tiers can be compared number for number.

### 1.1 Headline metrics

| Metric | Definition | T1 simulator | T3 cluster |
|---|---|---|---|
| **Monthly cost** | Σ node-seconds × node price, normalised to a 730-hour month (`cost × 730 / horizon_hours`). Billing runs from **launch** to termination, so idle, booting and draining nodes are paid for. | `CostLedger` (`simulate/ledger.py`); `monthly_cost_usd` in matrix rows | OpenCost `/assets` Node rows, cross-checked by `scripts/opencost_crosscheck.py` |
| **Availability** | `1 − failed / total` requests. A failure is a non-2xx/3xx, a timeout or a connection reset; requests lost in flight count as failures. | analytic: served fraction per tick + Little's-law in-flight loss | load generator, or Prometheus `error_rate / request_rate` |
| **SLO-violation minutes** | Minutes in which the 1-minute p95 exceeds **150 ms** *or* per-minute availability falls below **99.9 %**. | engine tick loop | `metrics.prometheus.violation_minutes` (same rule) |
| **p95 latency** | 95th percentile of response time in a 1-minute window. Reported as the mean over minutes and as the p95 *of* those minute values (`p95_p95_ms`, the tail of the tail). | Erlang-C + Allen-Cunneen (`simulate/queueing.py`) | Prometheus `histogram_quantile(0.95, …)` |
| **Lost in-flight requests** | Requests open on a pod when it died without completing. | `lost_in_flight` (Little's law at each abrupt kill) | `scripts/abrupt_loss_test.py` (pinned load, §4) |
| **Recovery time** | Abrupt loss → capacity back to ≥ 99 % of its pre-loss value, in seconds. | `recovery_seconds` → `recovery_mean_s`, `recovery_max_s` | event log |
| **Churn** | Node launches (and drains) per run. | `node_launches`, `node_drains` | controller decision log |
| **Error budget** | `(1 − 0.999) × horizon` = **43.2 min** for 30 days. A run whose violation minutes exceed it fails, even if mean availability is ≥ 99.9 %. | `analysis.failures.error_budget_minutes` | same |

### 1.2 Diagnostic metrics

| Metric | Definition | Where |
|---|---|---|
| **Survival slack** | Eq. (1) of the proposal on *ready* capacity: `C_od + (1 − q) C_s − D (1 + h)`, with the policy's assumed `q` and `h`. Negative ⇒ a simultaneous loss of `q` of spot would leave less than the reserved headroom. | per-tick time series, figure (e) |
| **Forecast P90 coverage** | Fraction of minutes with actual demand ≤ the P90 issued **one lead time earlier** (target 90 %). | figure (f); `exemplar` in `report/summary.json` |
| **Forecast MAPE** | Mean `|P90 − actual| / actual` for the same pairs. | as above |
| **Violation episodes** | Number of contiguous runs of violating ticks, and the longest one. | `violation_episodes`, `longest_violation_seconds` |
| **Pending capacity** | vCPU launched but not yet ready (inside the node lead time). | per-tick time series, figure (c) |

### 1.2.1 Reclaim response (Proposal Table 7)

The simulator tracks every reclaim from its notice (`ReclaimEvent` in
`simulate/engine.py`). Notices that arrive in the same tick are merged into one
*event*. Before this change only 0-second-notice reclaims were timed, so
`recovery_count` was 0 for every run with a notice.

| Metric | Definition | Where |
|---|---|---|
| **Time to reschedule** | Time from the notice until the capacity *committed* outside the reclaimed nodes is back to its pre-notice level. Committed means ready or booting, and not draining. This is when the replacement has been ordered. | `reschedule_mean_s`, `reschedule_max_s` |
| **Recovery time** | Time from the notice until the *ready* capacity outside the reclaimed nodes is back to 99 % of its pre-notice level, or of the current plan if demand has fallen since. | `recovery_mean_s`, `recovery_p95_s`, `recovery_max_s`, `recovery_count` |
| **Unrecovered reclaims** | Events still open when the run ends. | `unrecovered_reclaims` |
| **Incremental cost per interruption** | (monthly cost under the interruption model − monthly cost of the *same policy and seed* with no interruptions) ÷ notices, and ÷ events. | `reclaim-cost` slice of `experiments/configs/optimised.yaml` |

Both times are quantised to the 60 s tick. The report shows them in the
"Reclaim response" section of `report/summary.md` and
`report/optimised/summary.md`.

### 1.3 Cluster queries (Prometheus)

The named queries live in `spothedge.metrics.prometheus.QUERIES`; `{selector}`
is a label selector such as `app="checkout"`.

| Name | PromQL | Unit |
|---|---|---|
| `request_rate` | `sum(rate(http_requests_total{selector}[1m]))` | req/s |
| `error_rate` | `sum(rate(http_requests_total{selector,status!~"2..\|3.."}[1m]))` | req/s |
| `p95_latency_s` | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{selector}[1m])))` | s |
| `cpu_usage_cores` | `sum(rate(container_cpu_usage_seconds_total{selector,container!=""}[1m]))` | cores |
| `allocatable_cores_by_pool` | `sum by (label_spothedge_io_pool) (kube_node_status_allocatable{resource="cpu"} * on (node) group_left(label_spothedge_io_pool) kube_node_labels)` | cores |

The parser accepts `vector`, `matrix` and `scalar` results, maps `NaN`/`±Inf`
correctly, and raises on an error response so a broken query is never read as
"no data".

### 1.4 Cost cross-check (OpenCost)

OpenCost exposes two views, and only one matches our ledger:

| Endpoint | Attributes cost to | Includes idle capacity | Used for |
|---|---|---|---|
| `/allocation` | workloads (pods) | only as a synthetic `__idle__` row | efficiency (`cpuCoreUsageAverage / cpuCoreRequestAverage`) |
| `/assets` | **nodes** | yes | **the ledger cross-check** |

The ledger bills whole nodes, so the comparison is ledger vs `/assets` Node cost,
per pool (`spothedge.io/pool` label → sanitised label → `preemptible` flag). The
tolerance is 5 %. OpenCost must be configured with the project price table (CPU
$0.04/vCPU-h, spot discounted, RAM $0); after that, any remaining gap is a
disagreement about node-hours, which is what the check is designed to find.
Nodes without a pool label (the kind control plane) are shown as their own pool,
never dropped.

---

## 2. Failure classification

Every violating tick is attributed to **one** cause. Causes are checked in a
fixed order that runs from external shocks to policy choices, so a minute is
blamed on the policy only when nothing outside it explains the miss
(`Simulation._classify_violation`).

| # | Cause | Condition at the violating tick | What it implicates |
|---|---|---|---|
| 1 | `floor_exhausted` | a reclaim happened within `lead + notice + drain + 2 ticks`, **and** on-demand capacity alone < demand | realised `q` exceeded what the on-demand floor protects |
| 2 | `reclaim_loss` | a reclaim happened within that window | spot lost faster than it was replaced |
| 3 | `infeasible_constraint` | the plan is at the `maxNodes` quota | the constraint set cannot be satisfied |
| 4 | `startup_delay` | capacity already ordered (booting) would have met the SLO | node lead time: the decision was right, but late |
| 5 | `forecast_miss` | demand > the P90 issued one lead time earlier | the forecaster |
| 6 | `under_provisioned` | the policy's own plan holds less than demand | the policy rule (e.g. HPA tolerance band) |
| 7 | `high_utilisation` | capacity ≥ demand but queueing pushes p95 over 150 ms | headroom `h` too thin |

A **run** passes when availability ≥ 99.9 % *and* its violation minutes fit the
error budget. A failed run is labelled with its **dominant cause** (the cause
with the most minutes) and keeps the full breakdown
(`analysis.failures.classify_run`). The report's failure table groups runs by
slice × policy × scenario.

The classifier uses no randomness and changes no state: `spothedge verify`
re-ran its fixed cells before and after the classifier was added, and they were
bit-identical. Each cause is exercised by a unit test that constructs it
deliberately (`tests/test_failures.py`).

---

## 3. Evaluation methodology

### 3.1 The matrix

`experiments/configs/primary.yaml` is the pre-registered matrix as data. Every
cell takes the base config, applies `defaults`, then the slice's `fixed` values,
then one grid combination. Unknown keys are rejected.

| Slice | Policies | Varies | Seeds | Cells | Answers |
|---|---|---|---|---|---|
| `primary` | P0, P1, P2, P3 | scenario {I1, I2, I3} × discount {40, 50, 65, 75, 80 %} | 20 | 1,200 | H1, H3 |
| `headroom` | P1, P3 | drain headroom {0, 8, 16} × h {0, 0.15, 0.30} × discount | 10 | 900 | H2 |
| `sensitivity` | P3 | realised q {1/6, 1/3, 1/2, 1} × lead {30, 90, 180 s} × notice {0, 30, 120 s} | 10 | 360 | H4, stress |
| `volatile` | P2, P3 | discount {50, 65, 80 %}, billed spot price ±20 % on a 6 h sinusoid | 20 | 120 | price fragility |
| `ablation` | P3 | variant {no drain headroom, no floor, no lead shift, no pool diversity} × discount {50, 65, 80 %} | 20 | 240 | which mechanism matters |
| | | | | **2,820** | |

Two parameters named `q` must not be confused. **`policyQ`** is the loss fraction
the hedge *assumes* (1/6, fixed). **`q`** is the loss fraction a correlated event
*realises*. The stress cases `q ∈ {1/3, 1/2, 1}` deliberately exceed the
assumption.

The I3 peak window is demand ≥ **127.5 vCPU**, the p90 of the reference trace
(the protocol's "top 10 % of demand").

### 3.2 Fairness

Every policy in a group sees the same trace (hash recorded in every row), the
same seed, price table, `h`, lead time and interruption scenario. Only the
allocation rule differs. `spothedge verify` checks this by reading the inputs
back from each run rather than trusting the caller, and a unit test checks that
within each (slice, parameters, seed) only the policy varies.

Interruptions are drawn from a seeded RNG per run. Because I1 draws per spot
node, a policy holding more spot nodes sees more events. That is a property of
the scenario, not a fairness leak, but it means the events are not literally
identical across policies (strict common random numbers would require a
policy-independent event list; see §5).

### 3.3 Statistics

* Means over seeds are reported with a 95 % CI (1.96σ/√n) **and the worst
  seed**, never the best run alone.
* Savings are **paired**: `(cost_P1 − cost_P3) / cost_P1` per seed, then
  averaged, with a 10,000-resample percentile bootstrap CI (fixed RNG seed
  20261114, so the report is bit-reproducible). Averaging costs first gives a
  different and wrong number; `tests/test_report.py` checks the difference.
* The discount at which 30 % is reached is found by linear interpolation
  between swept discounts, both for the mean and for the CI's lower bound.

### 3.4 Verdicts

| ID | Pass condition (from docs/03) |
|---|---|
| H1 | Paired saving's CI lower bound ≥ 30 % at a 65 % discount, in every scenario |
| H2 | At 65 % the CI upper bound is < 30 %, **and** the mean reaches 30 % at a discount in (65 %, 80 %] |
| A2 | The CI lower bound reaches 30 % at some swept discount ≤ 80 % (PARTIAL if only some scenarios) |
| H3 / A3 | P3 availability ≥ 99.9 % **and** violation minutes ≤ 43.2 (docs/03 A3 states both) under I1 and I2 at q ≤ 1/2; PARTIAL if the means pass but a worst seed does not. Request-weighted availability alone can pass while the per-minute budget fails |
| H4 / A4 (sim) | In-flight loss > 0 with 0 s notice and = 0 with ≥ 30 s notice |

H1 and H2 are mutually exclusive by design: H2 predicts that H1 fails. The report
prints every verdict, including the failures.

### 3.5 Figures

| Figure | Shows | Data |
|---|---|---|
| (a) | Monthly cost vs discount by policy, one panel per scenario, 30 %-below-P1 line | primary slice |
| (b) | Cost vs availability, one marker per policy × discount, 99.9 % line | primary slice, I2 |
| (c) | Capacity mix (on-demand / spot / booting) and p95, around the largest correlated event | exemplar run |
| (d) | CDF of per-seed paired savings, one line per discount | primary slice, I2 |
| (e) | Eq. (1) survival slack over one day | exemplar run |
| (f) | P90 forecast issued one lead time earlier vs actual, and its error | exemplar run |

The exemplar is a single P3 run (I2, q = 1/3 above the assumed 1/6, 65 %
discount, seed 3) recorded tick by tick. Recording 2,820 runs at that resolution
would cost gigabytes for no extra information.

Charts follow one rule set: one y-axis per chart (stacked panels when scales
differ, never a twin axis); thin lines; a legend plus direct end-labels so
identity is never colour-only; text in neutral ink. Colours are the first three
slots of a CVD-validated categorical palette (P3 blue, P1 orange, P2 aqua). P0 is
a grey dashed reference line, and red is reserved for SLO thresholds and reclaim
markers.

---

## 4. Data-plane measurements (T3)

| Test | Harness | Measures | Status |
|---|---|---|---|
| Graceful drain | `scripts/drain_test.py`; in-cluster load through the Service | failures during a 30 s-notice drain with PDB and preStop | done (G4): 3,000 requests, 0 failures |
| Abrupt loss, pinned | `scripts/abrupt_loss_test.py`; load generator `PIN_HOST=checkout-headless`, each worker pinned to one pod IP | in-flight loss vs Little's law `L = lambda_pod x W`; stale-endpoint errors reported separately | done (H4): 10 / 10 / 10 in-flight lost vs 7.8-8.9 predicted (`h4_abrupt_summary.json`) |
| Cost cross-check | `scripts/opencost_crosscheck.py` | ledger vs OpenCost `/assets` per pool | offline-tested against recorded shapes; live OpenCost not run in the final local demo |
| Teardown + spend | `scripts/teardown.py` | exit workflow; spend report separating money paid from modelled spend | done: `--yes` teardown + `spend_report.md` ($0.00 actual, $1.82 modelled) |

**Why pinning.** Through the Service, kube-proxy spread ~20 in-flight requests
across four pods and dropped the dead endpoint fast, so the killed pod held a
handful of connections and no loss was observed. That was a property of the
harness, not of the system. With pinning, the victim carries `workers / pods` of
the load when it dies. Failures that *started before* the kill are in-flight
loss. Failures sent to the dead IP *after* it are pinning artefacts (a real
client behind kube-proxy would not send them), so they are counted separately
and never added to the loss.

---

## 5. Controller metrics and dashboards

The controller exports each decision record as Prometheus series
(`spothedge.metrics.exporter`, on `:9102/metrics`; enable it with
`scripts/run_controller.py --metrics-port 9102` or, in cluster,
`SPOTHEDGE_METRICS_PORT`). The reference service exports
`http_requests_total{path,status}` and the `http_request_duration_seconds`
histogram on `:8080/metrics`. Its buckets bracket the 150 ms SLO finely
(… 0.1, 0.125, 0.15, 0.2 …).

| Series | Type | Meaning |
|---|---|---|
| `spothedge_demand_vcpu` / `spothedge_forecast_demand_vcpu` | gauge | observed demand / the D that Eq. (1) planned for |
| `spothedge_capacity_vcpu{pool}` | gauge | ready capacity per pool |
| `spothedge_planned_nodes{pool,shape}` | gauge | node counts in the plan |
| `spothedge_survival_slack_vcpu` | gauge | `C_od + (1 − q) C_s − D (1 + h)` of the plan |
| `spothedge_loss_fraction_q`, `spothedge_headroom_h` | gauge | assumed q and h |
| `spothedge_spot_price_usd_per_vcpu_hour`, `spothedge_spot_discount`, `spothedge_break_even_discount` | gauge | price against the break-even discount (q) |
| `spothedge_predicted_cost_usd_per_hour`, `spothedge_spot_share` | gauge | plan cost and mix |
| `spothedge_reclaim_deficit_vcpu` | gauge | capacity under reclaim notice |
| `spothedge_override_force_on_demand` | gauge | 1 while the manual override is on |
| `spothedge_decisions_total`, `spothedge_decisions_by_reason_total{reason}` | counter | decisions, by reason |
| `spothedge_nodes_launched_total`, `spothedge_nodes_drained_total` | counter | churn |
| `spothedge_reclaim_notices_total{pool}` | counter | reclaim notices seen |

`scripts/build_dashboards.py` generates three Grafana dashboards into
`deploy/observability/dashboards/`: **Cost**, **SLO / latency** and
**Spot interruptions**. They are installed with `kubectl apply -k
deploy/observability`, together with Prometheus (`prometheus.yaml`). OpenCost is
installed with Helm using `opencost-values.yaml`; its custom pricing equals
`configs/base.yaml`, so the 5 % cross-check compares metering, not price lists.
CI regenerates the dashboard JSON and fails if it differs from the committed
files. The violation-minute panel evaluates the same rule as section 1.1 over a
30-day window:

```promql
sum_over_time(((p95 > bool 0.15) or (availability < bool 0.999))[30d:1m])
```

## 6. Reproducing everything

```bash
make verify          # trace, fairness, determinism, regression (~1 min)
make verify-full     # + re-run the recorded 30-day baselines
make matrix          # 2,820 cells, resumable; ~3-4 h on 8 threads
make report          # report/summary.md, summary.json, figures (a)-(f)
make matrix-optimised   # exploratory P3+ study, 800 cells (~1 h)
make report-optimised   # report/optimised/summary.md, figures (g)-(h)
make replay LOG=...     # A5: replay a controller decision log
make spend-report    # experiments/results/spend_report.md (teardown plan mode)
python scripts/elasticity_experiment.py --kubeconfig .tmp/kind.kubeconfig  # T3 low/normal/peak
python scripts/ops_feasibility.py --kubeconfig .tmp/kind.kubeconfig        # T3 drain + rolling update
```

The final deliverable evidence map, live tables, demo script and limitations are
in `docs/08-final-delivery.md`.

Every matrix row carries its resolved parameters, the trace hash and the
monthly-normalised metrics; `manifest.json` records the spec hash, git commit and
platform. Results do not depend on worker scheduling, because each cell builds
its own policy, RNG and simulation from (config, seed).

## 7. Known limitations

* **Interruption events are seeded per run, not replayed.** Same seed ⇒ same RNG
  stream, but per-node I1 draws depend on how many spot nodes a policy holds.
  Strict common random numbers would need a policy-independent event list
  (e.g. reclaim "slots" drawn up front). The paired design still removes trace
  and seed variance, which dominate.
* **No P4 oracle.** The protocol lists a perfect-foresight upper bound; it is not
  implemented, so "policy vs forecasting" is separated only by the
  `forecast_miss` cause and the no-lead-shift ablation.
* **Pool diversity is invisible to the simulator.** I2 shuffles losses across
  all spot nodes regardless of pool, so the `no-diversity` ablation measures
  only the packing effect of one pool, not correlated-pool risk.
* **Analytic latency.** p95 comes from a queueing model, calibrated against T3
  only at one operating point (in-cluster p95 24 ms at 50 rps).
