from dataclasses import dataclass
from typing import Any, Protocol

from factory.contexts.governance.domain.model import AutonomyMode, Gate, GateContext, Principal


@dataclass(frozen=True)
class UseCaseFacts:
    """What governance needs to know about a use case, read through a port, never imported."""

    use_case_id: str
    tenant_id: str
    title: str
    stage: str | None
    infra_touching: bool
    security_touching: bool
    needs_human: bool
    guardrail_tripped: bool


class UseCaseDirectory(Protocol):
    def facts(self, use_case_id: str) -> UseCaseFacts: ...

    def awaiting_approval(self, use_case_id: str) -> None: ...

    def approval_resolved(self, use_case_id: str) -> None: ...

    def interrupt_running(self, use_case_id: str) -> str | None: ...

    def note(
        self, use_case_id: str, kind: str, actor: str, message: str, data: dict[str, Any]
    ) -> None: ...


class AutonomyPolicy(Protocol):
    def mode(self, context: GateContext) -> AutonomyMode: ...

    def can_approve(self, principal: Principal, context: GateContext) -> bool: ...


@dataclass(frozen=True)
class PolicyDocument:
    id: str
    description: str
    statement: str


class PolicyAdmin(Protocol):
    def list(self) -> list[PolicyDocument]: ...

    def update(self, policy_id: str, statement: str) -> None: ...


class GateRepository(Protocol):
    def save(self, gate: Gate) -> None: ...

    def get(self, gate_id: str) -> Gate | None: ...

    def pending(self, tenant_id: str) -> list[Gate]: ...

    def for_use_case(self, use_case_id: str) -> list[Gate]: ...

    def stash_interrupt(self, use_case_id: str, outcome: dict[str, Any]) -> None: ...

    def pop_interrupt(self, use_case_id: str) -> dict[str, Any] | None: ...

    def kill_switch(self) -> bool: ...

    def set_kill_switch(self, on: bool) -> None: ...


class TaskCallback(Protocol):
    def succeed(self, task_token: str, output: dict[str, Any]) -> None: ...

    def fail(self, task_token: str, error: str, cause: str) -> None: ...

    def heartbeat(self, task_token: str) -> None: ...
