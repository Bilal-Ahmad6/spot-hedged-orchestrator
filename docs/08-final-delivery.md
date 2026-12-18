# Final Deliverable 3 — Cloud Solution Implementation and Demonstration

**SE-315 Cloud Computing — Track A: Solutions for Cloud**
**Project:** Spot-Hedged Elastic Orchestrator
**Team:** Amina Nauman (505389), Bilal Ahmad (501603), Mahnoor Amjad (503202), Rabia Ashfaq (501656)

This document maps the working implementation and live experimental evidence to the
five mandatory components of Deliverable 3. All numbers below come from committed
artefacts or from the live runs recorded in `experiments/results/`; limitations are
stated explicitly.

---

## 1. What was built

| Tier | Implementation | What it proves |
|---|---|---|
| **T1 — Simulator** | Deterministic time-stepped engine (`src/spothedge/simulate`), policies P0–P3 (+ exploratory P3+ v2), I1–I4 interruption models, 2,820-cell matrix runner and report builder | Cost / availability / sensitivity / ablation evidence over 30-day runs |
| **T2 — Control plane** | `HedgedService` CRD, `ControllerRuntime`, kopf operator, KWOK node actuator, Karpenter NodeClaim actuator, EventBridge/SQS consumer, decision records, replay, fail-static, manual override | Policy is implementable against the real Kubernetes API and survives controller/telemetry faults |
| **T3 — Data plane** | kind cluster (1 control-plane + on-demand / spot-a / spot-b workers), FastAPI reference service, Service + headless Service, PDB, readiness probes + preStop hook, in-cluster load generator, Prometheus exporter + Grafana dashboards, OpenCost parser | Real pods, real p95 latency, real zero-loss graceful drain and rolling update, real resource measurements |
| **Demo UI** | `ui/serve.py` read-only dashboard over decision logs and result JSON | Live inspection of ticks, decisions, Eq. (1) terms and summary |
| **Economics** | Assignment 2 model + `experiments/results/spend_report.md` + measured assumptions (`t3_assumptions.json`) | Provider, customer and vendor economics, with estimates checked against measurements |

**Verification status (local, today):** `pytest` **143 passed**; `ruff check` clean;
`python verify.py` **PASSED** (trace hash, fairness, determinism, regression).

---

## 2. Mandatory component 3.1 — Working system demonstration

The working prototype consists of the simulator, the controller runtime on KWOK, the
kind data plane, and the UI. The end-to-end demo path is in section 8. Key component
interactions:

1. **Simulator / policy:** `spothedge sim run --policy p3` produces a 30-day plan
   with one decision record per tick (`--record-every 1`). The same policy module
   (`src/spothedge/policy/hedged.py`) is used by the controller.
2. **Controller on KWOK:** `scripts/run_controller.py` reconciles desired node counts
   through the `KwokNodeActuator`. On a reclaim notice (`scripts/inject_reclaim.py`)
   it launches a replacement before the drain deadline. Every tick writes a decision
   record with inputs, constraints, plan, reason and Eq. (1) terms.
3. **Data plane on kind:** `deploy/kind/app.yaml` deploys `svc-od` (2 replicas on
   the on-demand node) and `svc-spot` (2 replicas across spot-a / spot-b), behind
   `Service/checkout` with `PodDisruptionBudget minAvailable=3`, `preStop: sleep 5`
   and readiness probes. An in-cluster load generator Job drives traffic through the
   Service, so kube-proxy load-balancing and endpoint updates are exercised.
4. **Observability:** the app exposes `/metrics` (`http_requests_total` and latency
   histogram); the controller exports `spothedge_*` Prometheus series on `:9102`;
   `deploy/observability/` contains Prometheus, Grafana dashboards and OpenCost
   values. The UI reads decision logs and results offline.

**Fresh controller demonstration (today, KWOK):** 12 ticks at 5 s interval and
time-scale 60, with a spot-a reclaim notice (120 s window) injected at tick ~2.
Capacity stayed at **77.7 vCPU** across all 12 ticks; 3 replacement nodes were
launched in response to the notice; all 12 decision records were written.
Evidence: `experiments/results/controller_final_demo.log`,
`experiments/results/controller_final_decisions.jsonl`.

