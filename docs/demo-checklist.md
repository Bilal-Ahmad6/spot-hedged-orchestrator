# Demo Readiness Checklist (`docs/runbook.md` Audit)

Audit of the end-to-end demo and observability paths in `docs/runbook.md` on Windows.

> **Environment note:** On this workstation, `docker`, `kubectl`, `kind`, `kwokctl`, `helm`, and
> `make` are not installed, so live cluster creation, pod draining, and live Prometheus/Grafana/OpenCost
> deployment could not be executed here. Items below distinguish **verified locally** vs
> **blocked pending cluster toolchain**.

## 1. Local Checks & Controller Preconditions

| Step | Status | Finding & Fix |
|---|---|---|
| Python environment (`.venv`) | **Fixed locally** | Repo had no `.venv`; created `.venv` and installed `-e ".[dev,k8s]"`. |
| `python -m spothedge doctor` | **Verified (warning)** | Passes core deps; flags `prices=missing` because `prices/base.yaml` is absent (`prices/anchors.json` and `configs/base.yaml` are present). |
| `python -m pytest` & `ruff check .` | **Verified** | All 133 baseline tests + UI tests pass; `ruff check` and `ruff format --check` pass. |
| `sim run` decision log for UI | **Verified** | `spothedge sim run` defaults to `--record-every 0` (no JSONL). Pass `--record-every 1` to generate `decisions.jsonl.gz`. |
| Read-only demo UI (`ui/serve.py`) | **Verified** | Serves `/`, `/api/ticks`, `/api/summary`, `/api/regimes`, `/api/sweep` offline from `.venv/Scripts/python ui/serve.py`. |

## 2. Control Plane on KWOK (`docs/runbook.md` §2)

| Step | Status | Finding & Fix |
|---|---|---|
| `kwokctl create cluster --name spot ...` | **Blocked (no `kwokctl`/`docker`)** | Manifest `deploy/kwok/metrics-usage.yaml` checked and valid YAML. |
| `kubectl apply -f deploy/controller/crd-and-cr.yaml` | **Blocked (no `kubectl`)** | CRD `hedgedservices.spothedge.io` (`v1alpha1`) and sample CR `checkout-api` are present. |
| `kopf` operator (`src/spothedge/controller/operator.py`) | **Broken on Windows** | `@kopf.timer` fails to fire against this CRD on Windows; use `scripts/run_controller.py` as the default Windows runtime (see `docs/PROGRESS.md`). |
| `scripts/run_controller.py --policy p3 --time-scale 60 --interval 10 --metrics-port 9102` | **Code verified; live run blocked** | Drives `ControllerRuntime` + `KwokNodeActuator` + `DecisionExporter`; cannot connect without a live kubeconfig/KWOK API server. |
| `scripts/inject_reclaim.py --pool spot-a --notice 120` | **Code verified; live run blocked** | Patches `spothedge.io/interruption-deadline` on a managed `spot-a` node (`--abrupt` deletes node). |
| `deploy/controller/rbac-and-deployment.yaml` | **Gap closed** | Added `deploy/controller/Dockerfile` and `deploy/controller/README.md` (build image, create `spothedge-config` ConfigMap from `configs/base.yaml` + `demand_30d.csv`, apply manifests). Local demo still uses `scripts/run_controller.py` from `.venv`. |

## 3. Data Plane & Live Observability on kind (`docs/runbook.md` §3)

| Step | Status | Finding & Fix |
|---|---|---|
| `kind create cluster --config deploy/kind/cluster.yaml` | **Blocked (no `kind`/`docker`)** | Topology defines 1 control-plane + 3 labelled workers (`on-demand`, `spot-a`, `spot-b`). |
| `docker build -t spothedge-app:dev deploy/kind/app` & `deploy/kind/app.yaml` | **Blocked (no `docker`/`kind`)** | `app.py` exposes `/work`, `/healthz`, `/readyz`, `/metrics`; `app.yaml` sets `PDB minAvailable=3` and `preStop: sleep 5`. |
| `kubectl apply -k deploy/observability` | **Partially fixed; live apply blocked** | **Fix applied:** `deploy/observability/prometheus.yaml` previously scraped only in-cluster annotated pods and could not reach `scripts/run_controller.py --metrics-port 9102` on the host. Added `spothedge-controller-host` static target (`host.docker.internal:9102`). |
| `scripts/build_dashboards.py` (`cost`, `slo-latency`, `spot-interruptions`) | **Verified locally** | Generates 3 Grafana dashboards in `deploy/observability/dashboards/*.json` matching `DecisionExporter` metrics on `:9102`, `app.py` metrics, and OpenCost `node_total_hourly_cost`. |
| OpenCost Helm install (`deploy/observability/opencost-values.yaml`) | **Blocked (no `helm`/`kind`)** | **Note:** `opencost-values.yaml` expects `spothedge.io/capacity-type: spot`; `deploy/kind/cluster.yaml` sets this label on workers, whereas `KwokNodeActuator` only sets `spothedge.io/pool`. |
| Windows PowerShell command pitfalls | **Documented** | In PowerShell, replace `tail -n 1` with `Get-Content -Tail 1`, replace `make <target>` with `.venv/Scripts/python ...`, and double-quote JSON in `kubectl patch` commands. |

## 4. Metrics Exposed on `:9102` (`DecisionExporter`)

Verified from `src/spothedge/metrics/exporter.py`:

- **Counters (`_total`):** `spothedge_decisions_total`, `spothedge_nodes_launched_total`, `spothedge_nodes_drained_total`, `spothedge_decisions_by_reason_total{reason}`, `spothedge_reclaim_notices_total{pool}`
- **Gauges:** `spothedge_demand_vcpu`, `spothedge_forecast_demand_vcpu`, `spothedge_capacity_vcpu{pool}`, `spothedge_planned_nodes{pool,shape}`, `spothedge_survival_slack_vcpu`, `spothedge_loss_fraction_q`, `spothedge_headroom_h`, `spothedge_spot_price_usd_per_vcpu_hour`, `spothedge_spot_discount`, `spothedge_break_even_discount`, `spothedge_predicted_cost_usd_per_hour`, `spothedge_spot_share`, `spothedge_reclaim_deficit_vcpu`, `spothedge_override_force_on_demand`
