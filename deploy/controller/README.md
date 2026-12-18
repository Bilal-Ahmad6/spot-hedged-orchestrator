# In-cluster controller deployment

The local demo uses `scripts/run_controller.py` (same `ControllerRuntime`, driven
from the venv). The manifests here are the in-cluster kopf deployment path.

Build the controller image from the repository root:

```bash
docker build -f deploy/controller/Dockerfile -t ghcr.io/bilal-ahmad6/spothedge:dev .
docker push ghcr.io/bilal-ahmad6/spothedge:dev
```

Create the ConfigMap referenced by `rbac-and-deployment.yaml` (`spothedge-config`
in `kube-system`), then apply the CRD and deployment:

```bash
kubectl create configmap spothedge-config -n kube-system \
  --from-file=base.yaml=configs/base.yaml \
  --from-file=demand_30d.csv=experiments/traces/demand_30d.csv
kubectl apply -f deploy/controller/crd-and-cr.yaml
kubectl apply -f deploy/controller/rbac-and-deployment.yaml
kubectl -n kube-system rollout status deployment/spothedge-controller
```

The container runs `kopf run -m spothedge.controller.operator`. On Windows the
kopf timer did not fire against this CRD in local testing; the in-cluster path is
intended for Linux nodes, and the demo fallback is `scripts/run_controller.py`.
