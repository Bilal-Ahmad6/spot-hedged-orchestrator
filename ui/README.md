# Spot-Hedged Dashboard UI

Start the read-only dashboard: `python ui/serve.py --runs experiments/runs/demo --results experiments/results --port 8080` (or `make ui`).
Open `http://127.0.0.1:8080` in a browser (works offline; no external CDN or write side effects).
Pass `--allow-actions` only during a live cluster demo to enable the Spot-A reclaim button (`scripts/inject_reclaim.py`).
