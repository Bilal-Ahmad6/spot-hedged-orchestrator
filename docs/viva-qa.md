# Viva / demo Q&A bank

Short, evidence-backed answers to the questions most likely to come up. Numbers are
the committed ones; see `docs/08-final-delivery.md` for the full evidence map.

## Problem and contribution

**What problem are you solving?**
Spot instances are much cheaper than on-demand but can be reclaimed. A stateless,
latency-sensitive web service must choose how much on-demand and spot capacity to
run so that it survives a correlated spot loss without breaking its p95/availability
SLO.

**What is novel here?**
Not spot/on-demand hedging itself. The contribution is a Kubernetes-local,
per-tick policy with (a) an explicit reclaim-survival inequality
`C_OD + (1-q) C_S >= D(1+h)`, (b) discrete node packing with drain headroom,
(c) a replayable decision record per tick, and (d) fail-static / lifecycle
behaviour.

**What is Eq. (1)?**
On-demand capacity plus the fraction of spot capacity expected to survive a
correlated reclaim (`1-q`) must cover forecast demand plus headroom `h`. With the
illustrative 30 vCPU on-demand + 48 vCPU spot and `h=0`, the break-even `q` is 1/6
(~16.7%).

## Results and honesty

**What is the headline cost saving?**
At a 65 % spot discount, P3 costs $1,969.17/month vs P1 on-demand autoscaling
$2,667.01/month: **26.2 % lower** (20-seed paired: 26.15 % ± 0.01 pp). P3 also has
higher request-weighted availability (99.978 % vs 99.745 %) and far fewer violation
minutes (58–60 vs 1,224).

**Assignment 1 estimated 33.1 % — why is it now 26.2 %?**
A1 used a continuous model with no headroom and a 70-vCPU autoscaled baseline
($2,044). The implementation uses discrete 4-vCPU nodes with 0.3 vCPU overhead,
drain headroom, and a fair P1 baseline with the same 15 % headroom ($2,667.01).
The 30 % saving target is reached at a **68.4 %** discount (A1 predicted ~61 %).
This was pre-registered as H2 and is reported as a finding, not hidden.

**Does P3 meet the SLO?**
Availability 99.978 % meets the 99.9 % request-weighted target, but **A3 fails**:
58–60 SLO-violation minutes/month exceed the 43.2-minute budget (a violation minute
is p95 > 150 ms or per-minute availability < 99.9 %). The exploratory P3+ v2
variant reaches 6–8 violation minutes but has not had its confirmatory run.

**What is P3+ v2?**
Exploratory post-hoc optimisations: lead-time-aware provisioning, ramp buffer,
stress-survival floor, mixed 8+2 vCPU shapes, price awareness. Development-set
result: $1,832/month, 31.3 % saving, 6–8 violation minutes. Labelled exploratory;
the pre-registered P3 verdicts stand.

**What is the weakest number?**
P3 churn: ~11,499 node launches/month vs ~2,773 for P1 (about 4×). It is reported
as the main cost/operational weakness; a cooldown reduces launches by ~27 % but
costs ~$107/month.

**Is P2 cheaper?**
Yes ($1,534/month), but it sits below 99.9 % availability and has ~302 violation
minutes; it is the Pareto trade-off, not a free win.

## Live system

**What did you actually deploy and measure?**
T2: controller runtime against KWOK (real API server/scheduler, fake nodes) —
2 h soak: 719/719 records, 3/3 reclaims drained, 682/682 replays identical, 37
fail-static ticks. T3: kind cluster with real pods — low/normal/peak 20/100/250 rps,
0 failures, p95 47.25/24.36/19.51 ms; graceful drain and rolling restart each 3,000
requests with 0 failures.

**Why is the p95 at low load higher than at peak?**
At 20 rps, 20 workers each send only 1 request/s and open a fresh connection per
request, so connection/setup overhead dominates the small sample. At 100–250 rps
the measured p95 is 24.4 / 19.5 ms. All are well below the 150 ms SLO.

**Does a graceful drain lose requests?**
In the main drain test: 0/3,000 requests lost with PDB minAvailable=3, preStop
sleep 5 s and readiness probes. In the paired abrupt-loss control there was a small
listener-close race (0/4/1 requests across runs), so we do not claim literally zero
in every run; the planned drain is effectively zero-loss.