**Existing controller evidence:** 2-hour soak (`g3_soak_summary.json`) — 719/719
schema-valid records, 3/3 reclaims drained before deadline, 37 fail-static ticks
during a demand-source outage, 682/682 replays identical, 0 errors, tick p99 7.3 s.

---

## 3. Mandatory component 3.2 — Cloud deployment and resource management

### Live kind deployment (today)

- **Cluster:** kind `dataplane`, Kubernetes v1.37.0, 1 control plane + 3 workers
  labelled `spothedge.io/pool=on-demand|spot-a|spot-b` and
  `spothedge.io/capacity-type=on-demand|spot` (the label OpenCost's spot pricing
  reads).
- **Application:** `svc-od` × 2 pods on the on-demand worker; `svc-spot` × 2 pods
  spread across spot-a and spot-b workers; `Service/checkout` on port 80 → 8080;
  `PodDisruptionBudget minAvailable=3`.
- **Per-pod configuration:** CPU request 200 m, CPU limit 500 m, readiness probe
  `/readyz` every 1 s, `terminationGracePeriodSeconds: 30`, `preStop: sleep 5`.
- **Measured container image:** 49.49 MiB (51.89 MB) for `spothedge-app:dev`.
- **Measured pod memory under load:** **43.6 MiB RSS** mean per pod (30–250 rps
  scenarios; see section 4), measured from `/proc/1/status` inside the pods.
  `kubectl top` was unavailable because metrics-server is not installed on this
  local kind cluster; `t3_assumptions.json` records that gap honestly.
- **Measured pod start-up delay:** **4.40 s** from scale request to deployment ready
  on kind (`t3_assumptions.json`), against the 90 s AWS lead-time assumption used in
  the simulator.
- **Resources used:** 4 kind nodes (1 control plane + 3 workers), 3 app pods at low
  load → 4 at normal → 6 at peak; 1 load-generator Job per scenario.

### Resource configuration and cost

Actual local spend is **$0.00** (laptop/kind; no cloud account was used). The
committed spend report (`experiments/results/spend_report.md`) records $0.00 actual
and $1.82 modelled cost for the earlier 16.9-hour cluster session.

For the live 3-worker topology, the modelled hourly cost using the project's price
table (US$0.04 per on-demand vCPU-hour, 65 % spot discount, EKS control plane
US$0.10/h; each worker modelled as 4 vCPU) is:

- on-demand worker: $0.16/h; each spot worker: $0.056/h → workers $0.272/h;
- plus EKS control plane $0.10/h → **$0.372/h** (**$271.56/month at 730 h**).

This is an estimate from published list prices, not a vendor bill. Per-request
modelled cost falls from **$5.16 per million requests** at 20 rps to **$1.03** at
100 rps and **$0.41** at 250 rps on the fixed local node topology (section 4).

### Published price anchors used

Documented in `docs/aws-price-claims.md` (checked 2026-11-29): EKS $0.10 per
cluster-hour (standard support) / $0.60 extended support; NAT gateway $0.045/h +
$0.045/GB processed; internet data transfer out $0.09/GB first 10 TB; ALB
$0.0225/h + $0.008 per LCU-hour; EBS gp3 $0.08/GB-month; S3 Standard $0.023/GB-month.

---

## 4. Mandatory component 3.3 — Live workload and elasticity experiment

**Method.** `scripts/elasticity_experiment.py` ran three 30-second scenarios on the
kind `dataplane` cluster through `Service/checkout` using an in-cluster Job
(`loadgen.py`, 20 worker threads, URL `/work?cpu_ms=2&sleep_ms=5`). Between
scenarios the spot Deployment was manually scaled (1 → 2 → 4 replicas; on-demand
stayed at 2). During each scenario the script sampled kind worker containers with
`docker stats` every 2 s and pod RSS via `kubectl exec ... /proc/1/status` every
third tick. Raw data: `experiments/results/t3_elasticity.json`; table:
`experiments/results/t3_elasticity.md`.

