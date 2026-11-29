# 07 — Optimisations: from P3 to P3+ (exploratory)

> **Status: exploratory, post-hoc.** Every mechanism here was designed *after*
> the pre-registered M5 results were known (P3 missed H1 at 26 % and A3 at
> 58–60 violation minutes). The pre-registered verdicts for P3 in
> `report/summary.md` **do not change**. This study answers a different
> question: are P3's misses a property of the *hedge* (Eq. 1), or of P3's
> *tuning*? The pre-registered criteria are applied to P3+ for comparison only.
> A confirmatory claim about P3+ would need a fresh pre-registration and new
> seeds.

Reproduce:

```bash
make matrix-optimised      # experiments/configs/optimised.yaml, 800 cells
make report-optimised      # report/optimised/summary.md, figures (g)-(h)
python scripts/milp_gap.py # experiments/results/milp_gap.json
```

P3+ is `HedgedPolicy(**P3_PLUS_OPTIONS)` in `src/spothedge/policy/hedged.py`.
Every mechanism is a switch whose default is P3's behaviour. `make verify`
proves that P0–P3 still reproduce their stored results bit for bit.

---

## 1. Where P3's misses come from

Two numbers from the M5 report explain almost everything:

| Symptom | Diagnosis | Evidence |
|---|---|---|
| 58–60 violation min, **all** `startup_delay` | Capacity is ordered too late for upward ramps. Nodes need 90 s; P3 plans for the P90 at t + 90 s and corrects only once per 60 s tick, so a ramp that steepens inside the window lands ≤ 150 s late. | cause taxonomy (docs/06 section 2) |
| 26 % saving where 30 % was predicted | P3 buys protection twice. The fixed 25 % on-demand floor costs **$152/month** and buys **2** violation minutes (M5 ablation). The static 8 vCPU drain headroom is two 4-vCPU nodes, where one would do. | M5 ablation table |

Two further inefficiencies were measured:
- **Packing.** One 4-vCPU shape loses 0.3 vCPU of system reserve per node
  (7.5 %), and rounds each of three pools up to a whole node.
- **Forecast calibration.** The P90 covers only 79.7 % of minutes.

## 2. Lead-time-aware provisioning (fixes the startup delay)

**Window lookahead.** Capacity ordered at *t* is ready at *t + τ_boot*. The
next decision, at *t + Δ*, can only add capacity that is ready at
*t + Δ + τ_boot*. So the order placed now must cover demand up to that time:

> D_plan(t) = max_{0 ≤ s ≤ τ_boot + Δ} P90(t + s)   (τ_boot = 90 s, Δ = 60 s)

P3 used P90(t + τ_boot) alone. The window also holds capacity through a
forecast dip until the dip can no longer be reversed in time
(`test_window_lookahead_holds_capacity_through_a_forecast_dip`).

**Ramp buffer.** The seasonal-naive forecast copies yesterday's shape, so a
ramp steeper than yesterday's is a forecast miss by construction. The buffer
adds the *observed* upward slope over the time capacity takes to land:

> B_ramp(t) = max(0, (D(t) − D(t − k)) / k) · (τ_boot + Δ),   k = 5 min

It is zero on flat or falling demand, so it costs nothing at night.

**Effect** (tuning sweep, seed 1, I2, 65 %): violation minutes 58 → 26, cost
+$45 per month. The window alone gives 50 minutes and the ramp buffer alone 40; the
mechanisms address different failure shapes.

## 3. Cheaper protection: stress floor and dynamic drain headroom

**Stress-survival floor (replaces the 25 % floor).** P3 sizes the mix from two
constraints:
- survival: `C_od + (1 − q) C_s ≥ E`, where E = D(1 + h) + buffers;
- floor: `C_od ≥ 0.25 E`.

The floor exists to survive losses worse than the assumed q, but a fraction of
E is the wrong unit for that risk. P3+ states the risk directly, as a second
survival constraint at a stress loss q_s with no headroom:

> C_od + (1 − q) C_s ≥ E          (assumed loss, with headroom)
> C_od + (1 − q_s) C_s ≥ D        (stress loss q_s = 1/3, demand only)
> C_od ≥ floor_vcpu (8), C_s ≤ share cap

For a given C_s, the cheapest C_od is the maximum of the three lower bounds.
The cost is therefore convex and piecewise linear in C_s, and its minimum lies
at one of at most five breakpoints, which `HedgedPolicy._stress_mix` evaluates
exactly. `test_stress_mix_is_at_least_as_good_as_brute_force` checks this
against a 99,001-point grid.

