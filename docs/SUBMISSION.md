# Final submission checklist (Deliverable 3)

**Repository:** https://github.com/Bilal-Ahmad6/spot-hedged-orchestrator
**Submission tag:** `v1.0` (initial Deliverable 3 tag at `bcb5777`; later commits on
`main` are additive docs/manifest fixes).
**Comprehensive final report:** `docs/report/final-report.md` (HTML:
`docs/report/final-report.html`) — every matrix stat and figure, live T3 tables and
charts, dashboard screenshot, two animated GIFs, and raw JSON copies.
**Deliverable 3 evidence document:** `docs/08-final-delivery.md`
**Viva / demo Q&A:** `docs/viva-qa.md`
**Assignment 2 PDF:** `Assignment2Cloud_AminaBilalMahnoorRabia.pdf` (separate file)

## Deliverable 3 package (tag `d3-final`)

- **LaTeX report:** `docs/report/main.tex` (figures from `docs/figures/fig01-fig08`,
  each as PDF, SVG and 300-DPI PNG). Compile with `latexmk -pdf main.tex` or on Overleaf.
- **Animated demo dashboard:** `demo/index.html`, a single offline file with the evidence embedded.
- **Fresh evidence:** `evidence/d3_20261218T194052Z/`, with timestamped `run.log` and
  `manifest.json` (commit, SHA-256 of every file): regimes, failover timeline, policy
  hot-swap, controller operations, regenerated A2 economics, and a re-run at published prices.
- **Live evidence with provenance:** `evidence/live_t3_20261218/`, byte-identical copies of
  the live kind/KWOK runs committed on 2026-12-18.
- **Generators:** `scripts/d3_evidence.py`, `scripts/d3_reprice.py`, `scripts/d3_figures.py`.

## What to submit / present

1. **Working prototype and source code:** repository `main` — simulator, controller
   runtime/operator, Karpenter/SQS adapters, kind data plane, UI, manifests.
2. **Deployment / demo instructions:** `docs/08-final-delivery.md` §8 and
   `docs/runbook.md`.
3. **Experimental evidence:**
   - live T3 elasticity: `experiments/results/t3_elasticity.{json,md}`
   - live T3 operational scenarios: `experiments/results/t3_ops_feasibility.{json,md}`
   - assumption measurements: `experiments/results/t3_assumptions.{json,md}`
   - controller reclaim demo: `experiments/results/controller_final_demo.log`,
     `controller_final_decisions.jsonl`
   - committed gates: `g2_comparison.json`, `g3_soak_summary.json`,
     `g4_summary.json`, `h4_abrupt_summary.json`, `milp_gap.json`,
     `spend_report.{md,json}`
   - dashboard screenshot: `docs/screenshots/ui-dashboard.png`
4. **Design and economics:** Assignment 2 PDF; `docs/generated-economics.md`,
   `docs/audit.md`, `docs/aws-price-claims.md`, `docs/07-optimisations.md`.

## Quick demo sequence (10–15 minutes)

```powershell
# 1. checks
.\.venv\Scripts\python.exe -m spothedge doctor
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe verify.py

# 2. UI (if not already running)
.\.venv\Scripts\python.exe ui\serve.py --runs experiments/runs/demo --results experiments/results --port 8080
# open http://127.0.0.1:8080

# 3. controller on KWOK (second terminal)
kubectl --context kwok-spot get nodes
.\.venv\Scripts\python.exe scripts\run_controller.py --policy p3 --time-scale 60 --interval 5 --kube-context kwok-spot --metrics-port 9102
.\.venv\Scripts\python.exe scripts\inject_reclaim.py --pool spot-a --notice 120 --context kwok-spot

# 4. kind data plane
kubectl --kubeconfig .tmp\kind.kubeconfig get pods -o wide
.\.venv\Scripts\python.exe scripts\elasticity_experiment.py --kubeconfig .tmp\kind.kubeconfig
.\.venv\Scripts\python.exe scripts\ops_feasibility.py --kubeconfig .tmp\kind.kubeconfig

# 5. economics
Get-Content experiments\results\spend_report.md
Get-Content experiments\results\t3_assumptions.md
```

Clusters currently running locally: kind `dataplane` and KWOK `spot`; Docker
Desktop must be running. If clusters were stopped, recreate with the commands in
`docs/08-final-delivery.md` §8.

## Numbers to quote (and numbers to qualify)

- P3 vs P1 at 65 % discount: **26.2 % cheaper** (20-seed paired: 26.15 % ± 0.01 pp);
  availability **99.978 %**; violation minutes **58–60** (budget 43.2 → **A3 fails**).
- 30 % saving is reached at **68.4 %** discount; P3+ v2 exploratory 31.3 % / 6–8 min
  is **not** confirmed.
- Live T3: **0 failures** at 20/100/250 rps (p95 47.25/24.36/19.51 ms);
  graceful drain and rolling update each **0 / 3,000** failures.
- Abrupt node kill: **10 / 10 / 10** in-flight lost vs Little's law 7.8–8.9.
- Actual cloud spend **$0.00**; modelled live 3-worker topology **$0.372/h**
  ($271.56/month). No live AWS run (T4) was attempted.
- Live OpenCost/Prometheus/Grafana stack was not deployed; manifests and offline
  OpenCost parser exist. kopf timer fallback on Windows uses `scripts/run_controller.py`.

## After the background matrix finishes

The resumable 2,820-cell matrix is running in `experiments/runs/m5` (`make matrix`
resumes it). When `.tmp/matrix.log` shows `2820/2820`:

```powershell
.\.venv\Scripts\python.exe -m spothedge report build --runs experiments/runs/m5 --out report
```

This writes `report/summary.md`, `report/summary.json` and figures (a)–(f).
`report/` is gitignored; copy anything you want to submit into `docs/` and commit.
