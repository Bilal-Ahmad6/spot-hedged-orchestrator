# Raw and superseded results

These files are kept for audit. The report must cite the summaries
(`experiments/results/g4_summary.json`, `experiments/results/h4_abrupt_summary.json`),
not the raw files here.

| File | Status |
|---|---|
| `drain_graceful.json` | **Invalid methodology.** Produced with `kubectl port-forward`, which pins one TCP stream to one pod; the drained pod was never on the traffic path, so the zero failure count is meaningless. Superseded by the in-cluster run in `g4_summary.json`. |
| `drain_abrupt.json` | Abrupt-deletion run at 50 rps. Zero failures observed, but at ~17 ms service time only a fraction of a request was in flight; inconclusive, not evidence. |
| `drain_abrupt_node_kill_run{1,2,3}.json` | **Evidence (H4).** Pinned load, spot node killed with `docker kill`; 10 in-flight requests lost in each run. Summarised in `../h4_abrupt_summary.json`, which is what the report cites. |
| `drain_pinned_graceful_run{1,2,3}.json` | **Evidence (H4 control).** Same pinned load, graceful `kubectl drain`; 0, 4, 1 in-flight lost, all at the listener-close race. Summarised in `../h4_abrupt_summary.json`. |
| `drain_abrupt_pinned_poddelete.json` | Pinned load, spot pod force-deleted. Shows that `--force --grace-period=0` still delivers SIGTERM (1 in-flight lost, 9 refused); kept as the reason the abrupt method is a node kill. |
| `loadtest_kind.json` | Valid baseline through port-forward (100 rps, p95 71.25 ms), but port-forward is single-backend; kept as a harness check only. |
| `loadtest_local.json` | Local uvicorn run used to validate the generator itself before the cluster existed. |

The lesson from the first row is in `docs/PROGRESS.md` under "Methodology
correction": a drain test must send traffic through the Service from inside the
cluster, or it proves nothing.