At the reference point (q = 1/6, 65 % discount), P3's 25 % floor implicitly
survived a stress loss of about q_s ≈ 0.34. The explicit constraint at
q_s = 1/3 keeps that protection, but it binds only when the stress case
actually needs on-demand capacity.

**Dynamic drain headroom.** Drain headroom covers the gap between a reclaimed
node draining and its replacement becoming ready. The replacement is ordered
at the latest one tick after the notice, so:

> notice ≥ Δ + τ_boot + τ_drain   ⇒   no headroom is needed
> otherwise                       ⇒   one node of the held shape

With a 120 s notice and Δ + τ_boot + τ_drain = 170 s, P3+ keeps one node
(3.7 or 7.7 vCPU) instead of the static 8 vCPU. With a 30 s notice
(Azure/GCP) it keeps one node too. With a 10-minute notice it keeps none.

On P3's 4-vCPU shape this saves $77 a month for +13 violation minutes. Inside
P3+ (8-vCPU bulk nodes) one node *is* about 8 vCPU, so the mechanism is
neutral there (section 7.3).

## 4. Price awareness and the break-even discount

Replacing x vCPU of on-demand by spot needs x / (1 − q) of spot to survive the
same loss. With p_od the on-demand price and p_s the spot price, spot is
cheaper iff

> p_s / (1 − q) < p_od   ⇔   d = 1 − p_s / p_od > q

so the **break-even discount is q** (1/6 at the reference point), independent
of demand. The expression `1 − (D − C_od) / C_s` proposed in the task brief is
not a discount; it is the fraction of spot that may be lost before demand is
uncovered. It is logged as part of the survival slack, not as a price
threshold.

P3 compares the *configured* discount with q once. P3+ (`price_aware`) uses the
*current* spot price, `ctx.spot_price_multiplier`, so a spike above break-even
switches it to all on-demand until the price recovers
(`test_price_aware_policy_drops_spot_above_break_even`). Every decision record
carries `spotDiscount` and `breakEvenDiscount`.

In the volatile slice (±20 % around a 35 % price), the price never comes near
break-even. Price awareness therefore changes nothing there, which is the
honest result: at these discounts the hedge's choice is robust to price noise.

## 5. Packing: mixed shapes and make-before-break

**Mixed shapes.** In each pool, P3+ puts the bulk on 8-vCPU nodes (3.75 %
system reserve) and the remainder on 2-vCPU nodes. It rounds up to one more
8-vCPU node whenever the 2-vCPU nodes would cost as much. Against the exact
MILP with the same constraints (`scripts/milp_gap.py`, 300 random scenarios,
`experiments/results/milp_gap.json`):

| Packing | Mean cost / MILP | Median | p95 | Worst |
|---|---|---|---|---|
| P3, one 4-vCPU shape | 1.125× | 1.109× | 1.222× | 1.311× |
| **P3+, 8 + 2 vCPU** | **1.063×** | 1.048× | 1.149× | 1.208× |

Mixed shapes close about half of the gap to the optimum. Running the MILP
itself every tick was rejected: it re-optimises the shape and reproduces the
180,000-launch failure documented in `hedged.py`.

**Make-before-break.** Mixed shapes alone *raised* violation minutes from 58 to
183. When the remainder grows past one base node, the replan swaps several
small nodes for one large one, and the reconciler drained the small nodes
before the large one had booted. P3+ never shrinks a pool while capacity
planned for that pool is still booting. The cost is a few node-minutes of
overlap; the result is 79 violation minutes on its own, and 29–32 in
combination.

## 6. What did not pay

| Mechanism | Result | Why |
|---|---|---|
| **Conformal P90 (plain)** | coverage 79.7 % → 88 %, but violation min 58 → 129 and +$90 | A constant margin over-provisions at night and under-provisions on ramps, where errors are largest. |
| **Conformal P90 (normalised by σ)** | coverage 88.8 %, violation min 58 → 32, **+$114** | It works as calibration, but on top of the lead-time mechanisms it adds cost and no reliability (34 vs 32 min). It is kept as an option (`conformal=True`) and left out of P3+. |
| **Adaptive q** | +$21, −13 min | The realised q equals the assumed q in these scenarios, so the estimate can only rise (it never drops below the configured q). It is useful when the real q is unknown; it is kept as an option. |
| **Wider hysteresis** (scale-down band 1.3, cooldown 30 min) | launches −14 %, **+$75** | Each avoided launch saves about 90 s of billed boot time (≈ $0.002), far less than the idle capacity the wider band keeps. Churn here is cheap; idle capacity is not. |

