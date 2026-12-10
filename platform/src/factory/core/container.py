"""Composition root: the only module that knows every context and every adapter."""

from functools import cached_property
from typing import Any

import jwt

from factory.contexts.agents.application.coding import CodingController, CodingLimits
from factory.contexts.agents.application.intake import IntakeAgent
from factory.contexts.agents.application.ops import OpsTriageAgent
from factory.contexts.agents.application.reasoning import Reasoner
from factory.contexts.agents.application.release import ReleaseAgent, ReleaseLimits
from factory.contexts.agents.application.runner import Agent, AgentRunner
from factory.contexts.agents.application.spec import SpecAgent
from factory.contexts.agents.application.verification import VerificationAgent
from factory.contexts.agents.infrastructure.adapters import (
    ArgoCdObserver,
    DynamoDeploymentLedger,
    DynamoFindingStore,
    GuardrailAdapter,
    HttpSmokeTester,
    RealSleeper,
    YamlProjectCatalog,
)
from factory.contexts.agents.infrastructure.bedrock import BedrockLlm
from factory.contexts.agents.infrastructure.gitea import Gitea
from factory.contexts.agents.infrastructure.kubernetes import KubernetesSandboxes
from factory.contexts.channels.application.service import ChannelService
from factory.contexts.channels.infrastructure.adapters import GuardrailScreen
from factory.contexts.governance.application.service import GovernanceService
from factory.contexts.governance.infrastructure.adapters import (
    DynamoGateRepository,
    VerifiedPermissionsAdmin,
    VerifiedPermissionsPolicy,
)
from factory.contexts.integrations.application.service import (
    IntegrationService,
    WorkflowRunner,
    WorkflowService,
)
from factory.contexts.integrations.infrastructure.adapters import (
    DynamoDeliveryLog,
    DynamoIntegrationRepository,
    DynamoWorkflowRepository,
    EventTestRequests,
    SecretsManagerVault,
)
from factory.contexts.integrations.infrastructure.connectors import HttpConnectors
from factory.contexts.shared.infrastructure.aws import (
    DynamoIdempotency,
    EventBridgePublisher,
    S3Artifacts,
    S3AuditLog,
    StepFunctionsCallback,
    SystemClock,
    load_parameters,
)
from factory.contexts.shared.infrastructure.guardrail import BedrockGuardrail
from factory.contexts.shared.infrastructure.metrics import PostgresMetrics
from factory.contexts.shared.infrastructure.queue import SqsQueue
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.infrastructure.adapters import (
    DynamoUseCaseRepository,
    StepFunctionsWorkflow,
)
from factory.core.bridges import AgentJournal, GovernanceDirectory, RequestTitles
from factory.core.identity import OidcIdentity
from factory.core.settings import Settings

# Service account (and audit prefix) each worker role runs as.
AUDIT_PREFIX = {
    "intake": "intake",
    "spec": "spec",
    "coding": "coding-ctl",
    "verification": "verification",
    "release": "release",
    "ops": "ops-triage",
}


