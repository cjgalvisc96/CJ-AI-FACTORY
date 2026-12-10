"""In-memory stand-ins for the integrations context's ports, and both of its sides wired up."""

from typing import Any

from factory.contexts.integrations.application.service import (
    Actor,
    IntegrationService,
    WorkflowRunner,
    WorkflowService,
)
from factory.contexts.integrations.domain.model import Delivery, Integration, Workflow
from factory.contexts.integrations.domain.ports import ConnectorError
from tests.support.builders import TENANT
from tests.support.shared import FakeClock, InMemoryIdempotency

ADMIN = Actor("root", True)
VIEWER = Actor("guest", False)


class InMemoryStore[T: (Integration, Workflow)]:
    def __init__(self) -> None:
        self.items: dict[str, T] = {}

    def save(self, item: T) -> None:
        self.items[item.id] = item

    def get(self, tenant_id: str, item_id: str) -> T | None:
        item = self.items.get(item_id)
        return item if item and item.tenant_id == tenant_id else None

    def all(self, tenant_id: str) -> list[T]:
        return [i for i in self.items.values() if i.tenant_id == tenant_id]

    def delete(self, tenant_id: str, item_id: str) -> None:
        self.items.pop(item_id, None)


class InMemoryDeliveries:
    def __init__(self) -> None:
        self.items: list[Delivery] = []

    def record(self, delivery: Delivery) -> None:
        self.items.append(delivery)

    def recent(self, tenant_id: str, limit: int = 50) -> list[Delivery]:
        return list(reversed(self.items))[:limit]


class InMemoryVault:
    def __init__(self) -> None:
        self.secrets: dict[str, dict[str, str]] = {}

    def put(self, integration_id: str, values: dict[str, str]) -> None:
        self.secrets[integration_id] = dict(values)

    def get(self, integration_id: str) -> dict[str, str]:
        return dict(self.secrets.get(integration_id, {}))

    def delete(self, integration_id: str) -> None:
        self.secrets.pop(integration_id, None)


class RecordingConnectors:
    """Remembers every call; refuses the (kind, action) pairs listed in `refuse`."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.refuse: set[tuple[str, str]] = set()

    def run(
        self,
        kind: str,
        action: str,
        settings: dict[str, str],
        secrets: dict[str, str],
        params: dict[str, str],
    ) -> str:
        self.calls.append(
            {
                "kind": kind,
                "action": action,
                "settings": settings,
                "secrets": secrets,
                "params": params,
            }
        )
        if (kind, action) in self.refuse:
            raise ConnectorError("refused with HTTP 401")
        return f"{action} done"


class RecordingTests:
    def __init__(self) -> None:
        self.requested: list[tuple[str, str, str]] = []

    def request(self, tenant_id: str, kind: str, target_id: str, actor: str) -> None:
        self.requested.append((kind, target_id, actor))


class FakeTitles:
    def __init__(self, **titles: str) -> None:
        self.titles = titles

    def title(self, use_case_id: str) -> str:
        return self.titles.get(use_case_id, "")


class IntegrationsWorld:
    """The API side and the worker side over the same in-memory state."""

    def __init__(self, clock: FakeClock | None = None) -> None:
        self.clock = clock or FakeClock()
        self.integrations: InMemoryStore[Integration] = InMemoryStore()
        self.workflows: InMemoryStore[Workflow] = InMemoryStore()
        self.deliveries = InMemoryDeliveries()
        self.vault = InMemoryVault()
        self.connectors = RecordingConnectors()
        self.tests = RecordingTests()
        self.titles = FakeTitles()
        self.integration_service = IntegrationService(
            self.integrations, self.workflows, self.vault, self.tests, self.clock, TENANT
        )
        self.workflow_service = WorkflowService(
            self.workflows, self.integrations, self.deliveries, self.tests, self.clock, TENANT
        )
        self.runner = WorkflowRunner(
            self.workflows,
            self.integrations,
            self.vault,
            self.connectors,
            self.deliveries,
            self.titles,
            InMemoryIdempotency(),
            self.clock,
            TENANT,
            "https://factory.test/",
        )
