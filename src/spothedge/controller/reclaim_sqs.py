"""EventBridge -> SQS spot interruption notice consumer.

Polls an Amazon SQS queue receiving AWS EventBridge ``EC2 Spot Instance
Interruption Warning`` events and translates each notice into the same
``spothedge.io/interruption-deadline`` path used by ``scripts/inject_reclaim.py``.

``boto3`` is kept strictly optional (``pip install -e ".[aws]"``) and is only
imported lazily when no ``sqs_client`` is injected.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

INSTANCE_ID_RE = re.compile(r"(i-[0-9a-fA-F]+)$")
INTERRUPTION_DETAIL_TYPE = "EC2 Spot Instance Interruption Warning"


@dataclass(frozen=True, slots=True)
class SpotInterruptionNotice:
    instance_id: str
    action: str
    deadline_seconds: float
    event_id: str | None = None


def parse_instance_id(provider_id: str | None) -> str | None:
    """Extract an EC2 instance ID (``i-...``) from a Kubernetes ``providerID``."""

    if not provider_id:
        return None
    match = INSTANCE_ID_RE.search(provider_id.strip())
    return match.group(1) if match else None


def parse_sqs_interruption_body(
    raw_body: str,
    now_seconds: float,
    notice_seconds: float = 120.0,
) -> SpotInterruptionNotice | None:
    """Parse one SQS message body (raw EventBridge or SNS-wrapped) into a notice."""

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None

    # Handle SNS -> SQS envelope where EventBridge JSON lives under "Message".
    if "detail" not in payload and isinstance(payload.get("Message"), str):
        try:
            payload = json.loads(payload["Message"])
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None

    if payload.get("detail-type") != INTERRUPTION_DETAIL_TYPE:
        return None

    detail = payload.get("detail") or {}
    instance_id = detail.get("instance-id")
    if not instance_id:
        return None

    event_epoch = now_seconds
    raw_time = payload.get("time")
    if isinstance(raw_time, str) and raw_time:
        try:
            event_epoch = datetime.fromisoformat(raw_time.replace("Z", "+00:00")).timestamp()
        except ValueError:
            event_epoch = now_seconds

    deadline = event_epoch + notice_seconds
    return SpotInterruptionNotice(
        instance_id=str(instance_id),
        action=str(detail.get("instance-action", "terminate")),
        deadline_seconds=deadline,
        event_id=payload.get("id"),
    )


class SqsInterruptionConsumer:
    """Consumes EventBridge Spot interruption messages from SQS."""

    def __init__(
        self,
        queue_url: str,
        region_name: str | None = None,
        notice_seconds: float = 120.0,
        max_messages: int = 10,
        sqs_client: Any | None = None,
    ) -> None:
        if sqs_client is None:
            try:
                import boto3  # type: ignore[import-not-found]
            except ImportError as exc:  # pragma: no cover - optional dependency
                raise RuntimeError(
                    "boto3 is required for live SQS polling; install `spothedge[aws]`"
                ) from exc
            sqs_client = boto3.client("sqs", region_name=region_name)

        self._sqs = sqs_client
        self._queue_url = queue_url
        self._notice_seconds = notice_seconds
        self._max_messages = max_messages

    def poll_notices(self, now_seconds: float) -> list[SpotInterruptionNotice]:
        """Receive up to ``max_messages`` from SQS, parse notices, and ack handled messages."""

        response = self._sqs.receive_message(
            QueueUrl=self._queue_url,
            MaxNumberOfMessages=self._max_messages,
            WaitTimeSeconds=0,
        )
        notices: list[SpotInterruptionNotice] = []
        for msg in response.get("Messages", []):
            notice = parse_sqs_interruption_body(
                msg.get("Body", ""),
                now_seconds=now_seconds,
                notice_seconds=self._notice_seconds,
            )
            if notice is not None:
                notices.append(notice)
            receipt = msg.get("ReceiptHandle")
            if receipt:
                self._sqs.delete_message(QueueUrl=self._queue_url, ReceiptHandle=receipt)
        return notices

    def poll_and_mark(self, actuator: Any, now_seconds: float) -> list[str]:
        """Poll SQS and annotate matching owned NodeClaims on ``actuator``."""

        notices = self.poll_notices(now_seconds)
        if not notices:
            return []

        by_instance: dict[str, SpotInterruptionNotice] = {n.instance_id: n for n in notices}
        marked: list[str] = []
        for claim in actuator._managed_claims():
            provider_id = (claim.get("status") or {}).get("providerID")
            instance_id = parse_instance_id(provider_id)
            if instance_id and instance_id in by_instance:
                name = (claim.get("metadata") or {}).get("name")
                if name and actuator.mark_interruption(
                    name, by_instance[instance_id].deadline_seconds
                ):
                    marked.append(name)
        return marked
