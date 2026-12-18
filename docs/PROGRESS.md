# Progress

> Last updated: 2026-12-18 | Milestone: **M6 complete; M7 complete** | Gate: **G6 evidenced; final report generated**
> This document is updated **with** the work it describes, never in a separate commit.

## Snapshot

Scope ladder target: **Tier 3** (see [docs/04-timeline.md](04-timeline.md#3-scope-ladder-how-far-to-go)).

| Milestone | Scope | Status | Gate | Evidence |
|---|---|---|---|---|
| M0 Foundations | repo, CI, env, definitions, trace, prices | **done** | **G0 ✅** | 28 tests, ruff clean, trace + anchors |
| M1 Data + simulator | lifecycle, ledger, queueing, interruptions | **done** | **G1 ✅** | golden cost tests; 30-day baseline runs |
| M2 Policy + G2 | forecast, hedged allocation, reclaim-aware provisioning | **done** | **G2 ✅** | 20-seed paired comparison: **−26.15 %** cost, **+0.023 pp** availability |
| M3 Controller + cluster | CRD, kopf, KWOK, reclaim | **done** | **G3 ✅** | controller runtime + KWOK actuator; replayable decision records (A5: 1,000/1,000 identical); manual on-demand override; fail-static; 2 h KWOK soak: 719/719 records, 3/3 reclaims drained, fail-static held 37 ticks, 682/682 replays identical, 0 errors (`experiments/results/g3_soak_summary.json`) |
| M4 Data plane | kind, load generator, drain | **done** | **G4 ✅** | p95 24 ms; graceful drain **0 / 3,000** failed; abrupt node kill **10 / 10 / 10** in flight lost (Little's law 7.8–8.9); teardown + spend report |
| M5 Matrix | 2,820 runs, ablation, figures | **done** | **G5 ✅** | `make matrix && make report` regenerates the summary and all six figures; every failed run has a dominant cause. Generated output is not committed |
| M6 Report + demo | report, runbook, viva | **done** | **G6 ✅** | `docs/08-final-delivery.md`: live T3 elasticity (0 failures, p95 ≤ 47 ms), graceful drain + rolling update (0 / 3,000 each), assumptions, economics validation, demo script; runbook, UI |
| M7 Freeze | tag, archive, clean-clone check | **done** | **G7 ✅** | clean clone verify + 143 tests; tag `v1.0`; comprehensive report `docs/report/final-report.{md,html}` with all figures, charts, screenshots, animations and raw stats |

## Baseline results (30 days = 720 h, 15 % headroom everywhere)

| Policy | 30-day cost | Monthly equivalent (×730/720) | Availability | SLO-violation minutes | Node launches |
|---|---|---|---|---|---|
| P0 static peak | $5,068.80 | $5,139.20 | 100.00 % | 0 | 11 |
| P1 on-demand HPA + CA | $2,630.47 | $2,667.01 | 99.745 % | 1,224 | 2,735 |
| P2 fixed 70/30 ratio | $1,513.06 | $1,534.07 | 99.892 % | 302 | 4,866 |
| **P3 hedged** | **$1,942.20** | **$1,969.17** | **99.978 %** | **59** | 11,499 |

Artifacts: `experiments/results/`. P3 is **26.2 % cheaper than P1** with 0.023 pp
*higher* availability and 20× fewer violation minutes. P2 is cheaper still but sits
below the 99.9 % target and has 5× P3's violation minutes — the Pareto point is the
argument, not the single cheapest number.

P3's churn (11.5 k launches) is its weakest number; it is reported rather than hidden.

## Now / Next / Blocked

- **Now:** Final Deliverable 3 submission is complete: comprehensive report at
  `docs/report/final-report.{md,html}` (all stats, screenshots, animations, matrix
  figures), evidence map `docs/08-final-delivery.md`, submission checklist
  `docs/SUBMISSION.md`, Q&A bank `docs/viva-qa.md`; matrix regenerated (2,820/2,820,
  0 errors). Pre-registered P3 verdicts stand: H1 FAIL (26.15 %), H2 PASS (30 % reached
  at a 68.4 % discount), H3/A3 FAIL, H4 PASS, H5 PASS.
- **Next:** submit; optional future work: live observability stack, live AWS T4,
  confirmatory P3+ v2 run (`docs/08` pre-registration).
- **Blocked:** nothing.

## Journal

Newest first.

- **2026-12-18** — **Clean-clone check passed.** Fresh local clone at `6debaba` (outside the working copy) with `PYTHONPATH` pointed at the clone: `verify.py` PASSED (trace, fairness, determinism, regression) and `pytest` 143 passed. Tag `v1.0` marks the Deliverable 3 submission commit; matrix/report regeneration continues in the background (`experiments/runs/m5`, resumable).

- **2026-12-18** — **Final Deliverable 3 live evidence collected.** Clean kind `dataplane` cluster (1 control plane + on-demand/spot-a/spot-b workers, labels incl. `spothedge.io/capacity-type`), fresh app deployment. `scripts/elasticity_experiment.py`: low/normal/peak (20/100/250 rps, 30 s each, manual pod scale 3→4→6) — **0 failures** in all three, p95 **47.25 / 24.36 / 19.51 ms**, CPU 0.46→1.92 cores (30→64 % of pod limit), pod RSS ~43.6 MiB; modelled cost $0.372/h ($271.56/mo), $5.16/$1.03/$0.41 per million requests. `scripts/ops_feasibility.py`: graceful drain and rolling restart of `svc-spot`, **3,000 requests / 0 failures each** (drain 31.6 s, rollout 8.8 s). `measure_assumptions.py`: image 49.49 MiB, request 83 B, response 2 B body / 154 B wire, startup 4.40 s; `kubectl top` unavailable (no metrics-server) so pod memory came from `/proc/1/status` RSS. Fresh KWOK controller demo: 12 ticks, 3 replacement nodes launched after reclaim, capacity 77.7 vCPU constant. Evidence: `docs/08-final-delivery.md`, `experiments/results/t3_elasticity.{json,md}`, `t3_ops_feasibility.{json,md}`, `t3_assumptions.{json,md}`, `controller_final_demo.log`, `controller_final_decisions.jsonl`. 143 tests pass, ruff clean, `verify.py` PASSED.
- **2026-12-18** — **Rabia's handover docs pulled** (`d212092`, `ef73a72`): `docs/HANDOVER.md`, `audit.md` (154/154 number checks), `generated-economics.md`, `diagrams.md`, `aws-price-claims.md`. The underlying A2 report draft/scripts/results they reference are local-only and not in git.
- **2026-12-18** — **M5 matrix/report completed locally.** 2,820/2,820 cells, **0 errors**; exemplar timeseries recorded; `report/summary.md` + six figures (a)–(f) built; verdicts H1 FAIL, H2 PASS, A2 PASS, H3/A3 FAIL, H4/A4 PASS (unchanged). `scripts/build_final_report.py` then built `docs/report/final-report.{md,html}` with every stat, the six matrix figures, live charts, dashboard screenshot and two animated GIFs (live elasticity; correlated reclaim event), plus raw JSON copies. Evidence is committed; `report/` itself remains gitignored and reproducible.

- **2026-11-29** — **P0 monthly figure corrected in this file.** The baseline table said
  $5,138.40; $5,068.80 × 730/720 = **$5,139.20**, which the JSON, the spend report and the
  golden test always had. Re-checked the same day: 133 tests pass, ruff clean.

- **2026-11-22** — **Phase 1 tuning: P3+ v2 frozen** (docs/07 §10, `experiments/configs/phase1-dev.yaml`, 660 cells, 0 errors, development set only: seeds 1–10, azure + boot1–4). P3+ v2 = P3+ without dynamic drain headroom and with a 2-minute ramp window. At 65 %: **$1,832/month, 31.3 % saving**, **6–8 violation min** (worst seed 12) under I1/I2/I3, against P3+'s 28–31. Worst development trace 24 min (was 41); q = 1/2 with 0 s notice 19 min (was 44). Cost: the lowest saving across traces is 30.7 %. **Refuted:** 4-vCPU spot nodes do not reduce abrupt loss (loss tracks the spot share); docs/07 §7.4 corrected. **Rejected:** a 30-minute cooldown cuts launches by 27 % but costs $107/month. Exploratory until the confirmatory run.

- **2026-11-15** — **G3 passed: 2 h soak on KWOK** (`scripts/soak_kwok.py --duration 7200 --reclaims 3 --outage 600:1260`, policy P3, 10 s ticks, time scale 60). 719 ticks, 719 schema-valid records. Three 120 s reclaim notices, all drained before the deadline. Demand source down from 600 s to 1,260 s: after the 5-minute staleness limit the plan froze for 37 ticks with the node set unchanged. 682/682 non-degraded records replay to the identical plan. 0 tick errors; tick p99 7.3 s against the 10 s limit, measured while the M5 rerun held all 8 cores (2.0 s in a smoke run), so the margin on an idle host is larger than shown. Evidence: `experiments/results/g3_soak_summary.json`.
- **2026-11-15** — **M5 matrix rerun on the current code** (`experiments/runs/m5v2`, 2,820 cells, 0 errors). The report is identical to the first run line for line, plus the new reclaim-response table (Table 7); the verdicts do not change.

- **2026-11-15** — **Optimisation study (exploratory, docs/07).** P3+ = P3 plus five mechanisms: window lookahead, ramp buffer, stress-survival floor (q_s = 1/3), 8+2 vCPU mixed shapes with make-before-break, and price awareness. 800 cells, 0 errors. At 65 %: **$1,810/month, a 32.1 % saving** (CI lower bound ≥ 32.06 %), **99.995 %, 28–32 violation min** (worst seed 33). P3 is unchanged at 26 % and 58–60 min. Over five day-block-bootstrapped traces: 32.27 % [32.10, 32.44], worst trace 41 min. Weak spot: with 0 s notice P3+ loses about 35 % more in-flight requests than P3, and at q = 1/2 with 0 s notice it reaches 44 min. What did not pay: plain conformal P90 (worse), σ-normalised conformal (88.8 % coverage, +$114), adaptive q, wider hysteresis. Mixed shapes cut the gap to the MILP from 1.125× to 1.063× (`experiments/results/milp_gap.json`). **The pre-registered verdicts do not change**; P3+ was tuned after seeing them.
- **2026-11-15** — **Proposal gaps closed.**
  - Decision records (schema 1.1) carry the Eq. (1) terms (D, q, h, prices, break-even, survival slack, node mix) and the policy state, and replay exactly: `spothedge replay` passes 1,000/1,000 records for P3, P3+ and P1 (H5/A5).
  - Reclaim response (Table 7): every reclaim is tracked to reschedule (about 80 s) and recovery (about 120 s); incremental cost per interruption is about $0.
  - `spec.manualOverride.forceOnDemand` works in the CRD, the operator and `run_controller.py`.
  - Fail-static (docs/02 §10) is now implemented: the last good demand value is used for up to 5 min, then the plan is frozen; a policy exception also freezes it.
  - Controller Prometheus exporter, app `/metrics`, three generated Grafana dashboards, Prometheus/Grafana kustomization, OpenCost Helm values, and the G3 soak script.
  - Simulator 38 s → 24 s per run, bit-identical (the 3 s target is not met).
  - CI checks formatting and dashboard drift.

- **2026-11-15** — **M5 matrix complete: 2,820 cells, 0 errors**, 7 workers, spec `experiments/configs/primary.yaml` (sha256 `2ae6a2c7…`) at `d5724f8`. Resumable runner; the run survived a Docker memory crash and a sleep of the host. The generated report is not committed: `make report` rebuilds `report/` from `experiments/runs/m5`.
- **2026-11-15** — **A3 verdict corrected before publishing.** The first report said H3/A3 PASS on request-weighted availability (99.98 %). docs/03 defines A3 as "≥ 99.9 % (≤ 43.2 min/month)"; P3 has 58–60 violation minutes, so A3 **fails**. The verdict now checks both halves; regression test added.
- **2026-11-14** — **Abrupt loss measured on kind (H4).** `kubectl delete --force --grace-period=0` still sends SIGTERM (the pod lived ~1.1 s and refused new connections), so the abrupt test kills the node container instead. Per-pod pinning via a headless Service; death time inferred from the failures (the kill command returned 1.2–4 s after the node died). Three runs: **10, 10, 10** in-flight requests lost vs Little's-law 7.8 / 8.7 / 8.9. Paired graceful drains lost 0 / 4 / 1, all at the listener-close race 50–150 ms before the first refusal. Evidence: `experiments/results/h4_abrupt_summary.json`, `raw/`.
- **2026-11-14** — **Teardown and spend report.** `scripts/teardown.py` exports results, deletes only named clusters, writes `experiments/results/spend_report.md`: actual spend **$0.00**; modelled cluster cost $1.82.
- **2026-11-14** — **M5 tooling.** `make verify` (trace hash, fairness, determinism, regression; `--full` re-runs the 30-day baselines and they reproduce exactly), matrix spec + parallel runner, violation-cause taxonomy, bootstrap statistics, figures (a)–(f), `make report`. Instrumentation is bit-identical to the earlier results.
- **2026-11-14** — **Peak-hour model fixed.** `model: peak` did not restrict reclaims to peak hours (only the separate `peak_only` flag did), so I3 replayed I2 (correlated). Fixed before the matrix ran — commit `53d1daf`.

- **2026-11-13** — **G4 graceful drain passed, in-cluster.** kind cluster with 3 pool-labelled workers; svc-od/svc-spot behind one Service with PDB minAvailable=3. An in-cluster load Job drove 50 rps through the Service while a node hosting a spot pod was drained: **3,000 requests, 0 failures**, p95 **24.16 ms**, drain 7.6 s. Evidence: `experiments/results/g4_summary.json`.
- **2026-11-13** — **Methodology correction.** The first drain test used `kubectl port-forward`, which pins one TCP stream to one pod; the drained pod was never on that path, so the zero was meaningless. Re-ran with the load generator inside the cluster against the Service. This is recorded because it is exactly the kind of false positive the protocol is meant to catch.
- **2026-11-13** — **Abrupt-loss test inconclusive.** Force-deleting a spot pod at 50–200 rps produced 0 observed failures: achieved throughput was ~98 rps and endpoint removal is fast, so only a handful of connections were in flight on the killed pod. Reported as a limitation; needs higher load or per-pod pinning.

- **2026-11-13** — **M4 started.** Added the kind topology (1 control plane + 3 workers labelled on-demand/spot-a/spot-b), a FastAPI reference service with a CPU/latency knob and a readiness gate, a fixed-rate aiohttp load generator, and a drain harness that runs load, drains a node mid-flight, and reports failed requests in graceful and abrupt modes. k6 was dropped: its 30 MB download is slower than writing the 80-line generator, and the measurements are the same (p50/p95/p99, failures, achieved rps). — commit `e82cfd8`.

- **2026-11-12** — **G2 passed.** 20 paired seeds at a 65 % discount: P3 costs **$1,942.69 ± 0.26** versus P1's **$2,630.47**, a **26.15 % ± 0.01 pp** reduction, with availability **99.978 % ± 0.0006 pp** versus P1's 99.745 %. Evidence: `experiments/results/g2_comparison.json`.
- **2026-11-12** — **M3 controller works against the real API server.** KWOK cluster (v1.36.1 control plane, 16 CPUs), `HedgedService` CRD, `KwokNodeActuator` creating nodes with correct allocatable capacity. Three injected reclaims were each replaced before the drain; logged capacity stayed at 66.6 vCPU. Fail-static: 21 nodes unchanged after 45 s with the controller killed. Evidence: `experiments/results/controller_demo.log`, `controller_decisions.jsonl`, `decision_sample.jsonl`.
- **2026-11-12** — **Actuator bugs found and fixed in the cluster** (both invisible in simulation): terminating nodes were counted as capacity, and a surplus that was already draining was drained again. The second caused capacity to collapse to zero. This is why T2 exists.
- **2026-11-12** — **kopf timer does not fire against this CRD** on Windows; the shared `ControllerRuntime` is therefore driven by `scripts/run_controller.py` for the demo. The kopf operator remains the deployment path and needs a review when the cluster tier is completed.
- **2026-11-12** — **M2 policy implemented.** Seasonal-naive forecaster (EWMA + P90), closed-form survival allocation, reclaim pre-spin, shape stability. Differential test vs MILP: mean **1.14×**, worst **1.24×** of the optimum. 45 tests passing.
- **2026-11-12** — **Shape-stability finding.** Re-optimising instance shapes every tick produced **180,000 node launches and 93 % availability** (capacity emptied for the 90 s lead time). Holding one shape per run gives 11,500 launches and 99.98 %. Shape stability is now a documented correctness requirement (ADR-0002).
- **2026-11-12** — **PuLP pinned below 4.0.** v4 removes the bundled CBC solver and the classic `LpVariable` API; `listSolvers(onlyAvailable=True)` is empty on a clean install and the solver-plugin build hung on Windows.
- **2026-11-12** — **M1 complete.** Time-stepped engine, cost ledger, Erlang-C/Allen-Cunneen SLO model, interruption models I1–I4. Golden tests: **$4,672.00** continuous, **$5,139.20** discrete. 30-day run ≈ 6 s (19 s with the hedged policy). — commit: `975a769`.
- **2026-11-12** — **Trace finding.** Raw per-minute invocation counts change by 16.6 % minute-to-minute (p99 109 %); feeding that to a controller produces churn no real system shows. Added a 15-minute centred smoothing step before the rank transform (mean jump 2.1 %, p99 17.5 %). Rebuilt trace, hash `7eb8f5f2…`. — evidence: `experiments/traces/README.md`.
- **2026-11-12** — **ADR-0001 revised** after the prototype: a deterministic time-stepped loop replaces SimPy (derived node state, 6 s per 30-day run, trivial determinism). SimPy removed from dependencies. — evidence: `docs/decisions/ADR-0001-simulation-engine.md`.
- **2026-11-12** — **M0 complete.** Price anchors (median **$0.048/vCPU-h** on-demand, **79 %** implied spot discount); 43,200-minute trace from the Azure Functions invocation stream; M0 gate green. — commit: `8ace0c2`.
- **2026-11-12** — Plan approved; environment recon; repo pushed to `Bilal-Ahmad6/spot-hedged-orchestrator` (`3b7c55e`).

## Decisions

| ADR | Decision |
|---|---|
| [0001](decisions/ADR-0001-simulation-engine.md) | Deterministic time-stepped engine (revised from SimPy) |
| [0002](decisions/ADR-0002-allocation-solver.md) | PuLP/CBC for the allocation MILP |
| [0003](decisions/ADR-0003-controller-framework.md) | kopf for the Kubernetes controller |
| [0004](decisions/ADR-0004-fake-cluster.md) | KWOK (+ kind) for control-plane realism |
| [0005](decisions/ADR-0005-discrete-packing-and-headroom.md) | Discrete node packing + drain headroom |
| [0006](decisions/ADR-0006-data-sources.md) | Azure Functions trace + Azure Retail price anchors |

## Validation

| Check | Command | Result |
|---|---|---|
| Environment | `python -m spothedge doctor` | ok — all deps, config parses |
| Lint | `python -m ruff check src tests` | clean |
| Tests | `python -m pytest` | **143 passed** |
| Verify | `make verify` / `make verify-full` | trace, fairness, determinism, regression; 30-day baselines reproduce exactly |
| T3 live elasticity | `scripts/elasticity_experiment.py` | low/normal/peak 20/100/250 rps: **0 failures**, p95 47.25/24.36/19.51 ms, 3→4→6 pods |
| T3 live ops | `scripts/ops_feasibility.py` | graceful drain + rolling restart: **3,000 requests, 0 failures** each |
| T3 assumptions | `scripts/measure_assumptions.py` | image 49.49 MiB, response 2 B body / 154 B wire, startup 4.40 s; pod RSS 43.6 MiB |
| G5 | `make report` on `experiments/runs/m5` | six figures + summary from one command; every failed run classified |
| Golden: continuous P0 | `pytest tests/golden` | **$4,672.00**/month (proposal, exact) |
| Golden: discrete P0 | `pytest tests/golden` | **$5,139.20**/month (11 × 16 vCPU) |
| Determinism | `pytest tests/test_simulation.py` | identical results for identical seeds |
| MILP agreement | `pytest tests/test_milp_agreement.py` | mean 1.14×, worst 1.24× of optimum |
| 30-day runtime | `spothedge sim run` | ≈ 6 s (P0), ≈ 19 s (P3) |
| CI | GitHub Actions `ci` | pending this push |
| Clean clone | fresh `git clone` at `6debaba`, `verify.py` + `pytest` | **PASSED**: verify PASSED, 143 tests passed |
| G2 | 20 paired seeds, P1 vs P3 at 65 % | **PASSED**: −26.15 % ± 0.01 pp cost, +0.023 pp availability |
| Controller vs API | 21 nodes, 3 reclaims | node replaced before drain; capacity constant at 66.6 vCPU |
| Fail-static | kill controller, 45 s | 21 nodes before and after: **PASSED** |

## Deviations

- **ADR-0001 revised:** time-stepped loop instead of SimPy (see the ADR for why).
- **Trace smoothing (15 min)** added after measuring the raw jump distribution. The
  source data and the envelope are unchanged; only sampling noise is removed.
- **Hour-of-day is arbitrary** because the source uses relative timestamps. The
  report will state this; the daily amplitude and weekly pattern are preserved.
- Azure's implied spot discount (79 %) is deeper than the proposal's 65 % base. The
  base stays 65 % for comparability; the sweep covers 40–80 %.
- **P1's target utilisation is 1/1.15 ≈ 87 %**, not the usual 70 %, so that every
  baseline provisions the same 15 % headroom. The 70 % target is a sensitivity case;
  using it in the primary comparison would have made the hedge look better than it is.
- **Primary `q` is 1/6**, the proposal's illustrative loss fraction and the policy's
  own assumption. `q ∈ {1/3, 1/2, 1}` are stress cases that deliberately exceed it.
- **Violation minutes** count a minute when p95 exceeds 150 ms **or** per-minute
  availability falls below 99.9 %. The earlier definition (any failed request)
  over-counted one-request dips.
- **Headroom slice uses 10 seeds** (900 runs), not 20: the protocol's 1,800 was
  arithmetic for 20; the matrix totals 2,820. Its CIs are still ≈ ±0.01 pp.
- **Abrupt kill = `docker kill` of the node**, not a forced pod delete, which is
  graceful in practice (SIGTERM). Stale/refused requests after the death are
  reported separately and never counted as in-flight loss.
- **OpenCost cross-check is offline**: the parser and the 5 % comparison are tested
  against recorded `/assets` responses; no OpenCost ran in kind.
- **A3 uses both halves** of its docs/03 definition (availability and the 43.2-min
  budget); see the 2026-11-15 journal entry.
- **P0 monthly equivalent is $5,139.20** ($5,068.80 × 730/720); this file said $5,138.40
  until 2026-11-29. The JSON and the golden test were always correct.
- **P3 monthly equivalent is $1,969.17** ($1,942.20 × 730/720); $1,969.05 was a
  rounding slip in this file. The recorded JSON was always correct.
- **T2 demo runs the shared runtime directly** (`scripts/run_controller.py`) rather
  than through kopf, whose timer does not fire against the CRD on this Windows
  build. The kopf operator is still the deployment path; this is a test-harness
  substitution, not a change to the policy.
- **T3 live workload demo uses manual pod scaling** (3 → 4 → 6 pods) because
  metrics-server is not installed on the local kind cluster; `kubectl top` was
  unavailable, so pod memory was measured from `/proc/1/status` (RSS) and node CPU
  from `docker stats`. Automatic node-level scaling is demonstrated on KWOK and in
  the simulator.
- **Live T3 measurements vs A2 assumptions:** pod RSS 43.6 MiB (A2 requested
  512 MiB), HTTP response 2 B body / 154 B wire (A2 egress estimate used 2 KB),
  kind start-up 4.40 s (A2 AWS lead time 90 s). Actual cloud spend remains $0.00;
  the live topology's modelled cost is $0.372/h ($271.56/month).

## Asks

| What | Why | Blocking |
|---|---|---|
| GitHub usernames of Amina, Mahnoor, Rabia | collaborator access | no |
| AWS budget/credentials | optional live validation, ≤ US$50 | no |
