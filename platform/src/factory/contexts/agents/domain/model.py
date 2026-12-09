"""Vocabulary of the agent plane."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from factory.contexts.shared.domain.stages import Stage


class Outcome(StrEnum):
    OK = "ok"
    NEEDS_HUMAN = "needs_human"
    FAILED = "failed"


@dataclass(frozen=True)
class AgentTask:
    """One unit of agent work handed out by the workflow (a task token to answer)."""

    task_token: str
    use_case_id: str
    tenant_id: str
    stage: Stage
    environment: str
    feedback: dict[str, Any] = field(default_factory=dict)

    @property
    def human_feedback(self) -> str:
        return str(self.feedback.get("feedback") or "")


@dataclass(frozen=True)
class WorkItem:
    """The use case as agents see it."""

    id: str
    tenant_id: str
    title: str
    description: str
    project: str
    source: str
    requester: str
    environments: list[str]
    facts: dict[str, Any]
    links: dict[str, str]


@dataclass
class AgentResult:
    outcome: Outcome
    summary: str
    output: dict[str, Any] = field(default_factory=dict)
    links: dict[str, str] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)

    def to_workflow(self) -> dict[str, Any]:
        return {"status": self.outcome.value, "summary": self.summary[:500], **self.output}


Heartbeat = Callable[[], None]


@dataclass(frozen=True)
class LlmReply:
    text: str
    tokens_in: int
    tokens_out: int
    model: str


@dataclass(frozen=True)
class Screened:
    text: str
    blocked: bool
    findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Ticket:
    number: int
    url: str
    title: str


@dataclass(frozen=True)
class PullRequest:
    number: int
    url: str
    head_sha: str
    merged: bool
    open: bool
    merge_commit_sha: str | None = None


@dataclass(frozen=True)
class CommitStatus:
    state: str  # success | failure | pending | error
    description: str = ""
    url: str = ""


@dataclass(frozen=True)
class ScopedToken:
    id: str
    value: str


@dataclass(frozen=True)
class SandboxSpec:
    use_case_id: str
    attempt: int
    repository: str
    branch: str
    base_branch: str
    instructions: str
    git_token: ScopedToken


@dataclass(frozen=True)
class SandboxState:
    phase: str  # running | succeeded | failed
    result: dict[str, Any] = field(default_factory=dict)
    log_tail: str = ""


@dataclass(frozen=True)
class Deployment:
    found: bool
    synced: bool = False
    healthy: bool = False
    degraded: bool = False
    images: tuple[str, ...] = ()
    revision: str = ""

    def runs(self, digest: str) -> bool:
        return (
            self.found
            and self.synced
            and self.healthy
            and any(digest in image for image in self.images)
        )


@dataclass(frozen=True)
class EnvironmentTarget:
    name: str
    application: str
    values_path: str
    health_url: str
    console_url: str = ""


@dataclass(frozen=True)
class Project:
    name: str
    repository: str
    gitops_repository: str
    infra_repository: str
    default_branch: str
    ci_context: str
    image_context: str
    environments: dict[str, EnvironmentTarget]

    def target(self, environment: str) -> EnvironmentTarget:
        return self.environments[environment]


@dataclass(frozen=True)
class DeploymentRecord:
    project: str
    environment: str
    digest: str
    use_case_id: str
    commit: str
    at: datetime


@dataclass(frozen=True)
class Finding:
    id: str
    tenant_id: str
    source: str
    severity: str
    category: str
    title: str
    summary: str
    project: str
    environment: str
    at: datetime
    actionable: bool
    correlated_use_case: str | None = None
    correlated_digest: str | None = None
    use_case_id: str | None = None
