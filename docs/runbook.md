# Operator runbook

How to deploy, run, read, override, recover and tear down the spot-hedged
controller. Every command is run from the repository root. Python commands use
the project virtualenv (`make setup` creates it). The cluster commands need
Docker plus `kind`, `kwokctl`, `kubectl` and, for OpenCost, `helm`.

| Section | When you need it |
|---|---|
| [1. Local checks](#1-local-checks-no-cluster) | before anything else, and in CI |
| [2. Control plane on KWOK (T2)](#2-control-plane-on-kwok-t2) | controller demo, G3 soak |
| [3. Data plane on kind (T3)](#3-data-plane-on-kind-t3) | real pods, drain tests, observability |
| [4. Normal operation and decision logs](#4-normal-operation-and-reading-decision-logs) | every run |
| [5. Manual on-demand override](#5-manual-on-demand-override) | incidents |
| [6. Fail-static behaviour](#6-fail-static-behaviour) | when something upstream breaks |
| [7. Teardown and spend export](#7-teardown-and-spend-export) | end of every session |

---

## 1. Local checks (no cluster)

```bash
make setup                 # virtualenv + editable install with dev extras
make test                  # unit, property and replay tests
make verify                # trace hash, fairness, determinism, regression (A1)
make matrix && make report # pre-registered M5 matrix and report/summary.md
make matrix-optimised && make report-optimised   # exploratory P3+ study (docs/07)
```

`make verify` must say `verify: PASSED` before any result is quoted. It
re-simulates short fixed cells and compares them with
`experiments/expected/verify_cells.json`.

---

## 2. Control plane on KWOK (T2)

KWOK runs a real API server and scheduler without kubelets. Nodes are fake, so
the controller can launch and delete them in milliseconds.

```bash
kwokctl create cluster --name spot --enable-metrics-server \
    --config deploy/kwok/metrics-usage.yaml
kubectl apply -f deploy/controller/crd-and-cr.yaml    # HedgedService CRD + example CR
```

Run the controller loop from the laptop. This is the demo path; the kopf
operator in `src/spothedge/controller/operator.py` is the in-cluster path.

```bash
python scripts/run_controller.py --policy p3 --time-scale 60 --interval 10 \
    --metrics-port 9102
```

| Flag | Meaning |
|---|---|
| `--policy p3` / `p3plus` / `p1` | pre-registered hedge / optimised hedge (docs/07) / baseline |
| `--time-scale 60` | 1 s of wall clock = 1 min of trace |
| `--metrics-port 9102` | Prometheus `/metrics` for the dashboards (0 = off) |
| `--override-file` | JSON file re-read every tick, see section 5 |

Inject a reclaim notice (the controller replaces the node before draining it):

```bash
python scripts/inject_reclaim.py --pool spot-a --notice 120
python scripts/inject_reclaim.py --pool spot-b --abrupt      # 0 s notice: node deleted
```

**Gate G3 soak** (2 h, 3 reclaims, a demand-source outage, every record
audited and replayed):

```bash
python scripts/soak_kwok.py --duration 7200 --reclaims 3 --outage 600:1260
# -> experiments/results/g3_soak_summary.json, exit 0 = G3 passed
```

---

## 3. Data plane on kind (T3)

```bash
kind create cluster --config deploy/kind/cluster.yaml          # 1 control plane + 3 workers
docker build -t spothedge-app:dev deploy/kind/app
kind load docker-image spothedge-app:dev --name dataplane
kubectl apply -f deploy/kind/app.yaml                          # svc-od, svc-spot, Service, PDB
kubectl rollout status deploy/svc-od deploy/svc-spot
```

**Observability stack.** Prometheus and Grafana are installed with kustomize,
OpenCost with Helm:

```bash
python scripts/build_dashboards.py                             # regenerate dashboard JSON
kubectl apply -k deploy/observability
helm repo add opencost https://opencost.github.io/opencost-helm-chart
helm install opencost opencost/opencost --version 1.42.3 \
    --namespace opencost --create-namespace -f deploy/observability/opencost-values.yaml
kubectl -n monitoring port-forward svc/grafana 3000:3000        # http://localhost:3000
kubectl -n monitoring port-forward svc/prometheus 9090:9090
```

Grafana's `spothedge` folder holds three dashboards:

| Dashboard | Answers |
|---|---|
| **Cost** | What does the plan cost per hour and per month, and does OpenCost agree? What is the spot share? Is the discount above break-even? |
| **SLO / latency** | p95 and availability per minute against 150 ms and 99.9 %; violation minutes over 30 days against the 43.2 budget; demand against capacity |
| **Spot interruptions** | Reclaim notices, capacity under notice, Eq. (1) survival slack, churn, decisions by reason, and whether the override is active |

The **cost cross-check** compares the controller's ledger with OpenCost and
must agree within 5 %:

```bash
kubectl -n opencost port-forward svc/opencost 9003:9003
python scripts/opencost_crosscheck.py --opencost http://localhost:9003
```

**Drain and abrupt-loss tests** (H4 / G4):

```bash
python scripts/drain_test.py --node dataplane-worker2 --seconds 90            # graceful
python scripts/abrupt_loss_test.py --method node-kill --rps 200 --seconds 60 --kill-at 25 \
    --cpu-ms 2 --sleep-ms 150 --restore            # docker kill, then restart the worker
```

---

## 4. Normal operation and reading decision logs

The controller writes one JSON line per tick to `--log`, which defaults to
`experiments/runs/controller/decisions.jsonl`. In cluster it writes to
`/var/log/spothedge/decisions.jsonl`. The schema is described in docs/02
section 5.2.

**What a healthy tick looks like:**

```bash
tail -n 1 experiments/runs/controller/decisions.jsonl | python -m json.tool
```

| Field | Healthy value | If not |
|---|---|---|
| `reason` | `COST_MIN_SUBJECT_TO_SURVIVAL` or `HOLD_WITHIN_BAND` | `DEGRADED_FAIL_STATIC`: see section 6. `MANUAL_OVERRIDE_*`: someone set the override. |
| `constraints.status` | `SATISFIED` | `VIOLATED`: the plan cannot survive a loss of q; check `maxNodes` |
| `constraints.survivalSlack` | ≥ 0 (vCPU) | negative means a loss of q would eat into headroom h |
| `constraints.survivalSlackCurrent` | ≥ 0 most of the time | briefly negative while new nodes boot |
| `constraints.spotDiscount` vs `breakEvenDiscount` | discount > break-even (= q) | otherwise the hedge buys no spot (`SPOT_BELOW_BREAK_EVEN`) |
| `plan.nodeMix.spotShare` | ≤ `maxSpotShare` (0.85) | — |
| `inputs.degraded` | absent | present: the demand source is failing |

**One-liners:**

```bash
# reasons over the run
python -c "import json,collections;print(collections.Counter(json.loads(l)['reason'] for l in open('experiments/runs/controller/decisions.jsonl')))"
# ticks with negative survival slack
python -c "import json;print([r['tick'] for r in map(json.loads,open('experiments/runs/controller/decisions.jsonl')) if r['constraints'].get('survivalSlack',0)<0])"
```

**Audit a log by replaying it** (H5 / A5). Every record must reproduce its plan
exactly:

```bash
python -m spothedge replay --log experiments/runs/controller/decisions.jsonl --config configs/base.yaml
# replayed 1000 records: 1000 identical, 0 mismatches
```

A replay against a different config is refused (`configDigest` mismatch).
Replay with the config the controller actually ran with.

---

## 5. Manual on-demand override

Use the override during an incident when spot capacity must not be trusted.
Examples: a regional reclaim storm, a broken notice feed, or an SLO burn you
need to stop now. While the override is active:

- the controller still runs the policy every tick, so its state stays warm;
- it replaces the plan with an **all-on-demand plan of at least the same
  capacity**, never less than the policy's effective demand;
- the reconcile drains every spot node gracefully;
- every record says `reason: MANUAL_OVERRIDE_FORCE_ON_DEMAND`, carries
  `override.reason`, and keeps the policy's own plan in `plan.policyNodes`;
- `spothedge_override_force_on_demand` is 1, and the Grafana dashboards
  annotate the toggle.

**In cluster (kopf operator):**

```bash
kubectl patch hedgedservice checkout-api --type merge \
    -p '{"spec":{"manualOverride":{"forceOnDemand":true,"reason":"INC-123 reclaim storm eastus"}}}'
kubectl get hedgedservice checkout-api -o jsonpath='{.status.reason}{"\n"}'   # confirm
# ...after the incident:
kubectl patch hedgedservice checkout-api --type merge \
    -p '{"spec":{"manualOverride":{"forceOnDemand":false,"reason":""}}}'
```

**With `scripts/run_controller.py`:** write the override file. It is re-read
every tick, so no restart is needed:

```bash
echo '{"forceOnDemand": true, "reason": "INC-123"}' > experiments/runs/controller/override.json
echo '{"forceOnDemand": false}'                     > experiments/runs/controller/override.json
# or start with --force-on-demand --override-reason "INC-123"
```

**Expected cost.** The cluster runs at on-demand price for as long as the
override is on. At the reference workload that is P1-like cost, about $2,667
per month, against about $1,972 for P3. Turning the override off returns to
the hedge on the next tick. New spot nodes then need their lead time, about
90 s, before they are ready.

---

## 6. Fail-static behaviour

The rule (docs/02 section 10): **when the controller cannot decide safely, it
touches nothing.** The workload keeps its current nodes.

| Situation | What the controller does | Record |
|---|---|---|
| Demand source fails, last good value ≤ 5 min old | keeps deciding on the last good value | normal reason, `inputs.degraded = DEMAND_LAST_VALUE: …` |
| Demand source fails, last good value > 5 min old (or none) | **freezes**: no launch, no drain | `reason: DEGRADED_FAIL_STATIC`, `inputs.degraded = DEMAND_STALE_…s` |
| The policy raises | restores the policy's state, freezes | `DEGRADED_FAIL_STATIC`, `inputs.degraded = POLICY_ERROR: …` |
| Controller pod dies | nothing actuates; nodes and pods keep running | no records until it restarts |

Recovery is automatic. The first tick with a good demand value decides
normally again. To find degraded periods:

```bash
python -c "import json;[print(r['tick'],r['inputs'].get('degraded')) for r in map(json.loads,open('experiments/runs/controller/decisions.jsonl')) if r['inputs'].get('degraded')]"
```

Reclaims that arrive while the controller is frozen still reach their
deadline, and the provider removes the node. So a long freeze during a reclaim
storm is exactly the case for the section 5 override.

---

## 7. Teardown and spend export

Run this at the end of every cluster session. `teardown.py` prints a plan
unless `--yes` is given, and it only deletes clusters you name:

```bash
python scripts/teardown.py --cluster kind:dataplane --cluster kwok:spot          # dry run
python scripts/teardown.py --cluster kind:dataplane --cluster kwok:spot --yes    # do it
```

The steps are:
1. stop the load generators;
2. export the decision logs and cluster state to `experiments/exports/<timestamp>/`;
3. drain the managed nodes;
4. delete the named clusters;
5. write `experiments/results/spend_report.{json,md}`: money actually paid ($0
   locally), the modelled cost of the cluster time, and the simulated monthly
   costs.

If a cloud run (T4) happened, record the bill:

```bash
python scripts/teardown.py --cloud-spend-usd 12.40 --cloud-note "T4, 2x2h, AWS bill"
```

Check that nothing is left:

```bash
kind get clusters; kwokctl get clusters; docker ps --filter name=dataplane
```
