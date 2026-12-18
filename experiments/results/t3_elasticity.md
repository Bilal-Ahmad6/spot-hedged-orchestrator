# T3 live workload and elasticity experiment

Measured on the kind `dataplane` cluster (1 control plane + 3 workers: on-demand, spot-a, spot-b)
through the `checkout` Service. Each scenario runs for the stated duration while the spot
Deployment is manually scaled; the load generator runs as an in-cluster Job.

| Metric | Low demand | Normal demand | Peak demand |
|---|---:|---:|---:|
| Load-generator workers | 20 | 20 | 20 |
| Target request rate (req/s) | 20.0 | 100.0 | 250.0 |
| Requests processed | 600 | 3,000 | 7,500 |
| Throughput achieved (req/s) | 20.02 | 100.26 | 249.48 |
| Concurrent requests (Little's law) | 0.4 | 1.6 | 3.57 |
| Failures | 0 | 0 | 0 |
| Response time mean (ms) | 19.84 | 15.93 | 14.29 |
| Response time p95 (ms) | 47.25 | 24.36 | 19.51 |
| Response time p99 (ms) | 88.47 | 55.69 | 29.08 |
| Running app pods | 3 | 4 | 6 |
| Worker nodes / kind nodes | 3 / 4 | 3 / 4 | 3 / 4 |
| Node CPU used (cores, mean) | 0.457 | 1.001 | 1.917 |
| CPU utilisation (% of pod CPU limit) | 30.44 | 50.06 | 63.91 |
| CPU utilisation (% of 3-worker node capacity) | 0.951 | 2.086 | 3.994 |
| Worker memory (MiB, mean per worker) | 289.4 | 302.6 | 325.0 |
| App pod RSS (MiB, mean per pod) | 43.7 | 43.6 | 43.5 |
| App pod RSS total (MiB) | 131.0 | 174.5 | 261.1 |
| Estimated cluster cost (USD/hour, modelled) | 0.372 | 0.372 | 0.372 |
| Estimated cost per million requests (USD) | 5.162 | 1.031 | 0.414 |
| Actual local spend (USD) | 0.0 | 0.0 | 0.0 |

Notes:
- Actual local spend is $0; the cost estimate uses published list prices from the project's
  price table (US$0.04 per on-demand vCPU-hour, 65% spot discount, US$0.10/hour EKS control
  plane) and the fixed 3-worker node topology of the local kind cluster. Pods scale manually
  between scenarios; node-level automatic scaling is shown by the KWOK controller run and the
  simulator matrix.
- CPU utilisation is from `docker stats` on the kind worker containers (CPU% / 100 = cores).
- Pod memory is VmRSS from `/proc/1/status` inside each running app pod.
