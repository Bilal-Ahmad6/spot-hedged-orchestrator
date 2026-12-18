# Spot-Hedged Elastic Orchestrator

Implementation workspace for **SE-315 Cloud Computing — Track A: "Spot-Hedged Elastic Orchestrator"**.

Team: Amina Nauman (505389), Bilal Ahmad (501603), Mahnoor Amjad (503202), Rabia Ashfaq (501656).

This folder contains the research, the plan, and the working implementation. Live status:
**[docs/PROGRESS.md](docs/PROGRESS.md)** (updated with the work, not separately).

| Doc | What it is |
|---|---|
| [docs/01-research-digest.md](docs/01-research-digest.md) | Verified facts, prior art, tooling evaluation, and what each finding changes in our design |
| [docs/02-architecture.md](docs/02-architecture.md) | Testbed tiers, components, CRD, decision record, algorithms, cost/SLO models, failure behaviour |
| [docs/03-experiment-protocol.md](docs/03-experiment-protocol.md) | Baselines, traces, interruption models, metrics, run matrix, fairness rules, acceptance criteria |
| [docs/04-timeline.md](docs/04-timeline.md) | Milestone plan, scope ladder, gates, ownership, effort budget, risk register |
| [docs/05-backlog.md](docs/05-backlog.md) | Epics and tickets with estimates and definitions of done |
| [docs/06-observability.md](docs/06-observability.md) | Metric definitions, failure taxonomy, evaluation methodology and how to reproduce every number |
| [docs/07-optimisations.md](docs/07-optimisations.md) | P3+: the post-hoc optimisations (lead-time provisioning, stress floor, mixed shapes...), their maths and measured effect - exploratory, the pre-registered verdicts stand |
| [docs/runbook.md](docs/runbook.md) | Operator runbook: deploy, read decision logs, manual on-demand override, fail-static, teardown |
| [docs/08-final-delivery.md](docs/08-final-delivery.md) | Final Deliverable 3: implementation evidence map, live T3 workload/elasticity and operational-feasibility results, economic validation, demo script, limitations |
| [docs/viva-qa.md](docs/viva-qa.md) | Viva / demo question-and-answer bank with evidence-backed answers |
| [docs/SUBMISSION.md](docs/SUBMISSION.md) | Final submission checklist, demo sequence, numbers to quote and qualification |
| [docs/report/final-report.md](docs/report/final-report.md) | **Comprehensive final report** (HTML: `docs/report/final-report.html`): all matrix stats/figures, live evidence, charts, screenshots, animated GIFs, raw JSON appendix |

## The plan in one page

**What we are building.** A Kubernetes-local control loop that, every 30–60 s, forecasts CPU demand, prices the available spot/on-demand options, and chooses a node mix that minimises cost *subject to an explicit reclaim-survival constraint* — plus a decision log that makes every choice auditable.

**How we prove it without a cloud bill.** Four tiers, each proving a different thing:

| Tier | Technology | Proves | Scale |
|---|---|---|---|
| **T0** Trace & price layer | Azure Functions 2021 trace, price table, synthetic interruption models | Realistic workload + market conditions, reproducible seeds | 30 days, 1-min resolution |
| **T1** Time-stepped simulator | Python (deterministic 1-minute loop; SimPy dropped, see ADR-0001) | Policy comparison, sensitivity, statistics | 30-day run in seconds, 1,000+ runs |
| **T2** Kubernetes control plane | kind + KWOK + fake metrics-server (+ optional Karpenter KWOK provider) | The policy is implementable against the real Kubernetes API, with real scheduler, HPA, eviction and PDB semantics | Hours-long runs, tens of nodes |
| **T3** Data-plane validation | kind + real app + in-cluster aiohttp load generator (k6 dropped) | Real p95, real drain, real "zero lost in-flight requests" evidence | 3–6 nodes, minutes |
| **T4** Optional live cloud | AWS, ≤ US$50 credit | One credential-grade validation of the interruption path | 2 × 2-hour runs |

The simulator produces the headline numbers; the cluster proves they are not fiction; the live run (optional) proves the provider path.

**The single most important research finding.** The proposal's cost model is continuous in vCPU (30 on-demand + 48 spot = $1,366.56/mo). Real nodes are discrete, need ~0.3 vCPU of system overhead, and need one spare node's worth of headroom per pool so that draining does not itself cause an SLO violation. Re-running the same arithmetic with 8-vCPU nodes adds roughly 10–25%. That does **not** invalidate the 30% objective, but it means we must pre-register the discrete-node result and the discount level at which 30% is reachable — otherwise the final report will look like a failure when it is actually the honest answer. See [docs/01](docs/01-research-digest.md#5-what-this-changes-in-our-design) §5.3.

## Running it

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev,k8s]"   # Windows; use .venv/bin on Unix
python -m spothedge doctor                            # environment + config check

python -m spothedge sim run --policy p3 --out experiments/runs/demo
python -m spothedge sim compare --policies p1,p3 --seeds 20 --discount 0.65 \
    --out experiments/runs/g2
```

Reproduce the evaluation (see [docs/06](docs/06-observability.md#6-reproducing-everything)):

```bash
make verify     # or: python verify.py   - trace, fairness, determinism, regression
make matrix     # 2,820 simulated 30-day runs, parallel and resumable
make report     # or: python report.py   - report/summary.md + figures (a)-(f)
make matrix-optimised && make report-optimised   # exploratory P3+ study (docs/07)
```

Cluster tier (Docker required; full procedure in [docs/runbook.md](docs/runbook.md)):

```bash
kwokctl create cluster --name spot --enable-metrics-server \
    --config deploy/kwok/metrics-usage.yaml
python scripts/run_controller.py --time-scale 6 --interval 5 --metrics-port 9102
python scripts/inject_reclaim.py --pool spot-a --notice 60
```

## Team decisions

| Decision | Outcome |
|---|---|
| p95 threshold | **Settled: p95 ≤ 150 ms** at ingress, 1-minute windows (`configs/base.yaml`) |
| Cloud spend | **Laptop-only so far**; the optional ≤ US$50 AWS run (T4) is designed but not attempted |
| Provider model | **AWS** as the modelled provider; Azure Retail Prices API as the free price anchor |
| Scope ceiling | **Tier 3** (core + controller + data plane); M0–M6 done, M7 freeze in progress |

## Where to start

- New to the project? Follow the learning path in `PROJECT_GUIDE.md` (local file, shared directly).
- Current status and next actions: [docs/PROGRESS.md](docs/PROGRESS.md).