**Churn, honestly.** P3+ launches *more* nodes than P3 (about 13,000 against
11,000 a month), because the 2-vCPU remainder nodes come and go. At 90 s of
billed boot per launch that is under $10 a month. A minimum node lifetime was
not implemented: the policy plans counts, not node identities, so a minimum
lifetime belongs in the reconciler (`NodePool.ensure` or the KWOK actuator).
That is future work.

## 7. Results (800 cells, 30 days each)

The study has 800 cells and 0 errors (`experiments/configs/optimised.yaml`).
Seeds 1–10 are shared with M5, and the P1 and P3 cells reproduce their M5
values exactly. The full tables are in `report/optimised/summary.md`.

### 7.1 The pre-registered criteria, applied to P3+

| Criterion (docs/03) | P3 (pre-registered) | P3+ (exploratory) |
|---|---|---|
| **H1**: saving vs P1 ≥ 30 % at a 65 % discount (CI lower bound, every scenario) | **no**: 26.05–26.14 % | **yes**: 32.08–32.13 % (CI lower bound ≥ 32.06 %) |
| **A3**: ≥ 99.9 % availability **and** ≤ 43.2 violation min (I1, I2, q ≤ 1/2) | **no**: 99.98 %, 58–60 min | **yes**: 99.995 %, 28–32 min (worst seed 33) |
| Discount where the mean saving reaches 30 % | 68.3–68.4 % | **63.3–63.4 %** |

These are **not** verdicts on H1 and A3. P3+ was tuned on seed 1 of the same
trace, and seeds 1–10 are reused here. What the table shows is that the
misses were a matter of tuning and not of Eq. (1). Both targets are reachable
with the same hedge, the same h = 0.15, the same assumed q = 1/6 and the same
prices.

### 7.2 Cost and reliability at the base point (65 %, 10 seeds)

| Scenario | Policy | Monthly cost | Availability (worst) | Violation min (worst) | Launches |
|---|---|---|---|---|---|
| I2 correlated | P1 | $2,667 | 99.745 % | 1,224 | 2,735 |
| | P3 | $1,972 | 99.980 % | 58 (58) | 11,023 |
| | **P3+** | **$1,810** | **99.995 %** | **31 (32)** | 13,042 |
| I1 independent | P3 | $1,970 | 99.978 % (99.976 %) | 60 (63) | 11,478 |
| | **P3+** | **$1,811** | **99.995 % (99.994 %)** | **28 (30)** | 13,313 |

P3+ is cheaper **and** more reliable than P3 in every scenario and at every
discount: savings rise from −3…44 % to 0.5…51 %, and figure (g) shows the
whole curve. All remaining violation minutes are `startup_delay`.

### 7.3 Which mechanism buys what (ablation, I2, 65 %, paired by seed)

Remove one mechanism from P3+:

| Removed | Δ cost / month | Δ violation min | Δ launches | Reading |
|---|---|---|---|---|
| stress floor (back to the 25 % floor) | **+$143** | −2 | +546 | The whole cost gain. It costs 2 minutes. |
| make-before-break | −$30 | **+21** | **+7,424** | Essential once shapes are mixed. |
| ramp buffer | −$33 | **+18** | −798 | The largest single reliability gain. |
| window lookahead | −$14 | **+16** | +369 | Cheap reliability. |
| mixed shapes (back to one 4-vCPU shape) | +$18 | +13 | −1,163 | Cheaper **and** more reliable: 8-vCPU bulk nodes ramp in larger steps. |
| dynamic drain headroom | +$4 | **−8** | +4 | **Neutral to slightly harmful in P3+.** With 8-vCPU nodes, "one node" (7.7 vCPU) is the static 8 vCPU. It saved $77 on 4-vCPU P3 (section 3), not here. A confirmatory P3+ should drop it. |

### 7.4 Robustness

**Losses beyond the assumed q** (I2; P3+ assumes q = 1/6 and stresses at 1/3):

| Realised q | Notice | P3 viol. min / lost requests | P3+ viol. min / lost requests |
|---|---|---|---|
| 1/3 | 120 s | 58 / 0 | 31 / 0 |
| 1/2 | 120 s | 59 / 0 | 32 / 0 |
| 1/2 | **0 s** | 69 / 293 | **44** / **394** |
| 1 | **0 s** | 84 / 594 | 59 / 728 |

