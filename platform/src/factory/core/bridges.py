"""Adapters between bounded contexts. Contexts never import each other; the composition root
connects them here, through the ports each context declares for what it needs from outside."""

from typing import Any

from factory.contexts.agents.domain.model import Outcome, ProjectLoad, TicketState, WorkItem
from factory.contexts.governance.domain.ports import UseCaseFacts
from factory.contexts.shared.application.ports import Clock, Metrics
from factory.contexts.shared.domain.errors import NotFoundError
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.domain.model import TERMINAL, RunStatus, StageRun, Status

_RUN_STATUS = {
    Outcome.OK: RunStatus.SUCCEEDED,
    Outcome.NEEDS_HUMAN: RunStatus.NEEDS_HUMAN,
    Outcome.FAILED: RunStatus.FAILED,
}
_CLOSED_TICKET = {
    Status.MONITORING: "completed",
    Status.FAILED: "failed",
    Status.REJECTED: "cancelled",
}


class GovernanceDirectory:
    """governance -> usecases"""

    def __init__(self, use_cases: UseCaseService) -> None:
        self._use_cases = use_cases

    def facts(self, use_case_id: str) -> UseCaseFacts:
        u = self._use_cases.get(use_case_id)
        return UseCaseFacts(
            u.id,
            u.tenant_id,
            u.title,
            u.stage,
            u.infra_touching,
            u.security_touching,
            u.needs_human,
            u.guardrail_tripped,
        )

    def awaiting_approval(self, use_case_id: str) -> None:
        self._use_cases.awaiting_approval(use_case_id)

    def approval_resolved(self, use_case_id: str) -> None:
        self._use_cases.approval_resolved(use_case_id)

    def interrupt_running(self, use_case_id: str) -> str | None:
        return self._use_cases.interrupt_running(use_case_id)

    def note(
        self, use_case_id: str, kind: str, actor: str, message: str, data: dict[str, Any]
    ) -> None:
        self._use_cases.note(use_case_id, kind, actor, message, data)


class AgentJournal:
    """agents -> usecases"""

    def __init__(self, use_cases: UseCaseService, metrics: Metrics, clock: Clock) -> None:
        self._use_cases, self._metrics, self._clock = use_cases, metrics, clock

    def work_item(self, use_case_id: str) -> WorkItem:
        u = self._use_cases.get(use_case_id)
        return WorkItem(
            u.id,
            u.tenant_id,
            u.title,
            u.description,
            u.project,
            u.source,
            u.requester,
            u.environments,
            dict(u.facts),
            dict(u.links),
        )

    def load(self, tenant_id: str, project: str) -> ProjectLoad:
        now = self._clock.now()
        mine = [u for u in self._use_cases.list(tenant_id, 1000) if u.project == project]
        return ProjectLoad(
            sum(u.status not in TERMINAL for u in mine),
            tuple(
                u.id
                for u in mine
                if (u.created_at.year, u.created_at.month) == (now.year, now.month)
            ),
        )

    def ticket_state(self, use_case_id: str) -> TicketState | None:
        try:
            u = self._use_cases.get(use_case_id)
        except NotFoundError:
            return None
        number = u.facts.get("ticket_number")
        if number is None:
            return None
        if u.status in _CLOSED_TICKET:
            status = _CLOSED_TICKET[u.status]
        elif u.waiting_for_approval:
            # A gate a person must answer: either the stage asked for help, or it is a review.
            status = "awaiting input" if u.needs_human else "awaiting review"
        elif u.status is Status.REVIEWING:
            status = "awaiting tech review"
        elif u.status in (Status.RECEIVED, Status.TRIAGING):
            status = "queued"
        else:
            status = "in progress"
        return TicketState(u.project, int(number), status)

    def begin(self, use_case_id: str, stage: Stage, environment: str, task_token: str) -> StageRun:
        return self._use_cases.begin_stage(use_case_id, stage, environment, task_token)

    def finish(
        self,
        handle: StageRun,
        outcome: str,
        summary: str,
        output: dict[str, Any],
        links: dict[str, str],
        facts: dict[str, Any],
        tokens: int,
    ) -> None:
        self._use_cases.finish_stage(
            handle,
            _RUN_STATUS[Outcome(outcome)],
            summary,
            output,
            links=links,
            facts=facts,
            tokens=tokens,
        )
        if handle.ended_at:
            seconds = (handle.ended_at - handle.started_at).total_seconds()
            self._metrics.record_stage(handle.use_case_id, handle.stage, outcome, seconds)


class RequestTitles:
    """integrations -> usecases"""

    def __init__(self, use_cases: UseCaseService) -> None:
        self._use_cases = use_cases

    def title(self, use_case_id: str) -> str:
        try:
            return self._use_cases.get(use_case_id).title
        except NotFoundError:
            return ""
