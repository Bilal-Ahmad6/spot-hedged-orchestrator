"""Karpenter NodeClaim actuator (EKS / AWS production path).

Implements the same ``Actuator`` protocol (plus ``pending_reclaims``) as
``KwokNodeActuator`` so ``ControllerRuntime`` and every policy run unchanged.

Safety invariant: only NodeClaims carrying ``spothedge.io/owner=<owner>``
are ever listed, drained, patched, or deleted.
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

from spothedge.model.types import ClusterState, InstanceType, Plan, Pool

MANAGED_LABEL = "spothedge.io/managed"
OWNER_LABEL = "spothedge.io/owner"
POOL_LABEL = "spothedge.io/pool"
TYPE_LABEL = "node.kubernetes.io/instance-type"
DRAIN_ANNOTATION = "spothedge.io/delete-after"
INTERRUPTION_ANNOTATION = "spothedge.io/interruption-deadline"
PRICE_ANNOTATION = "spothedge.io/price-per-hour"

KARPENTER_GROUP = "karpenter.sh"
KARPENTER_VERSION = "v1"
NODECLAIM_PLURAL = "nodeclaims"

DEFAULT_NODEPOOLS: dict[Pool, str] = {
    Pool.ON_DEMAND: "spothedge-on-demand",
    Pool.SPOT_A: "spothedge-spot-a",
    Pool.SPOT_B: "spothedge-spot-b",
}


class KarpenterActuator:
    """Manage Karpenter ``NodeClaim`` objects behind the ``Actuator`` interface."""

    def __init__(
        self,
        catalogue: dict[str, InstanceType],
        prices: Any,
        owner: str = "spothedge-controller",
        nodeclass_name: str = "default",
        nodepools: dict[Pool, str] | None = None,
        pool_zones: dict[Pool, str] | None = None,
        kube_context: str | None = None,
        in_cluster: bool = False,
        custom_api: Any | None = None,
        core_api: Any | None = None,
        reclaim_consumer: Any | None = None,
    ) -> None:
        if custom_api is None or core_api is None:
            from kubernetes import client, config

            if in_cluster:
                config.load_incluster_config()
            else:
                config.load_kube_config(context=kube_context)
            custom_api = custom_api or client.CustomObjectsApi()
            core_api = core_api or client.CoreV1Api()

        self._custom = custom_api
        self._core = core_api
        self._catalogue = catalogue
        self._prices = prices
        self._owner = owner
        self._nodeclass_name = nodeclass_name
        self._nodepools = dict(nodepools or DEFAULT_NODEPOOLS)
        self._pool_zones = dict(pool_zones or {})
        self._reclaim_consumer = reclaim_consumer

    def _is_owned(self, obj: dict[str, Any]) -> bool:
        meta = obj.get("metadata") or {}
        labels = meta.get("labels") or {}
        return labels.get(MANAGED_LABEL) == "true" and labels.get(OWNER_LABEL) == self._owner

    def _managed_claims(self) -> list[dict[str, Any]]:
        selector = f"{MANAGED_LABEL}=true,{OWNER_LABEL}={self._owner}"
        resp = self._custom.list_cluster_custom_object(
            group=KARPENTER_GROUP,
            version=KARPENTER_VERSION,
            plural=NODECLAIM_PLURAL,
            label_selector=selector,
        )
        items = resp.get("items", []) if isinstance(resp, dict) else []
        return [
            item
            for item in items
            if self._is_owned(item)
            and (item.get("metadata") or {}).get("deletionTimestamp") is None
        ]

    def current(self) -> ClusterState:
        counts: Counter[tuple[Pool, str]] = Counter()
        draining: list[str] = []
        for claim in self._managed_claims():
            meta = claim.get("metadata") or {}
            labels = meta.get("labels") or {}
            annotations = meta.get("annotations") or {}
            pool = Pool(labels.get(POOL_LABEL, Pool.ON_DEMAND.value))
            instance_type = labels.get(TYPE_LABEL, "")
            if instance_type not in self._catalogue:
                continue
            if DRAIN_ANNOTATION in annotations:
                draining.append(meta["name"])
            counts[(pool, instance_type)] += 1
        return ClusterState(nodes=dict(counts), draining=tuple(draining))

    def _create_claim(self, pool: Pool, instance_type: str) -> str:
        instance = self._catalogue[instance_type]
        name = f"{pool.value}-{instance_type.replace('.', '-')}-{uuid.uuid4().hex[:6]}"
        nodepool_name = self._nodepools.get(pool, f"spothedge-{pool.value}")
        requirements = [
            {
                "key": TYPE_LABEL,
                "operator": "In",
                "values": [instance_type],
            },
            {
                "key": "karpenter.sh/capacity-type",
                "operator": "In",
                "values": ["spot" if pool.is_spot else "on-demand"],
            },
        ]
        if pool in self._pool_zones:
            requirements.append(
                {
                    "key": "topology.kubernetes.io/zone",
                    "operator": "In",
                    "values": [self._pool_zones[pool]],
                }
            )

        body: dict[str, Any] = {
            "apiVersion": f"{KARPENTER_GROUP}/{KARPENTER_VERSION}",
            "kind": "NodeClaim",
            "metadata": {
                "name": name,
                "labels": {
                    MANAGED_LABEL: "true",
                    OWNER_LABEL: self._owner,
                    POOL_LABEL: pool.value,
                    TYPE_LABEL: instance_type,
                    "karpenter.sh/nodepool": nodepool_name,
                },
                "annotations": {
                    PRICE_ANNOTATION: f"{self._prices.usd_per_hour(pool, instance):.6f}",
                },
            },
            "spec": {
                "nodeClassRef": {
                    "group": "karpenter.k8s.aws",
                    "kind": "EC2NodeClass",
                    "name": self._nodeclass_name,
                },
                "requirements": requirements,
            },
        }
        if pool.is_spot:
            body["spec"]["taints"] = [
                {"key": "spothedge.io/spot", "value": "true", "effect": "NoSchedule"}
            ]
        self._custom.create_cluster_custom_object(
            group=KARPENTER_GROUP,
            version=KARPENTER_VERSION,
            plural=NODECLAIM_PLURAL,
            body=body,
        )
        return name

    def ensure(self, plan: Plan, now_seconds: float) -> dict[str, list[str]]:
        self.reap(now_seconds)
        claims = self._managed_claims()
        all_counts: Counter[tuple[Pool, str]] = Counter()
        active: dict[tuple[Pool, str], list[str]] = {}
        for claim in claims:
            meta = claim.get("metadata") or {}
            labels = meta.get("labels") or {}
            annotations = meta.get("annotations") or {}
            instance_type = labels.get(TYPE_LABEL, "")
            if instance_type not in self._catalogue:
                continue
            pool = Pool(labels.get(POOL_LABEL, Pool.ON_DEMAND.value))
            key = (pool, instance_type)
            all_counts[key] += 1
            if DRAIN_ANNOTATION not in annotations:
                active.setdefault(key, []).append(meta["name"])

        desired = Counter({key: count for key, count in plan.nodes.items() if count > 0})
        launched: list[str] = []
        drained: list[str] = []

        for key in sorted(set(desired) | set(all_counts), key=lambda k: (k[0].value, k[1])):
            delta = desired.get(key, 0) - all_counts.get(key, 0)
            if delta > 0:
                pool, instance_type = key
                for _ in range(delta):
                    launched.append(self._create_claim(pool, instance_type))
            elif delta < 0:
                surplus = -delta
                active_for_key = active.get(key, [])
                already_draining = all_counts.get(key, 0) - len(active_for_key)
                to_drain = max(0, surplus - already_draining)
                for name in active_for_key[:to_drain]:
                    self.drain(name, now_seconds + 20.0)
                    drained.append(name)
        return {"launched": launched, "drained": drained}

    def pending_reclaims(self, now_seconds: float) -> list[tuple[str, float, float]]:
        """Return ``(claim_name, allocatable_vcpu, deadline)`` for owned claims under notice."""

        if self._reclaim_consumer is not None:
            self._reclaim_consumer.poll_and_mark(self, now_seconds)

        pending: list[tuple[str, float, float]] = []
        for claim in self._managed_claims():
            meta = claim.get("metadata") or {}
            annotations = meta.get("annotations") or {}
            if DRAIN_ANNOTATION in annotations:
                continue
            raw = annotations.get(INTERRUPTION_ANNOTATION)
            if raw is None:
                continue
            labels = meta.get("labels") or {}
            instance = self._catalogue.get(labels.get(TYPE_LABEL, ""))
            if instance is None:
                continue
            try:
                deadline = float(raw)
            except ValueError:
                continue
            pending.append((meta["name"], instance.allocatable_vcpu, deadline))
        return pending

    def _get_owned_claim(self, claim_name: str) -> dict[str, Any] | None:
        claim = self._custom.get_cluster_custom_object(
            group=KARPENTER_GROUP,
            version=KARPENTER_VERSION,
            plural=NODECLAIM_PLURAL,
            name=claim_name,
        )
        if not isinstance(claim, dict) or not self._is_owned(claim):
            return None
        return claim

    def mark_interruption(self, claim_name: str, deadline_seconds: float) -> bool:
        """Annotate an owned NodeClaim with ``spothedge.io/interruption-deadline``."""

        if self._get_owned_claim(claim_name) is None:
            return False
        self._custom.patch_cluster_custom_object(
            group=KARPENTER_GROUP,
            version=KARPENTER_VERSION,
            plural=NODECLAIM_PLURAL,
            name=claim_name,
            body={
                "metadata": {"annotations": {INTERRUPTION_ANNOTATION: f"{deadline_seconds:.0f}"}}
            },
        )
        return True

    def drain(self, node_name: str, delete_after_seconds: float) -> None:
        """Mark an owned NodeClaim (and backing Node if present) for draining."""

        claim = self._get_owned_claim(node_name)
        if claim is None:
            raise PermissionError(
                f"Refusing to drain NodeClaim {node_name!r}: missing {OWNER_LABEL}={self._owner}"
            )
        patch = {
            "metadata": {
                "annotations": {DRAIN_ANNOTATION: f"{delete_after_seconds:.0f}"},
                "labels": {"spothedge.io/draining": "true"},
            }
        }
        self._custom.patch_cluster_custom_object(
            group=KARPENTER_GROUP,
            version=KARPENTER_VERSION,
            plural=NODECLAIM_PLURAL,
            name=node_name,
            body=patch,
        )
        backing_node = (claim.get("status") or {}).get("nodeName")
        if backing_node:
            self._cordon_owned_node(backing_node)

    def _cordon_owned_node(self, node_name: str) -> None:
        try:
            node = self._core.read_node(node_name)
        except Exception:  # noqa: BLE001
            return
        labels = getattr(getattr(node, "metadata", None), "labels", None) or {}
        if labels.get(OWNER_LABEL) != self._owner:
            return
        self._core.patch_node(node_name, {"spec": {"unschedulable": True}})

    def reap(self, now_seconds: float) -> list[str]:
        """Delete only owned NodeClaims whose drain deadline has passed."""

        deleted: list[str] = []
        for claim in self._managed_claims():
            if not self._is_owned(claim):
                continue
            meta = claim.get("metadata") or {}
            annotations = meta.get("annotations") or {}
            deadline = annotations.get(DRAIN_ANNOTATION)
            if deadline is None:
                continue
            try:
                due = float(deadline)
            except ValueError:
                continue
            if due <= now_seconds:
                self._custom.delete_cluster_custom_object(
                    group=KARPENTER_GROUP,
                    version=KARPENTER_VERSION,
                    plural=NODECLAIM_PLURAL,
                    name=meta["name"],
                )
                deleted.append(meta["name"])
        return deleted