class Container:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @cached_property
    def parameters(self) -> dict[str, Any]:
        return load_parameters(self.settings.environment)

    @cached_property
    def table(self) -> str:
        return self.parameters["data"]["tableName"]

    # --- shared -----------------------------------------------------------------------------

    @cached_property
    def clock(self) -> SystemClock:
        return SystemClock()

    @cached_property
    def events(self) -> EventBridgePublisher:
        return EventBridgePublisher(self.parameters["messaging"]["eventBusName"])

    @cached_property
    def idempotency(self) -> DynamoIdempotency:
        return DynamoIdempotency(self.table)

    @cached_property
    def callback(self) -> StepFunctionsCallback:
        return StepFunctionsCallback()

    @cached_property
    def artifacts(self) -> S3Artifacts:
        return S3Artifacts(self.parameters["data"]["artifactsBucket"])

    @cached_property
    def metrics(self) -> PostgresMetrics:
        s = self.settings
        return PostgresMetrics(
            {
                "host": s.database_host,
                "port": s.database_port,
                "dbname": s.database_name,
                "username": s.database_username,
                "password": s.database_password,
            }
        )

    @cached_property
    def guardrail(self) -> BedrockGuardrail:
        llm = self.parameters["llm"]
        return BedrockGuardrail(llm["guardrailId"], llm["guardrailVersion"])

    def queue(self, name: str) -> SqsQueue:
        return SqsQueue(self.parameters["messaging"]["queues"][name])

    # --- usecases ---------------------------------------------------------------------------

    @cached_property
    def use_cases(self) -> UseCaseService:
        return UseCaseService(
            DynamoUseCaseRepository(self.table),
            StepFunctionsWorkflow(self.parameters["messaging"]["stateMachineArn"]),
            self.events,
            self.clock,
        )

    # --- governance -------------------------------------------------------------------------

    @cached_property
    def policy(self) -> VerifiedPermissionsPolicy:
        return VerifiedPermissionsPolicy(self.parameters["authorization"]["policyStoreId"])

    @cached_property
    def governance(self) -> GovernanceService:
        return GovernanceService(
            DynamoGateRepository(self.table),
            self.policy,
            VerifiedPermissionsAdmin(self.parameters["authorization"]["policyStoreId"]),
            GovernanceDirectory(self.use_cases),
            self.callback,
            self.events,
            self.idempotency,
            self.clock,
        )

    @cached_property
    def identity(self) -> OidcIdentity:
        identity = self.parameters["identity"]
        keys = jwt.PyJWKClient(identity["jwksUri"], cache_keys=True, lifespan=3600)
        return OidcIdentity(
            identity["issuer"],
            identity["audience"],
            lambda token: keys.get_signing_key_from_jwt(token).key,
        )

    @cached_property
    def sign_in(self) -> dict[str, str]:
        """What a client needs to send a person or a program to the single sign-on."""
        identity = self.parameters["identity"]
        return {
            "issuer": identity["issuer"],
            "clientId": identity["guiClientId"],
            "cliClientId": identity["cliClientId"],
        }

    # --- agents -----------------------------------------------------------------------------

    @cached_property
    def projects(self) -> YamlProjectCatalog:
        return YamlProjectCatalog(self.settings.projects_file)

    @cached_property
    def gitea(self) -> Gitea:
        s = self.settings
        return Gitea(s.git_url, s.git_org, s.git_username, s.git_password)

    @cached_property
    def ledger(self) -> DynamoDeploymentLedger:
        return DynamoDeploymentLedger(self.table)

    @cached_property
    def findings(self) -> DynamoFindingStore:
        return DynamoFindingStore(self.table)

    @cached_property
    def agent_runner(self) -> AgentRunner:
        return AgentRunner(
            AgentJournal(self.use_cases, self.metrics), self.callback, self.idempotency
        )

    def reasoner(self, role: str) -> Reasoner:
        llm = self.parameters["llm"]
        return Reasoner(
            BedrockLlm({"default": llm["defaultModelId"], "small": llm["smallModelId"]}),
            GuardrailAdapter(self.guardrail),
            S3AuditLog(self.parameters["data"]["auditBucket"], AUDIT_PREFIX[role]),
            self.metrics,
            int(llm["useCaseTokenBudget"]),
            int(llm["dailyTokenBudget"]),
        )

    def agent(self, role: str) -> Agent:
        s = self.settings
        if role == "intake":
            return IntakeAgent(
                self.reasoner(role), GuardrailAdapter(self.guardrail), self.gitea, self.projects
            )
        if role == "spec":
            return SpecAgent(self.reasoner(role), self.gitea, self.artifacts, self.projects)
        if role == "coding":
            sandboxes = KubernetesSandboxes(
                s.sandbox_namespace,
                s.sandbox_image,
                s.sandbox_service_account,
                s.sandbox_deadline_seconds,
                {
                    "AWS_REGION": s.aws_region,
                    "AWS_DEFAULT_REGION": s.aws_region,
                    **({"AWS_ENDPOINT_URL": s.aws_endpoint_url} if s.aws_endpoint_url else {}),
                    "SANDBOX_MODEL_ID": self.parameters["llm"]["defaultModelId"],
                    "HOME": "/tmp",
                },
            )
            limits = CodingLimits(max_attempts=s.coding_max_attempts, poll_seconds=s.poll_seconds)
            return CodingController(
                sandboxes, self.gitea, self.artifacts, self.projects, RealSleeper(), limits
            )
        if role == "verification":
            return VerificationAgent(self.reasoner(role), self.gitea, self.artifacts, self.projects)
        if role == "release":
            return ReleaseAgent(
                self.gitea,
                ArgoCdObserver(s.argocd_url, s.argocd_token),
                HttpSmokeTester(),
                self.ledger,
                self.projects,
                RealSleeper(),
                self.clock,
                ReleaseLimits(poll_seconds=s.poll_seconds),
            )
        raise ValueError(f"no agent for role '{role}'")

    @cached_property
    def ops(self) -> OpsTriageAgent:
        return OpsTriageAgent(
            self.reasoner("ops"),
            self.ledger,
            self.findings,
            self.projects,
            self.events,
            self.idempotency,
            self.clock,
        )

    # --- channels ---------------------------------------------------------------------------

    @cached_property
    def channels(self) -> ChannelService:
        project = self.projects.get(self.settings.default_project)
        return ChannelService(
            self.events,
            GuardrailScreen(self.guardrail),
            self.settings.tenant,
            project.name,
            list(project.environments),
        )

    # --- integrations -----------------------------------------------------------------------

    @cached_property
    def _vault(self) -> SecretsManagerVault:
        return SecretsManagerVault(self.settings.integration_secrets_prefix)

    @cached_property
    def integrations(self) -> IntegrationService:
        return IntegrationService(
            DynamoIntegrationRepository(self.table),
            DynamoWorkflowRepository(self.table),
            self._vault,
            EventTestRequests(self.events),
            self.clock,
            self.settings.tenant,
        )

    @cached_property
    def workflows(self) -> WorkflowService:
        return WorkflowService(
            DynamoWorkflowRepository(self.table),
            DynamoIntegrationRepository(self.table),
            DynamoDeliveryLog(self.table),
            EventTestRequests(self.events),
            self.clock,
            self.settings.tenant,
        )

    @cached_property
    def workflow_runner(self) -> WorkflowRunner:
        s = self.settings
        return WorkflowRunner(
            DynamoWorkflowRepository(self.table),
            DynamoIntegrationRepository(self.table),
            self._vault,
            HttpConnectors(s.integrations_allow_private_addresses),
            DynamoDeliveryLog(self.table),
            RequestTitles(self.use_cases),
            self.idempotency,
            self.clock,
            s.tenant,
            s.gui_url,
        )