| Metric | Low demand | Normal demand | Peak demand |
|---|---:|---:|---:|
| Target request rate (req/s) | 20 | 100 | 250 |
| Load-generator workers | 20 | 20 | 20 |
| Requests processed | 600 | 3,000 | 7,500 |
| Throughput achieved (req/s) | 20.02 | 100.26 | 249.48 |
| Concurrent requests (Little's law) | 0.40 | 1.60 | 3.57 |
| Failures | **0** | **0** | **0** |
| Response time mean (ms) | 19.84 | 15.93 | 14.29 |
| Response time p95 (ms) | 47.25 | 24.36 | 19.51 |
| Response time p99 (ms) | 88.47 | 55.69 | 29.08 |
| Running app pods | 3 | 4 | 6 |
| Worker nodes / kind nodes | 3 / 4 | 3 / 4 | 3 / 4 |
| Node CPU used (cores, mean) | 0.457 | 1.001 | 1.917 |
| CPU utilisation (% of pod CPU limit) | 30.44 % | 50.06 % | 63.91 % |
| CPU utilisation (% of 3-worker node capacity) | 0.951 % | 2.086 % | 3.994 % |
| Worker memory (MiB, mean per worker) | 289.4 | 302.6 | 325.0 |
| App pod RSS (MiB, mean per pod) | 43.7 | 43.6 | 43.5 |
| App pod RSS total (MiB) | 131.0 | 174.5 | 261.1 |
| Estimated cluster cost (USD/hour, modelled) | 0.372 | 0.372 | 0.372 |
| Estimated cost per million requests (USD) | 5.162 | 1.031 | 0.414 |
| Actual local spend (USD) | 0.00 | 0.00 | 0.00 |

**How resources respond.** In the kind demo, pod replicas are scaled **manually**
between scenarios (3 → 4 → 6 pods) and the scale-up is released after the peak
scenario (`cleanup.running_pods_after = 4` after scaling back to 2 spot replicas).
CPU used rises from 0.46 to 1.92 cores and pod CPU-limit utilisation from 30 % to
64 % as load grows 12.5×; worker memory rises from 289 to 325 MiB and app RSS
scales with pod count (131 → 261 MiB total). Response time stays below the 150 ms
p95 SLO in every scenario (worst p95 47.25 ms at low load). The low-load p95 is
higher than normal/peak because each of the 20 workers sends only 1 request/s and
opens a fresh connection per request (connection/setup overhead dominates at very
low rate); normal and peak are 24.4 ms and 19.5 ms.

**Automatic scaling.** The controller's automatic node-level scaling and
reclaim-survival response are demonstrated on KWOK (section 2/5) and in the
simulator matrix; the kind data plane uses manual pod scaling because metrics-server
is not installed locally. This is a deliberate limitation of the local T3 demo, as
allowed by the brief ("where automatic scaling is not supported ... controlled
manual scaling and discuss its limitations").

**Bottlenecks.** None observed up to 250 rps: 0 failures, p95 ≤ 47.25 ms, 6 pods
well below node CPU capacity. The node CPU utilisation figure is low because kind
workers expose the host's 16 CPUs; the meaningful app-level utilisation is 30–64 %
of the configured pod CPU limits. The local topology's fixed 3 worker nodes are
the cost floor; production node autoscaling would release nodes when demand falls
(the simulator quantifies that in the M5 matrix).

---

## 5. Mandatory component 3.4 — Operational feasibility demonstration

**Method.** `scripts/ops_feasibility.py` ran two scenarios on the kind cluster,
each with a 60-second in-cluster load at 50 rps through the Service. Evidence:
`experiments/results/t3_ops_feasibility.json` and `.md`.

| Scenario | Type of change | Requests | Failures | p95 (ms) | p99 (ms) | Achieved rps | Change duration (s) | Result |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **graceful-drain** | Infrastructure change: cordon + drain the node hosting a spot pod | 3,000 | **0** | 30.36 | 73.59 | 50.50 | 31.61 | **PASS** |
| **rolling-update** | Software/service modification: `kubectl rollout restart deployment/svc-spot` | 3,000 | **0** | 20.51 | 28.13 | 50.09 | 8.83 | **PASS** |

Details:
- **Graceful drain:** victim node `dataplane-worker2`, victim pod
  `svc-spot-6d7576b846-g2x6v`; after the drain the spot pod was rescheduled to the
  remaining worker (`svc-spot-6d7576b846-s6d4p`), with PDB `minAvailable=3`,
  `preStop` and readiness probes preserving zero lost requests.
- **Rolling update:** old spot pods `...-lmv5s`, `...-s6d4p` were replaced by new
  pods `...-4pqzl`, `...-5n292` during the rollout; zero requests failed.
- **Controller reclaim replacement (KWOK, today):** injected 120 s notice on a
  spot-a node; the controller launched 3 replacement nodes and kept capacity at
  77.7 vCPU over all 12 ticks (`controller_final_demo.log`).
- **Abrupt loss (H4, earlier committed evidence):** killing the kind node container
  (0 s notice) lost **10 / 10 / 10** in-flight requests across three runs versus
  Little's-law predictions 7.8–8.9 (`h4_abrupt_summary.json`). Planned drains in
  the paired control lost 0 / 4 / 1 at the listener-close race (see PROGRESS).
- **Fail-static (G3 soak):** controller froze for 37 ticks during a demand-source
  outage with nodes unchanged; 682/682 non-degraded records replayed identically.

**Implications.**
- *Availability/reliability:* planned changes (drain and rolling update) caused no
  failed requests; unannounced loss is non-zero but predictable, which is why the
  design keeps an on-demand floor and drain headroom.
- *Security:* no application payload is inspected or stored by the controller;
  RBAC/IRSA scopes are defined in `deploy/controller/` and the app runs in private
  subnets in the cloud design. The local demo uses a local kind cluster and no
  cloud credentials.
- *Cost:* the rolling update and drain use existing node capacity; the node drain
  forces a replacement spot pod but does not add a node. In AWS the equivalent
  would consume spot node-hours plus any replacement lead-time cost.

---

## 6. Mandatory component 3.5 — Economic and revenue model validation

### A2 assumptions vs measured implementation values

Measured on kind (`experiments/results/t3_assumptions.json` + `t3_elasticity.json`):

| Quantity | Assignment 2 assumption | Measured on live implementation | Implication |
|---|---|---|---|
| Pod memory | 512 MiB requested | **43.6 MiB RSS** mean (max pod-level 43.7 MiB) | A2 memory sizing is conservative for this reference app; memory is not the bottleneck |
| HTTP response size | ~2 KB per response (used for egress estimate ~7.4 TB/month) | **2 bytes body / 154 bytes wire** | A2 network/egress estimate is an upper bound; this reference API is tiny. A production service with 2 KB payloads would incur the A2 egress cost |
| HTTP request size | — | **83 bytes** wire | negligible |
| Container image | — | **49.49 MiB** | image pull/root-volume cost is small |
| Pod start-up / lead time | 90 s AWS lead time | **4.40 s** local kind scale-to-ready | local kind has no EC2 boot; the 90 s AWS lead time remains the planning assumption in the simulator |
| Local cluster spend | — | **$0.00 actual**; $1.82 modelled for earlier 16.9 h session | no cloud bill; all cloud costs are modelled from published list prices |
| Live 3-worker topology cost | — | **$0.372/h** modelled ($271.56/month) | consistent with the price table; fixed local node floor |
| Live per-request cost | — | **$5.16 / $1.03 / $0.41 per million requests** at 20 / 100 / 250 rps | cost per request falls with utilisation on a fixed node set |

**What this validates and what it does not.** It validates the cost model's
structure, the price-table arithmetic and the relative magnitude of compute vs
network/storage for this reference service; it also shows A2's 2 KB-response
network estimate is conservative for a tiny API. It does not validate live AWS
prices (prices are public list prices checked 2026-11-29) and no live cloud bill
exists ($0 spent).

### Customer perspective (A2 model, unchanged unless stated)

- P1 on-demand autoscaling: **$2,667.01/month** node cost; **$4,345.16/month**
  all-in (`C_compute + C_storage + C_network + C_operations + C_other`).
- P3 hedged (official): **$1,969.17/month** node cost; **$4,028.03/month** all-in.
  - Compute saving **26.2 %** ($697.84/month at 65 % discount); all-in net saving
    **7.3 %** ($317.13/month) after storage/network/operations/vendor fee.
  - Cost per million requests: **$1.09** vs $1.18 (P1); by regime P3: low $1.41,
    normal $1.11, peak $0.82.
  - 30 % compute saving is reached at **68.4 %** discount (not at 65 %); all-in
    break-even discount is **52.1 %**.
- P3+ v2 (exploratory): **$1,963.82 compute → $3,922.52/month all-in**, 31.3 %
  compute saving, 6–8 violation minutes — pending confirmatory run.
- Private cluster (non-cloud) comparison: $3,616.67/month base with $56,000 capex;
  at 24×7 on-call (1.0 FTE) it becomes $4,866.67/month, above P3.
- Migration one-time cost $1,350; payback for P3 **4.3 months**.

### Vendor perspective

- A1 pricing (20 % of verified savings, $139.57/reference customer) breaks even at
  **56 customers**; at 40 customers it loses $1,233.17/month.
- Recommended pricing **$99/cluster/month + 15 % of verified savings** =
  **$203.68/reference customer**; break-even at **32 reference-sized clusters**
  (19 for double-size fleets); customer keeps ~$253/month net.
- Vendor P&L: 40 customers → revenue $8,147.02, profit $1,254.23, margin **15.4 %**;
  120 customers → profit $12,656.25, margin **51.8 %**; 10 customers → loss
  $3,036.12. Payback about **10 months** on $12,734.38 initial investment.

### Cloud provider perspective (10,000-vCPU pool)

| Scenario | On-demand util. | Spot vCPU | Profit with spot | Profit without spot | Gain from spot | Margin with spot |
|---|---:|---:|---:|---:|---:|---:|
| Low | 50 % | 1,250 | $89,060.00 | $81,577.50 | **$7,482.50** | 56.1 % |
| Normal | 60 % | 1,000 | $114,610.00 | $108,624.00 | **$5,986.00** | 61.8 % |
| Peak | 75 % | 625 | $152,935.00 | $149,193.75 | **$3,741.25** | 67.9 % |

Spot monetisation raises provider profit by roughly **5.5–9.2 %** across regimes;
the provider stays profitable while fewer than **31.6 %** of spot consumers would
otherwise have bought on-demand (cannibalisation threshold). This matches A2's
provider analysis.

---

## 7. Differences between proposed design and actual implementation

| Area | Assignment 1/2 design | Actual implementation | Why / status |
|---|---|---|---|
| Cloud provider | AWS EKS + Karpenter + EventBridge/SQS + Terraform/Helm | Local kind (data plane) + KWOK (control plane); Karpenter NodeClaim actuator and SQS consumer implemented (`src/spothedge/actuator/karpenter.py`, `src/spothedge/controller/reclaim_sqs.py`) but not run against live AWS | No cloud credentials/budget used; T4 live AWS run was optional and is **not attempted** |
| Controller deployment | kopf operator in-cluster | Shared `ControllerRuntime` driven by `scripts/run_controller.py` for demo; kopf operator present but its timer did not fire against the CRD on Windows | Same policy/runtime; kopf remains the deployment path |
| Cost observability | Live OpenCost | OpenCost Helm values + parser + 5 % cross-check offline-tested; live OpenCost stack not run on kind | Docker memory/time; dashboards/Prometheus manifests are present |
| Observability stack | Prometheus + Grafana live | Exporter, `/metrics`, Prometheus/Grafana manifests and 3 generated dashboards present; live stack not deployed in this run | local Docker memory 8 GB; UI/JSON evidence used instead |
| Latency/SLO | p95 ≤ 150 ms fixed; ≥99.9 % availability | p95 150 ms fixed in `configs/base.yaml`; P3 99.978 % request-weighted availability but **58–60 violation min > 43.2** → A3 fails; P3+ v2 exploratory 6–8 min | Honest pre-registered failure; not hidden |
| Cost headline | A1 continuous 30 OD + 48 spot = $1,366.56/mo, −33.1 %, 30 % at ~61 % | Discrete packing + headroom: P3 $1,969.17/mo, −26.2 % vs P1, 30 % at 68.4 %; P1 baseline $2,667.01 (with 15 % headroom) | Pre-registered H2; documented in PROGRESS/ADR-0005 |
| Simulator | SimPy prototype plan | Deterministic time-stepped engine (ADR-0001); 30-day run in seconds; 2,820-cell matrix | Faster and bit-reproducible |
| Node shape | Instance type selection per tick | One 4-vCPU shape per run (shape stability); P3+ v2 exploratory mixed 8+2 | Re-optimising shape each tick caused 180k launches and 93 % availability (ADR-0002) |
| Oracle P4 | Protocol lists perfect-foresight oracle | Not implemented; MILP reference used for gap (mean 1.13×, mixed 1.06×) | Listed in `docs/06` known limitations |
| Live AWS | Optional ≤$50 T4 | Not attempted; actual spend $0.00 | Disclosed |

---

## 8. Live demonstration script (10–15 minutes)

Run from the repository root. On Windows use `.venv\Scripts\python.exe` in place
of `python`; `make` targets are equivalent.

### A. Local checks (2 min)

```bash
python -m spothedge doctor
python -m pytest
python verify.py                 # trace, fairness, determinism, regression -> PASSED
```

### B. UI dashboard (2 min)

```bash
python -m spothedge sim run --policy p3 --seed 7 --record-every 1 --out experiments/runs/demo
python ui/serve.py --runs experiments/runs/demo --results experiments/results --port 8080
# open http://127.0.0.1:8080
```

Show the decision stream (reason codes, Eq. (1) terms, survival slack), the
official summary (P3 vs P1: 26.2 % saving, 99.978 % availability) and the 30-day
ticks. `report/summary.json` is regenerated by `make matrix && make report`; without
it the UI falls back to `experiments/results/g2_comparison.json`. A captured
dashboard view is in `docs/screenshots/ui-dashboard.png`.

### C. Controller on KWOK (3 min)

```bash
kwokctl create cluster --name spot --enable-metrics-server --config deploy/kwok/metrics-usage.yaml
kubectl apply -f deploy/controller/crd-and-cr.yaml
python scripts/run_controller.py --policy p3 --time-scale 60 --interval 5 --kube-context kwok-spot --metrics-port 9102
# in a second terminal:
python scripts/inject_reclaim.py --pool spot-a --notice 120 --context kwok-spot
```

Show the tick log: reclaim notice, replacement launched before drain, capacity
constant, `COST_MIN_SUBJECT_TO_SURVIVAL` / `HOLD_WITHIN_BAND` reasons, decision
records in `experiments/runs/controller/decisions.jsonl`.

### D. Data plane on kind (5 min)

```bash
kind create cluster --config deploy/kind/cluster.yaml --kubeconfig .tmp/kind.kubeconfig
kind load docker-image spothedge-app:dev --name dataplane
kubectl --kubeconfig .tmp/kind.kubeconfig apply -f deploy/kind/app.yaml
kubectl --kubeconfig .tmp/kind.kubeconfig get pods -o wide
python scripts/elasticity_experiment.py --kubeconfig .tmp/kind.kubeconfig   # 3 scenarios, ~2 min
python scripts/ops_feasibility.py --kubeconfig .tmp/kind.kubeconfig        # drain + rolling update, ~2.5 min
```

Show the resulting `experiments/results/t3_elasticity.md` and
`t3_ops_feasibility.md`: zero failures across low/normal/peak, zero failures during
the graceful drain and rolling update.

### E. Economics and wrap-up (2 min)

```bash
cat experiments/results/spend_report.md
cat experiments/results/t3_assumptions.md
```

Explain: actual spend $0, modelled live topology $0.372/h; A2 customer P3 all-in
$4,028.03/month vs P1 $4,345.16 (7.3 %); vendor $99 + 15 % breaks even at 32
clusters; provider gains 5.5–9.2 % from spot; limitations (local kind, no live
AWS/OpenCost, A3 violation-minute miss, P3+ v2 exploratory).

---

## 9. Known limitations (state these in the viva)

1. **No live AWS run (T4):** actual spend $0.00; cloud costs are modelled from
   published list prices (checked 2026-11-29). Karpenter and SQS adapters are
   implemented and unit-tested but not run against AWS.
2. **A3 fails:** P3 availability 99.978 % meets the request-weighted target, but
   58–60 violation minutes exceed the 43.2 min/month budget; P3+ v2 reaches 6–8
   min but is exploratory and needs the pre-registered confirmatory run.
3. **A1→A2 cost change:** 33.1 % (continuous) → 26.2 % (discrete + headroom); 30 %
   threshold 61 % → 68.4 % discount. This is the pre-registered H2 finding.
4. **T3 scale:** laptop kind cluster (4 nodes, 2–4 spot replicas, 20–250 rps);
   `kubectl top`/metrics-server absent, so pod CPU/memory came from `docker stats`
   and `/proc` RSS; pod scaling was manual (automatic node scaling shown on KWOK).
5. **Observability:** Prometheus/Grafana/OpenCost manifests and dashboards exist,
   but the live stack was not deployed in this run; OpenCost cross-check is offline.
6. **Controller runtime on Windows:** kopf timer did not fire against the CRD;
   demo uses `scripts/run_controller.py` driving the same `ControllerRuntime`.
7. **Full M5 matrix:** the committed evidence includes G2/G3/G4/H4 and the report
   tooling; `report/summary.md` and figures are regenerated by `make matrix &&
   make report` (2,820 cells). `docs/08` pre-registration for P3+ v2 and the
   confirmatory run remain future work.
8. **Reference app payload is tiny** (2-byte body / 154-byte wire), so A2's 2 KB
   response egress estimate is conservative; a production API with larger payloads
   would shift the network-cost share.

---

## 10. Evidence index

| Artefact | What it shows |
|---|---|
| `experiments/results/t3_elasticity.json` / `.md` | Live low/normal/peak workload experiment (today) |
| `experiments/results/t3_ops_feasibility.json` / `.md` | Live graceful drain and rolling update (today) |
| `experiments/results/t3_assumptions.json` / `.md` | Measured image size, HTTP sizes, start-up delay (today) |
| `experiments/results/controller_final_demo.log`, `controller_final_decisions.jsonl` | Fresh KWOK controller demo with reclaim injection (today) |
| `experiments/results/g2_comparison.json` | 20-seed paired P1 vs P3 comparison |
| `experiments/results/g3_soak_summary.json` | 2 h KWOK soak, replay, fail-static |
| `experiments/results/g4_summary.json` | Graceful drain evidence (earlier in-cluster run) |
| `experiments/results/h4_abrupt_summary.json` | Abrupt node-kill loss vs Little's law |
| `experiments/results/milp_gap.json` | Heuristic vs MILP oracle gap |
| `experiments/results/spend_report.md` / `.json` | Teardown and spend report ($0 actual) |
| `docs/PROGRESS.md` | Living journal, gates, deviations |
| `docs/runbook.md`, `docs/demo-checklist.md` | Deployment / demo / operations instructions |
| `docs/06-observability.md`, `docs/07-optimisations.md` | Metric definitions, evaluation methodology, exploratory P3+ |
| `docs/audit.md`, `docs/generated-economics.md`, `docs/aws-price-claims.md` | A2 number audit (154/154) and economics tables (local snapshot) |
| `docs/screenshots/ui-dashboard.png` | Captured read-only dashboard (decision stream, Eq. (1) terms, evidence) |
| `experiments/results/a2_regimes.json` | Regime breakdown reconstructed from Assignment 2 §4.1 / audit for the UI |
| `ui/` | Read-only demo dashboard |
| `deploy/` | kind, KWOK, controller CRD/RBAC, observability manifests |