With any notice ≥ 30 s, P3+ stays inside the budget even when the whole spot
fleet is lost (q = 1): 33 min, and 0 requests lost in flight. The weak spot is
**abrupt** loss. With 0 s notice, P3+ loses about 35 % more in-flight requests
than P3, because the lower floor leaves less on-demand capacity to absorb the
shock. (An earlier version blamed the 8-vCPU node size; section 10 tested
4-vCPU spot nodes and refuted that: an abrupt reclaim removes a fraction of
spot *capacity*, so the loss tracks the spot share, not the node size.) At
q = 1/2 with 0 s notice, P3+ is just over the budget at 44 min. That case is
outside A3, which assumes the 120 s notice, but it is the honest price of the
cheaper floor. A deployment on a provider with very short notices should use
`stress_q = 1/2` (about +$545 a month: 11.7 % saving in the sweep) or 4-vCPU
nodes.

**Demand-trace uncertainty** (I2, 65 %, 5 traces × 5 seeds):

| | Saving vs P1 (95 % CI over trace × seed) | Violation min (worst) |
|---|---|---|
| P3 | 26.25 % [26.05, 26.44] | 59 (64) |
| **P3+** | **32.27 % [32.10, 32.44]** | **35 (41)** |

Across the bootstrapped traces the CI widens from ±0.01 to ±0.2 pp, which is
more honest, and P3+'s worst trace (boot1, 41 min) is still inside the
43.2-minute budget. The margin is thin there, and this is the number to watch.

**Volatile prices** (±20 %): P3+ costs $1,812 against P3's $1,970 at 65 %.
Price awareness never triggers, because the spot price never comes near the
break-even (section 4).

### 7.5 Reclaim response and the cost of an interruption

| I2 correlated, 65 % | Notices / events per month | Reschedule mean / max | Recovery mean / p95 / max |
|---|---|---|---|
| P3 | 62 / 13 | 83 s / 150 s | 121 s / 164 s / 186 s |
| P3+ | 51 / 14 | 82 s / 156 s | 126 s / 173 s / 228 s |

Recovery takes about 2 minutes, which is one boot plus up to one tick, and no
reclaim is left unrecovered. **The incremental cost of an interruption is
about $0**: $0.002–0.018 per notice against the same seed with no
interruptions. A replacement node replaces a billed node, so the only extra
cost is the boot–drain overlap. Reclaims cost reliability, not money, which is
why the protection mechanisms matter and the price feed hardly does.

### 7.6 Churn

P3+ launches about 13,000 nodes a month against P3's 11,000, mostly 2-vCPU
remainder nodes. Make-before-break keeps that from becoming 20,000.
At 90 s of billed boot per launch, the extra churn costs under $10 a month.

## 8. Simulator performance

One 30-day P3 run took 38 s on the development laptop (and about 19 s on the
machine used for M5). Three hot spots were rewritten, with bit-identical
output (`make verify` regression cells, `cost_usd` equal to the last bit):

| Change | Where |
|---|---|
| Read yesterday's window in one bounded slice and cache the step offsets, instead of 31 checked `HistoryView` lookups per tick | `forecast/seasonal.py` |
| Memoise node prices and inline the billing-overlap arithmetic | `simulate/ledger.py` |
| Inline the termination and readiness checks in the pool scans | `simulate/nodes.py` |

**Result:** 38 s → 24 s per run (−37 %). The 3 s target from the proposal is
**not** met. The remaining time is spread over the per-tick Python object model:
31 `ForecastPoint`s, the node list scans and the Erlang-C evaluation. Reaching
3 s needs a vectorised engine, with node state in arrays, that is checked
against the current one. The 800-cell study runs in about an hour on 8 threads,
and the full 2,820-cell matrix in about 3–4 hours.

## 9. Multi-trace uncertainty

The M5 matrix uses one trace, so its confidence intervals cover only
interruption randomness. With one trace and common random numbers, P3's
saving CI is ±0.00 %, which overstates certainty. The `traces` slice adds four
**day-block bootstraps** of the reference trace (`trace.day_block_bootstrap`).
Each day of a new trace is a randomly drawn source day of the same kind
(weekday or weekend), so the daily shape, the weekly rhythm and the 40–160 vCPU
envelope are kept, while the day-to-day sequence changes. The
seasonal-naive forecaster depends on exactly that sequence. The pooled CI over
trace × seed pairs then covers demand variability too.

This is weaker than a second real trace (it cannot create new daily shapes).
It is the strongest variation available without the 305 MB raw Azure
download, which is not in the repository.

