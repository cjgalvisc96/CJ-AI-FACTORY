from typing import Any

import pytest
from fastapi.testclient import TestClient

from factory.contexts.agents.domain.model import EnvironmentTarget
from factory.contexts.governance.application.service import GateRequest, GovernanceService
from factory.contexts.governance.domain.model import AutonomyMode, Principal
from factory.contexts.governance.domain.ports import PolicyDocument
from factory.contexts.shared.domain.errors import ForbiddenError, RetryableError
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.domain.model import RunStatus
from factory.core.bridges import GovernanceDirectory
from factory.presentation.api.app import create_app
from factory.presentation.api.deps import ApiDeps
from tests.support.agents import FakeProjects, InMemoryFindings, InMemoryLedger
from tests.support.builders import TENANT, make_project, make_submit
from tests.support.governance import (
    FakePolicy,
    FakePolicyAdmin,
    InMemoryGateRepository,
    RecordingCallback,
)
from tests.support.integrations import IntegrationsWorld
from tests.support.shared import FakeClock, InMemoryIdempotency, RecordingEvents
from tests.support.usecases import FakeWorkflow, InMemoryUseCaseRepository

PRINCIPALS = {
    "ana-token": Principal("ana", frozenset({"approvers"})),
    "guest-token": Principal("guest"),
    "admin-token": Principal("root", frozenset({"admins"})),
}
ANA = {"Authorization": "Bearer ana-token"}
GUEST = {"Authorization": "Bearer guest-token"}
ADMIN = {"Authorization": "Bearer admin-token"}


class ApiWorld:
    """The real application services over in-memory ports, behind the real FastAPI app."""

    def __init__(self, cors_origins: tuple[str, ...] = ()) -> None:
        self.clock = FakeClock()
        self.events = RecordingEvents()
        self.callback = RecordingCallback()
        self.use_cases = UseCaseService(
            InMemoryUseCaseRepository(), FakeWorkflow(), self.events, self.clock
        )
        self.policy = FakePolicy({"intake": AutonomyMode.AUTO}, approvers={"ana"})
        self.governance = GovernanceService(
            InMemoryGateRepository(),
            self.policy,
            FakePolicyAdmin(PolicyDocument("release-prod", "Who may release to prod", "permit;")),
            GovernanceDirectory(self.use_cases),
            self.callback,
            self.events,
            InMemoryIdempotency(),
            self.clock,
        )
        billing = make_project(
            "billing",
            environments={
                "staging": EnvironmentTarget(
                    "staging", "billing-staging", "envs/staging.yaml", "https://b.test/healthz"
                )
            },
        )
        self.ledger = InMemoryLedger()
        self.findings = InMemoryFindings()
        self.integrations = IntegrationsWorld(self.clock)
        self.usage: list[dict[str, Any]] = []
        deps = ApiDeps(
            tenant=TENANT,
            environment="test",
            use_cases=self.use_cases,
            governance=self.governance,
            policy=self.policy,
            projects=FakeProjects(make_project("shop"), billing),
            ledger=self.ledger,
            findings=self.findings,
            integrations=self.integrations.integration_service,
            workflows=self.integrations.workflow_service,
            channels_url="https://channels.test",
            authenticate=self.authenticate,
            login=self.login,
            token_totals=lambda: [{"model": "fake-model", "tokens": 1200}],
            usage_by_request=lambda: self.usage,
            model_prices={"big": {"input": 3.0, "output": 15.0}},
            queue_depths=lambda: {"intake": 2, "approvals": 0},
            cors_origins=cors_origins,
        )
        self.client = TestClient(create_app(deps))

    @staticmethod
    def authenticate(token: str) -> Principal:
        if token not in PRINCIPALS:
            raise ForbiddenError("invalid token")
        return PRINCIPALS[token]

    @staticmethod
    def login(email: str, password: str) -> dict[str, Any]:
        if email == "down@x.test":
            raise RetryableError("the identity provider is throttling")
        if password != "correct":
            raise ForbiddenError("wrong e-mail or password")
        return {"accessToken": "ana-token", "idToken": None, "expiresIn": 3600}

    def start(self, use_case_id: str = "uc-1", **overrides: Any) -> None:
        self.use_cases.start(make_submit(use_case_id, **overrides))

    def open_gate(
        self, use_case_id: str = "uc-1", stage: str = "spec", env: str = "factory"
    ) -> str:
        """Run a stage to completion and park its gate; returns the gate id."""
        token = f"gate-{use_case_id}-{stage}-{env}"
        run = self.use_cases.begin_stage(use_case_id, Stage(stage), env, f"run-{token}")
        self.use_cases.finish_stage(run, RunStatus.SUCCEEDED, f"{stage} done", {})
        self.governance.open_gate(
            GateRequest(token, use_case_id, TENANT, stage, env, {"status": "ok"})
        )
        return self.governance.history(use_case_id)[-1].id


@pytest.fixture
def world() -> ApiWorld:
    return ApiWorld()


@pytest.fixture
def client(world: ApiWorld) -> TestClient:
    return world.client
