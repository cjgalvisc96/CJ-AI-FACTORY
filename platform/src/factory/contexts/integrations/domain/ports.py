from datetime import datetime
from typing import Any, Protocol

from factory.contexts.integrations.domain.model import Delivery, Integration, Workflow


class IntegrationRepository(Protocol):
    def save(self, integration: Integration) -> None: ...

    def get(self, tenant_id: str, integration_id: str) -> Integration | None: ...

    def all(self, tenant_id: str) -> list[Integration]: ...

    def delete(self, tenant_id: str, integration_id: str) -> None: ...


class WorkflowRepository(Protocol):
    def save(self, workflow: Workflow) -> None: ...

    def get(self, tenant_id: str, workflow_id: str) -> Workflow | None: ...

    def all(self, tenant_id: str) -> list[Workflow]: ...

    def delete(self, tenant_id: str, workflow_id: str) -> None: ...


class DeliveryLog(Protocol):
    def record(self, delivery: Delivery) -> None: ...

    def recent(self, tenant_id: str, limit: int = 50) -> list[Delivery]: ...


class SecretWriter(Protocol):
    """What the API holds: it stores and removes credentials and cannot read them back."""

    def put(self, integration_id: str, values: dict[str, str]) -> None: ...

    def delete(self, integration_id: str) -> None: ...


class SecretReader(Protocol):
    """What the worker that runs workflows holds."""

    def get(self, integration_id: str) -> dict[str, str]: ...


class ConnectorError(Exception):
    """The remote system refused or could not be reached. The message is safe to show."""


class Connectors(Protocol):
    def run(
        self,
        kind: str,
        action: str,
        settings: dict[str, str],
        secrets: dict[str, str],
        params: dict[str, str],
    ) -> str:
        """Performs the action and returns a short description of what was created or sent.
        Raises ConnectorError when the remote system refuses."""
        ...


class TestRequests(Protocol):
    """Asks the workflow worker to try an integration or a workflow. The API never calls the
    outside world itself."""

    def request(self, tenant_id: str, kind: str, target_id: str, actor: str) -> None: ...


class Requests(Protocol):
    """integrations -> usecases: the title of the request an event is about."""

    def title(self, use_case_id: str) -> str: ...


class Claims(Protocol):
    def claim(self, key: str, ttl_seconds: int = 86400) -> bool: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


Detail = dict[str, Any]