## 10. Phase 1: tuning P3+ for the confirmatory run (P3+ v2)

**Goal.** Close the margins docs/07 left thin (the worst trace at 41 of 43.2
violation minutes, 44 min at q = 1/2 with 0 s notice) before the
pre-registered confirmatory run. **Development set only:** seeds 1–10, the
azure trace and boot1–4. Fresh seeds and fresh bootstraps are reserved for the
confirmatory run. Spec: `experiments/configs/phase1-dev.yaml`, 660 cells,
0 errors. Every comparison is paired by seed against P3+ (`plus-full`), whose
cells reproduce sections 7.2–7.4 exactly.

New switches (defaults reproduce P3 and P3+ bit for bit): `spot_base_vcpu`
(bulk shape for the spot pools), `ramp_gain`, `lookahead_extra_seconds`.

### 10.1 One change at a time (65 %, 10 seeds)

| Variant | Δ $/month | Δ violation min (I2 / I1) | Δ launches | Verdict |
|---|---|---|---|---|
| no dynamic drain headroom | +5 | −8.2 / −3.3 | 0 | keep (as section 7.3 predicted) |
| ramp window 5 → 3 min | +7 | −11.0 / −7.4 | +200 | keep |
| lookahead +60 s | +10 | −5.9 / −2.3 | −100 | marginal |
| lookahead +120 s | +22 | −12.1 / −5.8 | 0 | dominated |
| ramp gain 1.5 | +21 | −7.6 / −5.4 | +300 | dominated |
| ramp gain 2.0 | +47 | −16.2 / −12.3 | +1,000 | too expensive |
| scale-up band 0.95 → 1.0 | 0 | 0 / 0 | 0 | no effect |
| 4-vCPU spot nodes | +24 | +0.8 / +5.3 | +2,000 | **rejected** |

**4-vCPU spot nodes do not reduce abrupt loss.** At q = 1 with 0 s notice
they lose *more* in-flight requests (822 vs 728). A correlated reclaim
removes a fraction of spot capacity whatever the node size, so in-flight loss
tracks the spot share. Section 7.4's original explanation is corrected above.

### 10.2 Combinations (10 seeds; I1 / I2 / I3)

| Variant | $/month | Saving vs P1 | Violation min (worst seed) | Launches |
|---|---|---|---|---|
| P3+ | 1,810 | 32.1 % | 28–31 (32) | 13.0 k |
| c1: no dyn. drain + 3-min window | 1,822 | 31.7 % | 19–20 (22) | 13.3 k |
| c2: c1 + lookahead 60 s | 1,831 | 31.3 % | 17 (19) | 13.3 k |
| **c4: no dyn. drain + 2-min window** | **1,832** | **31.3 %** | **6–8 (12)** | 13.9 k |
| c6: no dyn. drain + 1-min window | 1,846 | 30.8 % | 10 (12) | 14.5 k |
| c1 + 30-min scale-down cooldown | 1,918 | 28.1 % | 12–15 (18) | **9.5 k** |

The window is an interior optimum: 1 minute is noisier *and* dearer than 2, so
the gain is not the end of a "shorter is always better" trend. The longer
cooldown removes 3,500 launches but costs $107/month against under $10/month
of churn cost (section 7.6); **churn is reported, not traded for cost.**

### 10.3 Robustness of c4 on the development set

| | P3+ | c4 |
|---|---|---|
| Worst trace (5 traces × 5 seeds), violation min | 41 (boot1) | **24** (boot4) |
| Lowest saving across traces | 31.5 % | **30.7 %** (boot1) |
| q = 1/2, 0 s notice: violation min (worst) | 44 (46) | **19** (23) |
| q = 1/2, 0 s notice: lost in flight | 394 | 416 |

c4's advantage shrinks on the bootstraps (6 → 17–24 min), so part of the
gain is specific to the azure trace; the worst case still keeps 19 min of
budget. The price is the cost margin: 0.7 pp above 30 % on the worst
bootstrap. H1 is judged on the azure trace (31.3 %, CI ±0.01 pp), so the
confirmatory pre-registration keeps it there and reports traces as robustness.

**Frozen as P3+ v2** (`P3_PLUS_V2_OPTIONS`, policy key `p3plus2`) = P3+ with
`dynamic_drain_headroom: false` and `ramp_window_minutes: 2`. A 30-day run of
`p3plus2` is bit-identical to the c4 cell it was tuned on. It is still
**exploratory** until the confirmatory run on fresh seeds and traces.
