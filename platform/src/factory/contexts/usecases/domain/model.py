"""The UseCase aggregate: one unit of work travelling through the factory."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from factory.contexts.shared.domain.errors import ConflictError, ValidationError
from factory.contexts.shared.domain.stages import Stage


class Status(StrEnum):
    RECEIVED = "RECEIVED"
    TRIAGING = "TRIAGING"
    SPECIFYING = "SPECIFYING"
    IMPLEMENTING = "IMPLEMENTING"
    VERIFYING = "VERIFYING"
    REVIEWING = "REVIEWING"
    RELEASING = "RELEASING"
    MONITORING = "MONITORING"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


TERMINAL = frozenset({Status.MONITORING, Status.REJECTED, Status.FAILED})

STATUS_BY_STAGE: dict[Stage, Status] = {
    Stage.INTAKE: Status.TRIAGING,
    Stage.SPEC: Status.SPECIFYING,
    Stage.IMPLEMENT: Status.IMPLEMENTING,
    Stage.VERIFY: Status.VERIFYING,
    Stage.REVIEW: Status.REVIEWING,
    Stage.RELEASE: Status.RELEASING,
}


class RunStatus(StrEnum):
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    NEEDS_HUMAN = "NEEDS_HUMAN"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"


@dataclass
class StageRun:
    use_case_id: str
    stage: Stage
    environment: str
    attempt: int
    started_at: datetime
    task_token: str
    status: RunStatus = RunStatus.RUNNING
    ended_at: datetime | None = None
    summary: str = ""
    output: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.stage}#{self.environment}#{self.attempt:03d}"

    def finish(self, status: RunStatus, summary: str, output: dict[str, Any], at: datetime) -> None:
        if self.status is not RunStatus.RUNNING:
            raise ConflictError(f"stage run {self.key} already finished as {self.status}")
        self.status, self.summary, self.output, self.ended_at = status, summary, output, at


@dataclass(frozen=True)
class TimelineEntry:
    at: datetime
    kind: str
    actor: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class UseCase:
    id: str
    tenant_id: str
    title: str
    description: str
    source: str
    requester: str
    project: str
    environments: list[str]
    created_at: datetime
    updated_at: datetime
    status: Status = Status.RECEIVED
    stage: Stage | None = None
    environment: str | None = None
    waiting_for_approval: bool = False
    needs_human: bool = False
    infra_touching: bool = False
    security_touching: bool = False
    guardrail_tripped: bool = False
    execution_arn: str | None = None
    links: dict[str, str] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    tokens_used: int = 0

    @classmethod
    def submit(
        cls,
        *,
        id: str,
        tenant_id: str,
        title: str,
        description: str,
        source: str,
        requester: str,
        project: str,
        environments: list[str],
        at: datetime,
    ) -> "UseCase":
        if not title.strip():
            raise ValidationError("a use case needs a title")
        if not environments:
            raise ValidationError("a use case needs at least one target environment")
        return cls(
            id=id,
            tenant_id=tenant_id,
            title=title.strip()[:200],
            description=description.strip(),
            source=source,
            requester=requester,
            project=project,
            environments=environments,
            created_at=at,
            updated_at=at,
        )

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL

    def workflow_started(self, execution_arn: str, at: datetime) -> None:
        if self.execution_arn:
            raise ConflictError(f"use case {self.id} already has a workflow")
        self.execution_arn, self.updated_at = execution_arn, at

    def enter(self, stage: Stage, environment: str, at: datetime) -> None:
        self._ensure_open()
        self.stage, self.environment = stage, environment
        self.status = STATUS_BY_STAGE[stage]
        self.waiting_for_approval = False
        self.updated_at = at

    def stage_finished(self, needs_human: bool, at: datetime) -> None:
        self.needs_human = needs_human
        self.updated_at = at

    def await_approval(self, at: datetime) -> None:
        self._ensure_open()
        self.waiting_for_approval, self.updated_at = True, at

    def approval_resolved(self, at: datetime) -> None:
        self.waiting_for_approval, self.needs_human, self.updated_at = False, False, at

    def learn(self, at: datetime, links: dict[str, str] | None = None, **facts: Any) -> None:
        """Record what a stage found out: ticket, PR, digest, risk flags, links for the GUI."""
        for flag in ("infra_touching", "security_touching", "guardrail_tripped"):
            if facts.pop(flag, False):
                setattr(self, flag, True)  # risk flags only ever ratchet up
        self.facts.update({k: v for k, v in facts.items() if v is not None})
        self.links.update(links or {})
        self.updated_at = at

    def spend(self, tokens: int) -> None:
        self.tokens_used += max(tokens, 0)

    def close(self, status: Status, at: datetime) -> None:
        if status not in TERMINAL:
            raise ValidationError(f"{status} is not a terminal status")
        self.status, self.waiting_for_approval, self.updated_at = status, False, at

    def _ensure_open(self) -> None:
        if self.is_terminal:
            raise ConflictError(f"use case {self.id} is {self.status} and cannot change stage")
