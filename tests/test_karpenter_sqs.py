"""Tests for KarpenterActuator and EventBridge->SQS interruption consumer (mocked)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from spothedge.actuator.karpenter import (
    DRAIN_ANNOTATION,
    INTERRUPTION_ANNOTATION,
    MANAGED_LABEL,
    OWNER_LABEL,
    POOL_LABEL,
    TYPE_LABEL,
    KarpenterActuator,
)
from spothedge.config import load_config
from spothedge.controller.reclaim_sqs import (
    SqsInterruptionConsumer,
    parse_instance_id,
    parse_sqs_interruption_body,
)
from spothedge.controller.runtime import ControllerRuntime, TraceReplaySource
from spothedge.model.types import Plan, Pool
from spothedge.policy.hedged import build_hedged


class FakeCustomObjectsApi:
    def __init__(self) -> None:
        self.claims: dict[str, dict] = {}
        self.deleted: list[str] = []

    def list_cluster_custom_object(self, group, version, plural, label_selector=None):
        return {"items": [dict(v) for v in self.claims.values()]}

    def get_cluster_custom_object(self, group, version, plural, name):
        return self.claims[name]

    def create_cluster_custom_object(self, group, version, plural, body):
        name = body["metadata"]["name"]
        body.setdefault("status", {})
        self.claims[name] = body
        return body

    def patch_cluster_custom_object(self, group, version, plural, name, body):
        claim = self.claims[name]
        meta = claim["metadata"]
        patch_meta = body.get("metadata") or {}
        if "annotations" in patch_meta:
            meta.setdefault("annotations", {}).update(patch_meta["annotations"])
        if "labels" in patch_meta:
            meta.setdefault("labels", {}).update(patch_meta["labels"])
        return claim

    def delete_cluster_custom_object(self, group, version, plural, name):
        self.deleted.append(name)
        self.claims.pop(name, None)


class FakeCoreV1Api:
    def __init__(self) -> None:
        self.nodes: dict[str, SimpleNamespace] = {}
        self.patched: list[tuple[str, dict]] = []

    def read_node(self, name: str):
        return self.nodes[name]

    def patch_node(self, name: str, body: dict):
        self.patched.append((name, body))


class FakeSqsClient:
    def __init__(self, messages: list[dict]) -> None:
        self.messages = list(messages)
        self.deleted_receipts: list[str] = []

    def receive_message(self, QueueUrl, MaxNumberOfMessages=10, WaitTimeSeconds=0):
        batch = self.messages[:MaxNumberOfMessages]
        self.messages = self.messages[MaxNumberOfMessages:]
        return {"Messages": batch}

    def delete_message(self, QueueUrl, ReceiptHandle):
        self.deleted_receipts.append(ReceiptHandle)


def _make_actuator(owner: str = "spothedge-controller"):
    cfg = load_config("configs/base.yaml")
    custom = FakeCustomObjectsApi()
    core = FakeCoreV1Api()
    actuator = KarpenterActuator(
        catalogue=cfg.catalogue(),
        prices=cfg.price_table(),
        owner=owner,
        custom_api=custom,
        core_api=core,
    )
    return cfg, custom, core, actuator


def test_karpenter_ensure_drain_reap_respects_owner_label():
    cfg, custom, _, actuator = _make_actuator(owner="owner-a")

    # Seed an unowned NodeClaim and an owned NodeClaim past drain deadline.
    custom.claims["foreign-nodeclaim"] = {
        "metadata": {
            "name": "foreign-nodeclaim",
            "labels": {
                MANAGED_LABEL: "true",
                OWNER_LABEL: "someone-else",
                POOL_LABEL: "spot-a",
                TYPE_LABEL: "c6i.xlarge",
            },
            "annotations": {DRAIN_ANNOTATION: "100"},
        }
    }
    custom.claims["owned-old"] = {
        "metadata": {
            "name": "owned-old",
            "labels": {
                MANAGED_LABEL: "true",
                OWNER_LABEL: "owner-a",
                POOL_LABEL: "spot-a",
                TYPE_LABEL: "c6i.xlarge",
            },
            "annotations": {DRAIN_ANNOTATION: "100"},
        }
    }

    plan = Plan(
        nodes={(Pool.ON_DEMAND, "c6i.xlarge"): 2, (Pool.SPOT_A, "c6i.xlarge"): 2},
        predicted_cost_per_hour=1.0,
        solver_status="OPTIMAL",
    )
    actions = actuator.ensure(plan, now_seconds=200.0)
    assert custom.deleted == ["owned-old"]
    assert "foreign-nodeclaim" in custom.claims
    assert len(actions["launched"]) == 4

    # Attempting to explicitly drain the foreign claim must fail.
    with pytest.raises(PermissionError, match=OWNER_LABEL):
        actuator.drain("foreign-nodeclaim", 300.0)


def test_sqs_interruption_drives_runtime_unchanged(tmp_path):
    cfg = load_config("configs/base.yaml")
    custom = FakeCustomObjectsApi()
    core = FakeCoreV1Api()

    spot_claim_name = "spot-a-c6i-xlarge-abc123"
    custom.claims[spot_claim_name] = {
        "metadata": {
            "name": spot_claim_name,
            "labels": {
                MANAGED_LABEL: "true",
                OWNER_LABEL: "spothedge-controller",
                POOL_LABEL: "spot-a",
                TYPE_LABEL: "c6i.xlarge",
            },
            "annotations": {},
        },
        "status": {
            "providerID": "aws:///us-east-1a/i-0abc123456789def0",
            "nodeName": "ip-10-0-1-10.ec2.internal",
        },
    }

    event = {
        "version": "0",
        "id": "evt-1",
        "detail-type": "EC2 Spot Instance Interruption Warning",
        "source": "aws.ec2",
        "time": "2026-12-13T12:00:00Z",
        "detail": {"instance-id": "i-0abc123456789def0", "instance-action": "terminate"},
    }
    fake_sqs = FakeSqsClient(
        [{"MessageId": "m1", "ReceiptHandle": "rh-1", "Body": json.dumps(event)}]
    )
    consumer = SqsInterruptionConsumer(
        queue_url="https://sqs.us-east-1.amazonaws.com/000000000000/spothedge-reclaims",
        sqs_client=fake_sqs,
    )
    actuator = KarpenterActuator(
        catalogue=cfg.catalogue(),
        prices=cfg.price_table(),
        custom_api=custom,
        core_api=core,
        reclaim_consumer=consumer,
    )

    runtime = ControllerRuntime(
        config=cfg,
        policy=build_hedged(),
        actuator=actuator,
        source=TraceReplaySource("experiments/traces/demand_30d.csv", time_scale=60.0),
        log_path=tmp_path / "decisions.jsonl",
    )
    now = 1_797_163_200.0
    record = runtime.tick(now)
    assert record["inputs"]["reclaimDeficitVcpu"] == pytest.approx(3.7)
    assert fake_sqs.deleted_receipts == ["rh-1"]
    assert INTERRUPTION_ANNOTATION in custom.claims[spot_claim_name]["metadata"]["annotations"]


def test_parse_sqs_helpers():
    assert parse_instance_id("aws:///us-east-1b/i-0deadbeef12345678") == "i-0deadbeef12345678"
    assert parse_instance_id(None) is None

    sns_wrapped = json.dumps(
        {
            "Type": "Notification",
            "Message": json.dumps(
                {
                    "detail-type": "EC2 Spot Instance Interruption Warning",
                    "time": "2026-12-13T12:00:00Z",
                    "detail": {"instance-id": "i-11112222", "instance-action": "terminate"},
                }
            ),
        }
    )
    notice = parse_sqs_interruption_body(sns_wrapped, now_seconds=1000.0, notice_seconds=120.0)
    assert notice is not None
    assert notice.instance_id == "i-11112222"
    assert notice.action == "terminate"
