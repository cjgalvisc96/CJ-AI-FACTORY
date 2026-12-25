"""Small builders for the objects most tests need, with sensible defaults."""

import json
from datetime import datetime
from typing import Any

from factory.contexts.agents.application.reasoning import Reasoner
from factory.contexts.agents.domain.harness import AppSettings, TaskLevel
from factory.contexts.agents.domain.model import (
    AgentTask,
    EnvironmentTarget,
    Project,
    WorkItem,
)
from factory.contexts.governance.domain.model import AutonomyMode, Gate, GateContext
from factory.contexts.governance.domain.ports import UseCaseFacts
from factory.contexts.shared.domain.stages import FACTORY_ENVIRONMENT, Stage
from factory.contexts.usecases.application.service import SubmitUseCase
from factory.contexts.usecases.domain.model import UseCase
from tests.support.agents import FakeGuardrail, ScriptedLlm
from tests.support.shared import T0, FakeMetrics, RecordingAudit

TENANT = "acme"
DIGEST = "sha256:" + "a" * 64
OTHER_DIGEST = "sha256:" + "b" * 64


def make_use_case(use_case_id: str = "uc-1", at: datetime = T0, **overrides: Any) -> UseCase:
    arguments: dict[str, Any] = {
        "id": use_case_id,
        "tenant_id": TENANT,
        "title": "Add CSV export",
        "description": "Customers want to export orders as CSV.",
        "source": "gui",
        "requester": "ana",
        "project": "shop",
        "environments": ["dev", "prod"],
        "at": at,
    }
    return UseCase.submit(**(arguments | overrides))


def make_submit(use_case_id: str | None = "uc-1", **overrides: Any) -> SubmitUseCase:
    arguments: dict[str, Any] = {
        "tenant_id": TENANT,
        "title": "Add CSV export",
        "description": "Customers want to export orders as CSV.",
        "source": "gui",
        "requester": "ana",
        "project": "shop",
        "environments": ["dev", "prod"],
        "use_case_id": use_case_id,
    }
    return SubmitUseCase(**(arguments | overrides))


def make_project(name: str = "shop", **overrides: Any) -> Project:
    arguments: dict[str, Any] = {
        "name": name,
        "repository": f"factory/{name}",
        "gitops_repository": f"factory/{name}-gitops",
        "infra_repository": "factory/infra-live",
        "default_branch": "main",
        "ci_context": "ci/build",
        "image_context": "ci/image",
        "environments": {
            "dev": EnvironmentTarget(
                "dev",
                f"{name}-dev",
                "envs/dev/values.yaml",
                f"https://dev.{name}.test/healthz",
                f"https://argo.test/applications/{name}-dev",
            ),
            "prod": EnvironmentTarget(
                "prod", f"{name}-prod", "envs/prod/values.yaml", f"https://{name}.test/healthz"
            ),
        },
    }
    return Project(**(arguments | overrides))


def make_settings(**overrides: Any) -> AppSettings:
    arguments: dict[str, Any] = {
        "app": "shop",
        "enabled": True,
        "owner": "shop-owners",
        "business_reviewers": "shop-business",
        "tech_reviewers": "shop-developers",
        "open_tasks": 3,
        "monthly_budget": 200.0,
        "levels": {
            "low": TaskLevel(("small",), 5.0, 1, 24),
            "medium": TaskLevel(("small", "default"), 30.0, 2, 72),
            "high": TaskLevel(("default",), 100.0, 3, 168),
        },
    }
    return AppSettings(**(arguments | overrides))


def make_work(use_case_id: str = "uc-1", **overrides: Any) -> WorkItem:
    arguments: dict[str, Any] = {
        "id": use_case_id,
        "tenant_id": TENANT,
        "title": "Add CSV export",
        "description": "Customers want to export orders as CSV.",
        "project": "shop",
        "source": "gui",
        "requester": "ana",
        "environments": ["dev", "prod"],
        "facts": {},
        "links": {},
    }
    return WorkItem(**(arguments | overrides))


def make_task(
    stage: Stage = Stage.INTAKE,
    use_case_id: str = "uc-1",
    environment: str = FACTORY_ENVIRONMENT,
    feedback: str = "",
    task_token: str = "token-1",
    **extra_feedback: Any,
) -> AgentTask:
    body = ({"feedback": feedback} if feedback else {}) | extra_feedback
    return AgentTask(task_token, use_case_id, TENANT, stage, environment, body)


def make_gate(gate_id: str = "gate-1", stage: str = "spec", **overrides: Any) -> Gate:
    arguments: dict[str, Any] = {
        "id": gate_id,
        "use_case_id": "uc-1",
        "tenant_id": TENANT,
        "title": "Add CSV export",
        "context": GateContext(stage, FACTORY_ENVIRONMENT),
        "task_token": "gate-token",
        "mode": AutonomyMode.APPROVAL,
        "created_at": T0,
    }
    return Gate(**(arguments | overrides))


def make_facts(
    use_case_id: str = "uc-1", stage: str | None = "spec", **flags: bool
) -> UseCaseFacts:
    arguments: dict[str, Any] = {
        "use_case_id": use_case_id,
        "tenant_id": TENANT,
        "title": "Add CSV export",
        "stage": stage,
        "infra_touching": False,
        "security_touching": False,
        "needs_human": False,
        "guardrail_tripped": False,
    }
    return UseCaseFacts(**(arguments | flags))


def make_reasoner(
    *replies: Any,
    guardrail: FakeGuardrail | None = None,
    metrics: FakeMetrics | None = None,
    audit: RecordingAudit | None = None,
    use_case_budget: int = 100_000,
    daily_budget: int = 1_000_000,
    prices: dict[str, dict[str, float]] | None = None,
) -> tuple[Reasoner, ScriptedLlm]:
    """A real Reasoner over a scripted model. Dict replies are sent as JSON."""
    llm = ScriptedLlm(*(json.dumps(r) if isinstance(r, dict) else r for r in replies))
    reasoner = Reasoner(
        llm,
        guardrail or FakeGuardrail(),
        audit or RecordingAudit(),
        metrics or FakeMetrics(),
        use_case_budget,
        daily_budget,
        prices or {},
    )
    return reasoner, llm
