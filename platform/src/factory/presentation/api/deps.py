"""What the API needs from the rest of the system, as plain application services and ports."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from factory.contexts.agents.domain.model import Project
from factory.contexts.agents.domain.ports import DeploymentLedger, FindingStore
from factory.contexts.governance.application.service import GovernanceService
from factory.contexts.governance.domain.model import Principal
from factory.contexts.governance.domain.ports import AutonomyPolicy
from factory.contexts.integrations.application.service import IntegrationService, WorkflowService
from factory.contexts.usecases.application.service import UseCaseService


class Projects(Protocol):
    def get(self, name: str) -> Project: ...

    def names(self) -> list[str]: ...


@dataclass(frozen=True)
class ApiDeps:
    tenant: str
    environment: str
    use_cases: UseCaseService
    governance: GovernanceService
    policy: AutonomyPolicy
    projects: Projects
    ledger: DeploymentLedger
    findings: FindingStore
    integrations: IntegrationService
    workflows: WorkflowService
    authenticate: Callable[[str], Principal]
    # Issuer and client ids of the single sign-on; public, the GUI and the CLI start from it.
    sign_in: dict[str, str]
    token_totals: Callable[[], list[dict[str, Any]]]
    usage_by_request: Callable[[], list[dict[str, Any]]]
    queue_depths: Callable[[], dict[str, int]]
    cors_origins: tuple[str, ...] = ()
    channels_url: str = ""
    # Per million input and output tokens, by model id, as published with the model config.
    model_prices: dict[str, dict[str, float]] | None = None
    currency: str = "USD"
