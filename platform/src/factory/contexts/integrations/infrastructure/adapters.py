import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from factory.contexts.integrations.domain.model import (
    Delivery,
    Integration,
    Step,
    StepResult,
    Workflow,
)
from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.infrastructure.aws import DocumentTable, EventBridgePublisher, client


def _dump(value: Any) -> dict[str, Any]:
    return json.loads(json.dumps(asdict(value), default=lambda v: v.isoformat()))


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class DynamoIntegrationRepository:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def save(self, integration: Integration) -> None:
        self._table.put(
            f"TENANT#{integration.tenant_id}#INTEGRATION", integration.id, _dump(integration)
        )

    def get(self, tenant_id: str, integration_id: str) -> Integration | None:
        doc = self._table.get(f"TENANT#{tenant_id}#INTEGRATION", integration_id)
        return self._load(doc) if doc else None

    def all(self, tenant_id: str) -> list[Integration]:
        return [self._load(d) for d in self._table.query(f"TENANT#{tenant_id}#INTEGRATION")]

    def delete(self, tenant_id: str, integration_id: str) -> None:
        self._table.delete(f"TENANT#{tenant_id}#INTEGRATION", integration_id)

    @staticmethod
    def _load(doc: dict[str, Any]) -> Integration:
        return Integration(
            **{
                **doc,
                "created_at": datetime.fromisoformat(doc["created_at"]),
                "last_checked_at": _time(doc.get("last_checked_at")),
            }
        )


class DynamoWorkflowRepository:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def save(self, workflow: Workflow) -> None:
        self._table.put(f"TENANT#{workflow.tenant_id}#WORKFLOW", workflow.id, _dump(workflow))

    def get(self, tenant_id: str, workflow_id: str) -> Workflow | None:
        doc = self._table.get(f"TENANT#{tenant_id}#WORKFLOW", workflow_id)
        return self._load(doc) if doc else None

    def all(self, tenant_id: str) -> list[Workflow]:
        return [self._load(d) for d in self._table.query(f"TENANT#{tenant_id}#WORKFLOW")]

    def delete(self, tenant_id: str, workflow_id: str) -> None:
        self._table.delete(f"TENANT#{tenant_id}#WORKFLOW", workflow_id)

    @staticmethod
    def _load(doc: dict[str, Any]) -> Workflow:
        return Workflow(
            **{
                **doc,
                "steps": [Step(**step) for step in doc["steps"]],
                "created_at": datetime.fromisoformat(doc["created_at"]),
            }
        )


class DynamoDeliveryLog:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def record(self, delivery: Delivery) -> None:
        self._table.put(
            f"TENANT#{delivery.tenant_id}#DELIVERY",
            f"{delivery.at.isoformat()}#{delivery.id}",
            _dump(delivery),
        )

    def recent(self, tenant_id: str, limit: int = 50) -> list[Delivery]:
        docs = self._table.query(f"TENANT#{tenant_id}#DELIVERY", limit=limit, newest_first=True)
        return [
            Delivery(
                **{
                    **doc,
                    "at": datetime.fromisoformat(doc["at"]),
                    "steps": tuple(StepResult(**step) for step in doc["steps"]),
                }
            )
            for doc in docs
        ]


class SecretsManagerVault:
    """One secret per integration, under a prefix the API may write and only the workflow
    worker may read. That split is IAM's (infra-live/_units/pod-identity), not this class's."""

    def __init__(self, prefix: str) -> None:
        self._prefix = prefix.rstrip("/")

    def _name(self, integration_id: str) -> str:
        return f"{self._prefix}/{integration_id}"

    def put(self, integration_id: str, values: dict[str, str]) -> None:
        secrets = client("secretsmanager")
        payload = json.dumps(values)
        try:
            secrets.put_secret_value(SecretId=self._name(integration_id), SecretString=payload)
        except secrets.exceptions.ResourceNotFoundException:
            secrets.create_secret(Name=self._name(integration_id), SecretString=payload)

    def get(self, integration_id: str) -> dict[str, str]:
        secrets = client("secretsmanager")
        try:
            value = secrets.get_secret_value(SecretId=self._name(integration_id))
        except secrets.exceptions.ResourceNotFoundException:
            return {}
        return json.loads(value["SecretString"])

    def delete(self, integration_id: str) -> None:
        secrets = client("secretsmanager")
        try:
            secrets.delete_secret(
                SecretId=self._name(integration_id), ForceDeleteWithoutRecovery=True
            )
        except secrets.exceptions.ResourceNotFoundException:
            return


class EventTestRequests:
    def __init__(self, events: EventBridgePublisher) -> None:
        self._events = events

    def request(self, tenant_id: str, kind: str, target_id: str, actor: str) -> None:
        self._events.publish(
            Event(
                type=kind,
                source="factory.integrations",
                tenant_id=tenant_id,
                data={"targetId": target_id, "requestedBy": actor},
            )
        )
