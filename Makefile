PY ?= python
WORKERS ?=
RUNS ?= experiments/runs/m5
MATRIX ?= experiments/configs/primary.yaml
OPT_RUNS ?= experiments/runs/optimised
LINT_PATHS = src tests scripts deploy ui verify.py report.py experiments/run_matrix.py

.PHONY: help setup doctor lint fmt fmt-check test smoke prices trace sim matrix matrix-dry \
        verify verify-full verify-update report spend-report evaluate clean \
        matrix-optimised report-optimised replay dashboards soak ui final-report

help:
	@echo "setup         install the package with dev and k8s extras"
	@echo "smoke         doctor + lint + tests"
	@echo "verify        trace, fairness, determinism and regression checks (~1 min)"
	@echo "verify-full   verify + re-run the recorded 30-day baselines"
	@echo "matrix        run the 2,820-cell M5 matrix (resumable; WORKERS=n)"
	@echo "report        build report/summary.md and figures (a)-(f) from RUNS"
	@echo "final-report  build docs/report/final-report.{md,html} with all screenshots, animations and stats"
	@echo "evaluate      verify, matrix, report in order"
	@echo "matrix-optimised  exploratory P3+ study (800 cells, docs/07)"
	@echo "report-optimised  report/optimised/summary.md from OPT_RUNS"
	@echo "replay        replay a controller decision log (A5; LOG=...)"
	@echo "dashboards    regenerate the Grafana dashboard JSON"
	@echo "ui            start the read-only demo dashboard on :8080"
	@echo "soak          G3: 2 h KWOK soak test (needs a KWOK cluster)"
	@echo "fmt-check     fail if any file is not ruff-formatted (CI)"
	@echo "spend-report  final spend report (teardown in plan mode; no cluster changes)"

setup:
	$(PY) -m pip install -e ".[dev,k8s]"

doctor:
	$(PY) -m spothedge doctor

lint:
	$(PY) -m ruff check $(LINT_PATHS)

fmt:
	$(PY) -m ruff format $(LINT_PATHS)

fmt-check:
	$(PY) -m ruff format --check $(LINT_PATHS)

test:
	$(PY) -m pytest

smoke: doctor lint test

prices:
	$(PY) -m spothedge prices fetch --out prices/base.yaml

trace:
	$(PY) -m spothedge trace build --out experiments/traces/demand_30d.csv

sim:
	$(PY) -m spothedge sim run --config configs/base.yaml

matrix:
	$(PY) -m spothedge sim matrix --matrix $(MATRIX) --out $(RUNS) $(if $(WORKERS),--workers $(WORKERS),)

matrix-dry:
	$(PY) -m spothedge sim matrix --matrix $(MATRIX) --out $(RUNS) --dry-run

verify:
	$(PY) -m spothedge verify

verify-full:
	$(PY) -m spothedge verify --full

# Only on a trusted commit, after an intended change to simulated results.
verify-update:
	$(PY) -m spothedge verify --update

report:
	$(PY) -m spothedge report build --runs $(RUNS) --out report

final-report: report
	$(PY) scripts/build_final_report.py

evaluate: verify matrix report

matrix-optimised:
	$(PY) -m spothedge sim matrix --matrix experiments/configs/optimised.yaml --out $(OPT_RUNS) $(if $(WORKERS),--workers $(WORKERS),)

report-optimised:
	$(PY) -m spothedge report optimised --runs $(OPT_RUNS) --out report/optimised

LOG ?= experiments/runs/controller/decisions.jsonl
replay:
	$(PY) -m spothedge replay --log $(LOG)

dashboards:
	$(PY) scripts/build_dashboards.py

ui:
	$(PY) ui/serve.py --runs experiments/runs/demo --results experiments/results --port 8080

soak:
	$(PY) scripts/soak_kwok.py --duration 7200 --reclaims 3

spend-report:
	$(PY) scripts/teardown.py

clean:
	rm -rf build dist .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
