| Metric | Unit | Assumed | Measured | Notes |
|---|---|---:|---:|---|
| Memory per pod | MiB | not specified in configs | error: error: Metrics API not available | kubectl top pods under load |
| Request size (HTTP wire) | bytes | not specified in configs | 83.0 | 100 requests |
| Response size (HTTP wire / body) | bytes | not specified in configs | 154.0 / 2.0 | wire includes HTTP headers |
| Container image size | MiB | not specified in configs | 49.49 (51.89 MB) | spothedge-app:dev |
| Node/pod start-up delay | s | 90 | 4.404 | scale request -> deployment ready |
