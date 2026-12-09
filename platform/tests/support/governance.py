"""In-memory stand-ins for the governance context's ports."""

from copy import deepcopy
from typing import Any

from factory.contexts.governance.domain.model import (
    AutonomyMode,
    Gate,
    GateContext,
    GateStatus,
    Principal,
)
from factory.contexts.governance.domain.ports import PolicyDocument, UseCaseFacts
from factory.contexts.shared.domain.errors import NotFoundError


class InMemoryGateRepository:
    def __init__(self) -> None:
        self._gates: dict[str, Gate] = {}
        self._interrupts: dict[str, dict[str, Any]] = {}
        self._kill_switch = False

    def save(self, gate: Gate) -> None:
        self._gates[gate.id] = deepcopy(gate)

    def get(self, gate_id: str) -> Gate | None:
        return deepcopy(self._gates.get(gate_id))

    def pending(self, tenant_id: str) -> list[Gate]:
        return deepcopy(
            [
                g
                for g in self._gates.values()
                if g.tenant_id == tenant_id and g.status is GateStatus.PENDING
            ]
        )

    def for_use_case(self, use_case_id: str) -> list[Gate]:
        return deepcopy([g for g in self._gates.values() if g.use_case_id == use_case_id])

    def stash_interrupt(self, use_case_id: str, outcome: dict[str, Any]) -> None:
        self._interrupts[use_case_id] = outcome

    def pop_interrupt(self, use_case_id: str) -> dict[str, Any] | None:
        return self._interrupts.pop(use_case_id, None)

    def kill_switch(self) -> bool:
        return self._kill_switch

    def set_kill_switch(self, on: bool) -> None:
        self._kill_switch = on


class FakePolicy:
    """Modes per stage (APPROVAL unless configured); the kill switch disables everything."""

    def __init__(
        self,
        modes: dict[str, AutonomyMode] | None = None,
        approvers: set[str] | None = None,
        default: AutonomyMode = AutonomyMode.APPROVAL,
    ) -> None:
        self.modes = dict(modes or {})
        self.approvers = set(approvers or ())
        self.default = default
        self.asked: list[GateContext] = []

    def mode(self, context: GateContext) -> AutonomyMode:
        self.asked.append(context)
        if context.kill_switch:
            return AutonomyMode.DISABLED
        return self.modes.get(context.stage, self.default)

    def can_approve(self, principal: Principal, context: GateContext) -> bool:
        return principal.is_admin or principal.id in self.approvers


class FakePolicyAdmin:
    def __init__(self, *documents: PolicyDocument) -> None:
        self.documents = {d.id: d for d in documents}

    def list(self) -> list[PolicyDocument]:
        return list(self.documents.values())

    def update(self, policy_id: str, statement: str) -> None:
        current = self.documents.get(policy_id)
        if current is None:
            raise NotFoundError(f"policy {policy_id} not found")
        self.documents[policy_id] = PolicyDocument(policy_id, current.description, statement)


class RecordingCallback:
    """Serves both `TaskCallback` (governance) and `TaskReporter` (agents)."""

    def __init__(self) -> None:
        self.succeeded: list[tuple[str, dict[str, Any]]] = []
        self.failed: list[tuple[str, str, str]] = []
        self.heartbeats: list[str] = []

    def succeed(self, task_token: str, output: dict[str, Any]) -> None:
        self.succeeded.append((task_token, output))

    def fail(self, task_token: str, error: str, cause: str) -> None:
        self.failed.append((task_token, error, cause))

    def heartbeat(self, task_token: str) -> None:
        self.heartbeats.append(task_token)


class FakeDirectory:
    """What governance sees of use cases."""

    def __init__(self, *facts: UseCaseFacts, running: dict[str, str] | None = None) -> None:
        self._facts = {f.use_case_id: f for f in facts}
        self.running = dict(running or {})
        self.awaiting: list[str] = []
        self.resolved: list[str] = []
        self.notes: list[dict[str, Any]] = []

    def facts(self, use_case_id: str) -> UseCaseFacts:
        if use_case_id not in self._facts:
            raise NotFoundError(f"use case {use_case_id} not found")
        return self._facts[use_case_id]

    def awaiting_approval(self, use_case_id: str) -> None:
        self.awaiting.append(use_case_id)

    def approval_resolved(self, use_case_id: str) -> None:
        self.resolved.append(use_case_id)

    def interrupt_running(self, use_case_id: str) -> str | None:
        return self.running.pop(use_case_id, None)

    def note(
        self, use_case_id: str, kind: str, actor: str, message: str, data: dict[str, Any]
    ) -> None:
        self.notes.append(
            {
                "use_case_id": use_case_id,
                "kind": kind,
                "actor": actor,
                "message": message,
                "data": data,
            }
        )

    @property
    def note_kinds(self) -> list[str]:
        return [n["kind"] for n in self.notes]