**What happens on an abrupt kill?**
Killing the kind node container (0 s notice) lost 10 in-flight requests in each of
three runs, against Little's-law predictions of 7.8–8.9. The loss is non-zero and
predictable, which is why the design keeps an on-demand floor and drain headroom.

**How does the controller react to a reclaim notice?**
`scripts/inject_reclaim.py` marks the node with a deadline. The policy sees the
pending deficit, launches replacement capacity before the drain deadline, and the
actuator drains the node gracefully. Fresh demo: 12 ticks, capacity constant at
77.7 vCPU, 3 replacement nodes launched.

**What is fail-static?**
If telemetry is stale > 5 min or the policy raises, the controller freezes the
node set instead of making a potentially destructive change. During the soak's
demand-source outage it froze for 37 ticks with nodes unchanged; recovery is
automatic on the next good value.

**What is the manual override?**
`spec.manualOverride.forceOnDemand` (or `--override-file` / `--force-on-demand`)
replaces the plan with all-on-demand capacity of at least the same size, drains
spot nodes gracefully, and logs `MANUAL_OVERRIDE_FORCE_ON_DEMAND`.

**Can decisions be replayed?**
Yes. Decision records (schema 1.1) contain inputs, Eq. (1) terms, prices, plan,
reason and policy state. Replay reproduced 1,000/1,000 records for P3, P3+ and P1,
and 682/682 active records in the soak.

**Why not run on real AWS EKS/Karpenter?**
The optional T4 live run (≤ $50) was not attempted; actual cloud spend is $0.00.
The Karpenter NodeClaim actuator and EventBridge/SQS consumer are implemented and
unit-tested, but not validated against live AWS. All cloud costs are modelled from
published list prices.

**What did you measure about your assumptions?**
On kind: pod RSS **43.6 MiB** (A2 assumed 512 MiB), HTTP response **2 B body /
154 B wire** (A2 egress estimate used 2 KB), image **49.49 MiB**, scale-to-ready
**4.40 s** (AWS lead time assumed 90 s). So A2's memory and egress estimates are
conservative for this tiny reference API; live 3-worker topology cost is modelled
at $0.372/h ($271.56/month), actual spend $0.

## Economics

**Customer economics?**
P3 all-in $4,028.03/month vs P1 $4,345.16 → **7.3 % net saving** ($317.13/month)
at 65 % discount; all-in break-even discount is **52.1 %** (compute-only 16.7 %).
Cost per million requests: $1.09 vs $1.18; by regime P3: low $1.41, normal $1.11,
peak $0.82.

**Vendor economics?**
Recommended hybrid pricing: **$99/cluster/month + 15 % of verified savings**
($203.68/reference customer). Break-even at **32 reference-sized clusters**
(19 at double size); vendor margin 15.4 % at 40 customers, 51.8 % at 120; payback
about 10 months. A1's 20 % savings-share model broke even only at 56 customers.

**Provider economics?**
For a 10,000-vCPU pool, monetising idle capacity via spot raises provider profit
by roughly 5.5–9.2 % across low/normal/peak utilisation, while the provider stays
profitable if fewer than 31.6 % of spot users would otherwise have bought
on-demand.

## Limitations and next steps

**What are the main limitations?**
No live AWS run; A3 violation-minute failure for P3; P3+ v2 exploratory; T3 on a
4-node laptop kind cluster with manual pod scaling and no metrics-server; live
OpenCost/Prometheus/Grafana stack not deployed (offline parser/manifests only);
kopf timer does not fire on this Windows build so the demo uses
`scripts/run_controller.py` driving the same runtime; P4 oracle not implemented.

**What would you do with more time?**
1. Run the pre-registered confirmatory P3+ v2 experiment (`docs/08` missing) on
   fresh seeds and bootstrapped traces.
2. Run the observability stack on kind with live OpenCost and cross-check cost.
3. Attempt the bounded live AWS T4 run to validate Karpenter/SQS end to end.
4. Reduce node churn (cooldown/hysteresis) and improve forecast P90 coverage
   (currently 79.7 % vs 90 % target).
