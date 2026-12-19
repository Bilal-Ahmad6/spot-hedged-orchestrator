# T3 live workload and elasticity experiment

Measured on the kind `dataplane` cluster (1 control plane + 3 workers:
on-demand, spot-a, spot-b) through the `checkout` Service. Each scenario runs for
the stated duration while the spot Deployment is manually scaled; the load
generator runs as an in-cluster Job.

| Metric | Low demand | Normal demand | Peak demand |
|---|---:|---:|---:|
| Load-generator workers | 20 | 20 | 20 |
| Target request rate (req/s) | 20.0 | 100.0 | 250.0 |
| Requests processed | 600 | 3,000 | 7,497 |
| Throughput achieved (req/s) | 20.33 | 101.51 | 254.05 |
| Concurrent requests (Little's law) | 0.92 | 1.97 | 3.93 |
| Failures | 0 | 0 | 0 |
| Response time mean (ms) | 45.45 | 19.45 | 15.47 |
| Response time p95 (ms) | 99.92 | 29.3 | 20.84 |
| Response time p99 (ms) | 898.76 | 65.14 | 47.69 |
| Running app pods | 3 | 4 | 6 |
| Worker nodes / kind nodes | 3 / 4 | 3 / 4 | 3 / 4 |
| Node CPU used (cores, mean) | 0.654 | 0.969 | 2.202 |
| CPU utilisation (% of pod CPU limit) | 43.59 | 48.44 | 73.4 |
| CPU utilisation (% of 3-worker node capacity) | 1.362 | 2.018 | 4.587 |
| Worker memory (MiB, mean per worker) | 290.9 | 297.7 | 325.1 |
| App pod RSS (MiB, mean per pod) | 43.7 | 43.5 | 43.4 |
| App pod RSS total (MiB) | 131.1 | 174.1 | 260.4 |
| Estimated cluster cost (USD/hour, modelled) | 0.372 | 0.372 | 0.372 |
| Estimated cost per million requests (USD) | 5.083 | 1.018 | 0.407 |
| Actual local spend (USD) | 0.0 | 0.0 | 0.0 |

Notes:
- Actual local spend is $0; the cost estimate uses published list prices from the
  project's price table (US$0.04 per on-demand vCPU-hour, 65% spot discount,
  US$0.10/hour EKS control plane) and the fixed 3-worker node topology of the local
  kind cluster. Pods scale manually between scenarios; node-level automatic scaling
  is shown by the KWOK controller run and the simulator matrix.
- CPU utilisation is from `docker stats` on the kind worker containers
  (CPU% / 100 = cores).
- Pod memory is VmRSS from `/proc/1/status` inside each running app pod.
