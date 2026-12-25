"""Autonomy and human gates: who or what lets a use case move on."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from factory.contexts.shared.domain.errors import ConflictError, ValidationError
from factory.contexts.shared.domain.stages import Stage


class AutonomyMode(StrEnum):
    AUTO = "AUTO"
    NOTIFY = "NOTIFY"
    APPROVAL = "APPROVAL"
    DISABLED = "DISABLED"


class Decision(StrEnum):
    APPROVED = "approved"
    REWORK = "rework"
    REJECTED = "rejected"


class GateStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REWORK = "REWORK"
    REJECTED = "REJECTED"


STATUS_BY_DECISION = {
    Decision.APPROVED: GateStatus.APPROVED,
    Decision.REWORK: GateStatus.REWORK,
    Decision.REJECTED: GateStatus.REJECTED,
}

REWORKABLE_STAGES = frozenset(
    {Stage.INTAKE, Stage.SPEC, Stage.IMPLEMENT, Stage.VERIFY, Stage.REVIEW}
)


def resolve_mode(*, run: bool, auto: bool, notify: bool) -> AutonomyMode:
    """Most permissive answer the policy store allows; APPROVAL is the default, never AUTO."""
    if not run:
        return AutonomyMode.DISABLED
    if auto:
        return AutonomyMode.AUTO
    if notify:
        return AutonomyMode.NOTIFY
    return AutonomyMode.APPROVAL


@dataclass(frozen=True)
class Principal:
    id: str
    groups: frozenset[str] = frozenset()

    @property
    def is_admin(self) -> bool:
        return "admins" in self.groups


@dataclass(frozen=True)
class GateContext:
    stage: str
    environment: str
    infra_touching: bool = False
    security_touching: bool = False
    needs_human: bool = False
    guardrail_tripped: bool = False
    kill_switch: bool = False

    def as_attributes(self) -> dict[str, str | bool]:
        return {
            "stage": self.stage,
            "environment": self.environment,
            "infraTouching": self.infra_touching,
            "securityTouching": self.security_touching,
            "needsHuman": self.needs_human,
            "guardrailTripped": self.guardrail_tripped,
            "killSwitch": self.kill_switch,
        }


@dataclass(frozen=True)
class Outcome:
    """What a gate tells the workflow."""

    decision: Decision
    actor: str
    mode: AutonomyMode
    feedback: str = ""
    target_stage: str | None = None

    def to_workflow(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "decision": self.decision.value,
            "actor": self.actor,
            "mode": self.mode.value,
            "feedback": self.feedback,
        }
        if self.target_stage:
            body["targetStage"] = self.target_stage
        return body


@dataclass
class Gate:
    id: str
    use_case_id: str
    tenant_id: str
    title: str
    context: GateContext
    task_token: str
    mode: AutonomyMode
    created_at: datetime
    summary: dict[str, Any] = field(default_factory=dict)
    status: GateStatus = GateStatus.PENDING
    decided_by: str | None = None
    decided_at: datetime | None = None
    feedback: str = ""
    target_stage: str | None = None

    def decide(
        self, decision: Decision, actor: str, feedback: str, target_stage: str | None, at: datetime
    ) -> Outcome:
        if self.status is not GateStatus.PENDING:
            raise ConflictError(f"gate {self.id} was already decided ({self.status})")
        if decision is Decision.REWORK:
            target_stage = validate_target(target_stage, self.context.stage)
        else:
            target_stage = None
        self.status = STATUS_BY_DECISION[decision]
        self.decided_by, self.decided_at, self.feedback, self.target_stage = (
            actor,
            at,
            feedback,
            target_stage,
        )
        return Outcome(decision, actor, self.mode, feedback, target_stage)


def validate_target(target_stage: str | None, current_stage: str) -> str | None:
    """Rework goes back to a factory stage; a release gate can only refuse, not rewind."""
    if target_stage is None:
        return current_stage if current_stage in REWORKABLE_STAGES else None
    if target_stage not in REWORKABLE_STAGES:
        raise ValidationError(f"cannot send work back to '{target_stage}'")
    return target_stage
