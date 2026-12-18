# Live T3/T2 evidence (copied, not re-run)

These files are byte-identical copies of the live runs committed under `experiments/results/`.
They were measured on the local kind `dataplane` cluster (1 control plane + on-demand, spot-a,
spot-b workers) and the KWOK `spot` cluster by the team. They were **not re-run on 2026-12-19**:
Docker Desktop could not start its WSL VM because drive C: had < 0.1 GB free.
Re-run them with the commands in the Deliverable 3 runbook in `README.md` once Docker is available.

| File | Source commit (date, author) | SHA-256 (first 16) |
|---|---|---|
| `controller_final_decisions.jsonl` | 5a5381b 2026-12-18 Bilal | `4667e915335ab90a` |
| `controller_final_demo.log` | 5a5381b 2026-12-18 Bilal | `c8700d9700250b89` |
| `g3_soak_summary.json` | eac4f44 2026-11-15 mahnooooramjad | `242228548b1a3fb9` |
| `h4_abrupt_summary.json` | d9fa3c9 2026-11-15 mahnooooramjad | `6c9f2ef43047cc7e` |
| `spend_report.json` | d5724f8 2026-11-15 mahnooooramjad | `06514141a10233f2` |
| `t3_assumptions.json` | 5a5381b 2026-12-18 Bilal | `7e29765943ad9cbe` |
| `t3_assumptions.md` | 5a5381b 2026-12-18 Bilal | `81b9729d3c84b6f2` |
| `t3_elasticity.json` | 5a5381b 2026-12-18 Bilal | `2343787038fb33c6` |
| `t3_elasticity.md` | 5a5381b 2026-12-18 Bilal | `d3a05e3366b98667` |
| `t3_ops_feasibility.json` | 5a5381b 2026-12-18 Bilal | `faaaef1fbe48b871` |
| `t3_ops_feasibility.md` | 5a5381b 2026-12-18 Bilal | `0415733b423e723b` |
