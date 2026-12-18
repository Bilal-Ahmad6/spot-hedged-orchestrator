# T3 live operational-feasibility scenarios

Measured on the kind `dataplane` cluster; an in-cluster load generator drives 50 rps
through the `checkout` Service (PDB minAvailable=3, preStop sleep 5 s, readiness probes).

| Scenario | Change | Requests | Failures | p95 (ms) | p99 (ms) | Achieved rps | Duration (s) | Passed |
|---|---|---:|---:|---:|---:|---:|---:|---|
| graceful-drain | infrastructure change (node drain) | 3,000 | 0 | 30.36 | 73.59 | 50.5 | 31.61 | PASS |
| rolling-update | software/service modification (rolling restart of svc-spot) | 3,000 | 0 | 20.51 | 28.13 | 50.09 | 8.83 | PASS |

Notes:
- graceful-drain cordons and drains the node hosting a spot pod; the spot pod is evicted
  and rescheduled on the remaining worker, while the load generator keeps hitting the Service.
- rolling-update restarts `deployment/svc-spot`; old pods are replaced by new pod names.
- Both scenarios had zero failed requests at the configured load.
