"""Gates, approvals, feedback at any stage, the kill switch and the policy editor."""

from dataclasses import dataclass
from typing import Any

from factory.contexts.governance.domain.model import (
    AutonomyMode,
    Decision,
    Gate,
    GateContext,
    GateStatus,
    Outcome,
    Principal,
    validate_target,
)
from factory.contexts.governance.domain.ports import (
    AutonomyPolicy,
    GateRepository,
    PolicyAdmin,
    PolicyDocument,
    TaskCallback,
    UseCaseDirectory,
)
from factory.contexts.shared.application.ports import Clock, EventPublisher, Idempotency
from factory.contexts.shared.domain.errors import ConflictError, ForbiddenError, NotFoundError
from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.domain.ids import fingerprint, new_id

SOURCE = "factory.governance"
INTERRUPT_STAGE = "interrupt"
INTERRUPTED_ERROR = "Factory.Interrupted"
DISABLED_ERROR = "Factory.Disabled"
POLICY_ACTOR = "policy"


@dataclass(frozen=True)
class GateRequest:
    """One message from the workflow's approval-requests queue."""

    task_token: str
    use_case_id: str
    tenant_id: str
    stage: str
    environment: str
    result: dict[str, Any]


class GovernanceService:
    def __init__(
        self,
        gates: GateRepository,
        policy: AutonomyPolicy,
        policies: PolicyAdmin,
        use_cases: UseCaseDirectory,
        callback: TaskCallback,
        events: EventPublisher,
        idempotency: Idempotency,
        clock: Clock,
    ) -> None:
        self._gates, self._policy, self._policies = gates, policy, policies
        self._use_cases, self._callback, self._events = use_cases, callback, events
        self._idempotency, self._clock = idempotency, clock

    # --- workflow side --------------------------------------------------------------------

    def open_gate(self, request: GateRequest) -> AutonomyMode | None:
        """Answer a gate from policy, or park it for a human. Re-delivered messages are no-ops."""
        key = f"gate#{fingerprint(request.task_token)}"
        if not self._idempotency.claim(key):
            return None
        try:
            return self._answer(request)
        except Exception:
            # The gate was not answered: give the claim back so redelivery can try again.
            self._idempotency.release(key)
            raise

    def _answer(self, request: GateRequest) -> AutonomyMode | None:
        if request.stage == INTERRUPT_STAGE:
            self._resume_after_interrupt(request)
            return None

        facts = self._use_cases.facts(request.use_case_id)
        context = GateContext(
            stage=request.stage,
            environment=request.environment,
            infra_touching=facts.infra_touching,
            security_touching=facts.security_touching,
            needs_human=facts.needs_human or request.result.get("status") == "needs_human",
            guardrail_tripped=facts.guardrail_tripped,
            kill_switch=self._gates.kill_switch(),
        )
        mode = self._policy.mode(context)
        gate = Gate(
            id=new_id("gate"),
            use_case_id=request.use_case_id,
            tenant_id=request.tenant_id,
            title=facts.title,
            context=context,
            task_token=request.task_token,
            mode=mode,
            created_at=self._clock.now(),
            summary=request.result,
        )
        where = f"{request.stage}/{request.environment}"

        if mode is AutonomyMode.DISABLED:
            gate.decide(
                Decision.REJECTED, POLICY_ACTOR, "disabled by policy", None, self._clock.now()
            )
            self._gates.save(gate)
            self._callback.fail(
                request.task_token,
                DISABLED_ERROR,
                f"{where} is disabled by policy or the kill switch",
            )
            self._note(gate, "gate.disabled", POLICY_ACTOR, f"{where} is disabled by policy")
        elif mode in (AutonomyMode.AUTO, AutonomyMode.NOTIFY):
            outcome = gate.decide(Decision.APPROVED, POLICY_ACTOR, "", None, self._clock.now())
            self._gates.save(gate)
            self._callback.succeed(request.task_token, outcome.to_workflow())
            self._note(gate, "gate.auto", POLICY_ACTOR, f"{where} approved by policy ({mode})")
            if mode is AutonomyMode.NOTIFY:
                self._publish(gate, "approval.notified")
        else:
            self._gates.save(gate)
            self._use_cases.awaiting_approval(request.use_case_id)
            self._note(
                gate, "gate.pending", POLICY_ACTOR, f"{where} is waiting for a human approval"
            )
            self._publish(gate, "approval.requested")
        return mode

    def _resume_after_interrupt(self, request: GateRequest) -> None:
        stashed = self._gates.pop_interrupt(request.use_case_id)
        outcome = (
            stashed
            or Outcome(
                Decision.REJECTED, POLICY_ACTOR, AutonomyMode.APPROVAL, "interrupted"
            ).to_workflow()
        )
        self._callback.succeed(request.task_token, outcome)

    # --- human side -----------------------------------------------------------------------

    def decide(
        self,
        gate_id: str,
        principal: Principal,
        decision: Decision,
        feedback: str = "",
        target_stage: str | None = None,
    ) -> Gate:
        gate = self._gates.get(gate_id)
        if gate is None:
            raise NotFoundError(f"approval {gate_id} not found")
        if gate.status is not GateStatus.PENDING:
            raise ConflictError(f"approval {gate_id} was already decided ({gate.status})")
        if not self._policy.can_approve(principal, gate.context):
            raise ForbiddenError(
                f"{principal.id} may not decide {gate.context.stage}/{gate.context.environment}"
            )
        outcome = gate.decide(decision, principal.id, feedback, target_stage, self._clock.now())
        self._gates.save(gate)
        self._callback.succeed(gate.task_token, outcome.to_workflow())
        self._use_cases.approval_resolved(gate.use_case_id)
        self._note(
            gate,
            f"gate.{decision.value}",
            principal.id,
            feedback or f"{decision.value} by {principal.id}",
        )
        self._publish(gate, f"approval.{decision.value}")
        return gate

    def feedback(
        self,
        use_case_id: str,
        principal: Principal,
        kind: str,
        text: str,
        target_stage: str | None = None,
    ) -> str:
        """Comment, send back or stop a use case from any stage. Returns what happened."""
        facts = self._use_cases.facts(use_case_id)
        data = {"kind": kind, "targetStage": target_stage}
        if kind == "comment":
            self._use_cases.note(use_case_id, "feedback.comment", principal.id, text, data)
            return "noted"

        decision = Decision(kind)
        if decision is Decision.APPROVED:
            raise ConflictError("approve through the approvals inbox, not through feedback")
        pending = [
            g for g in self._gates.for_use_case(use_case_id) if g.status is GateStatus.PENDING
        ]
        if pending:
            self.decide(pending[-1].id, principal, decision, text, target_stage)
            return "gate-decided"

        context = GateContext(stage=facts.stage or "", environment="factory")
        if not self._policy.can_approve(principal, context):
            raise ForbiddenError(f"{principal.id} may not interrupt this use case")
        target = (
            validate_target(target_stage, facts.stage or "")
            if decision is Decision.REWORK
            else None
        )
        if decision is Decision.REWORK and target is None:
            raise ConflictError("this stage cannot be reworked; reject the use case instead")
        task_token = self._use_cases.interrupt_running(use_case_id)
        if task_token is None:
            raise ConflictError("nothing is running or waiting for this use case")
        outcome = Outcome(decision, principal.id, AutonomyMode.APPROVAL, text, target)
        self._gates.stash_interrupt(use_case_id, outcome.to_workflow())
        self._callback.fail(task_token, INTERRUPTED_ERROR, text[:250])
        self._use_cases.note(use_case_id, f"feedback.{kind}", principal.id, text, data)
        return "interrupted"

    def pending(self, tenant_id: str) -> list[Gate]:
        return self._gates.pending(tenant_id)

    def history(self, use_case_id: str) -> list[Gate]:
        return self._gates.for_use_case(use_case_id)

    # --- administration -------------------------------------------------------------------

    def kill_switch(self) -> bool:
        return self._gates.kill_switch()

    def set_kill_switch(self, principal: Principal, on: bool) -> None:
        self._require_admin(principal)
        self._gates.set_kill_switch(on)

    def list_policies(self) -> list[PolicyDocument]:
        return self._policies.list()

    def update_policy(self, principal: Principal, policy_id: str, statement: str) -> None:
        self._require_admin(principal)
        self._policies.update(policy_id, statement)

    # --- helpers --------------------------------------------------------------------------

    @staticmethod
    def _require_admin(principal: Principal) -> None:
        if not principal.is_admin:
            raise ForbiddenError("administrators only")

    def _note(self, gate: Gate, kind: str, actor: str, message: str) -> None:
        self._use_cases.note(
            gate.use_case_id,
            kind,
            actor,
            message,
            {
                "gateId": gate.id,
                "stage": gate.context.stage,
                "environment": gate.context.environment,
            },
        )

    def _publish(self, gate: Gate, event_type: str) -> None:
        self._events.publish(
            Event(
                type=event_type,
                source=SOURCE,
                tenant_id=gate.tenant_id,
                use_case_id=gate.use_case_id,
                data={
                    "gateId": gate.id,
                    "stage": gate.context.stage,
                    "environment": gate.context.environment,
                    "mode": gate.mode.value,
                    "title": gate.title,
                },
            )
        )
