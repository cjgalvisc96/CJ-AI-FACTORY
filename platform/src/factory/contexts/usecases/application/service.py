"""Use cases of the usecases context: submit work, drive it through stages, read it back."""

from dataclasses import dataclass
from typing import Any

from factory.contexts.shared.application.ports import Clock, EventPublisher
from factory.contexts.shared.domain.errors import NotFoundError
from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.domain.ids import new_id
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.domain.model import (
    RunStatus,
    StageRun,
    Status,
    TimelineEntry,
    UseCase,
)
from factory.contexts.usecases.domain.ports import UseCaseRepository, WorkflowEngine

SOURCE = "factory.usecases"


@dataclass(frozen=True)
class SubmitUseCase:
    tenant_id: str
    title: str
    description: str
    source: str
    requester: str
    project: str
    environments: list[str]
    use_case_id: str | None = None


@dataclass(frozen=True)
class UseCaseView:
    use_case: UseCase
    runs: list[StageRun]
    timeline: list[TimelineEntry]


class UseCaseService:
    def __init__(
        self,
        repository: UseCaseRepository,
        workflow: WorkflowEngine,
        events: EventPublisher,
        clock: Clock,
    ) -> None:
        self._repo, self._workflow, self._events, self._clock = repository, workflow, events, clock

    # --- commands -------------------------------------------------------------------------

    def request(self, command: SubmitUseCase) -> str:
        """Front door for the API and channels: announce the request; intake buffering does the rest."""
        use_case_id = command.use_case_id or new_id("uc")
        self._events.publish(
            Event(
                type="usecase.requested",
                source=SOURCE,
                tenant_id=command.tenant_id,
                use_case_id=use_case_id,
                data={
                    "title": command.title,
                    "description": command.description,
                    "source": command.source,
                    "requester": command.requester,
                    "project": command.project,
                    "environments": command.environments,
                },
            )
        )
        return use_case_id

    def start(self, command: SubmitUseCase) -> UseCase:
        """Create the use case and start its workflow. Safe to call again for the same id."""
        use_case_id = command.use_case_id or new_id("uc")
        existing = self._repo.get(use_case_id)
        if existing and existing.execution_arn:
            return existing
        now = self._clock.now()
        use_case = existing or UseCase.submit(
            id=use_case_id,
            tenant_id=command.tenant_id,
            title=command.title,
            description=command.description,
            source=command.source,
            requester=command.requester,
            project=command.project,
            environments=command.environments,
            at=now,
        )
        self._repo.save(use_case)
        use_case.workflow_started(self._workflow.start(use_case), now)
        self._repo.save(use_case)
        self._note(
            use_case.id, "usecase.received", command.requester, f"Received from {command.source}"
        )
        return use_case

    def begin_stage(
        self, use_case_id: str, stage: Stage, environment: str, task_token: str
    ) -> StageRun:
        use_case = self._require(use_case_id)
        now = self._clock.now()
        attempt = 1 + sum(
            1
            for r in self._repo.runs(use_case_id)
            if (r.stage, r.environment) == (stage, environment)
        )
        run = StageRun(use_case_id, stage, environment, attempt, now, task_token)
        use_case.enter(stage, environment, now)
        self._repo.save(use_case)
        self._repo.save_run(run)
        self._note(
            use_case_id,
            "stage.started",
            f"agent:{stage}",
            f"{stage} started ({environment}, attempt {attempt})",
        )
        self._events.publish(
            Event(
                type="stage.started",
                source=SOURCE,
                tenant_id=use_case.tenant_id,
                use_case_id=use_case.id,
                data={"stage": stage, "environment": environment, "attempt": attempt},
            )
        )
        return run

    def finish_stage(
        self,
        run: StageRun,
        status: RunStatus,
        summary: str,
        output: dict[str, Any],
        *,
        links: dict[str, str] | None = None,
        facts: dict[str, Any] | None = None,
        tokens: int = 0,
    ) -> None:
        use_case = self._require(run.use_case_id)
        now = self._clock.now()
        run.finish(status, summary, output, now)
        use_case.learn(now, links, **(facts or {}))
        use_case.spend(tokens)
        use_case.stage_finished(status is RunStatus.NEEDS_HUMAN, now)
        self._repo.save_run(run)
        self._repo.save(use_case)
        self._note(
            run.use_case_id,
            f"stage.{status.lower()}",
            f"agent:{run.stage}",
            summary,
            {"environment": run.environment},
        )
        self._events.publish(
            Event(
                type=f"stage.{status.lower()}",
                source=SOURCE,
                tenant_id=use_case.tenant_id,
                use_case_id=use_case.id,
                data={
                    "stage": run.stage,
                    "environment": run.environment,
                    "attempt": run.attempt,
                    "summary": summary,
                },
            )
        )

    def interrupt_running(self, use_case_id: str) -> str | None:
        """Mark the in-flight stage run interrupted and hand back its task token, if any."""
        running = [r for r in self._repo.runs(use_case_id) if r.status is RunStatus.RUNNING]
        if not running:
            return None
        run = running[-1]
        run.finish(RunStatus.INTERRUPTED, "Interrupted by human feedback", {}, self._clock.now())
        self._repo.save_run(run)
        return run.task_token

    def awaiting_approval(self, use_case_id: str) -> None:
        use_case = self._require(use_case_id)
        use_case.await_approval(self._clock.now())
        self._repo.save(use_case)

    def approval_resolved(self, use_case_id: str) -> None:
        use_case = self._require(use_case_id)
        use_case.approval_resolved(self._clock.now())
        self._repo.save(use_case)

    def close(self, use_case_id: str, status: Status, reason: str) -> None:
        use_case = self._require(use_case_id)
        if use_case.is_terminal:
            return
        use_case.close(status, self._clock.now())
        self._repo.save(use_case)
        self._note(use_case_id, f"usecase.{status.lower()}", "workflow", reason)

    def note(
        self,
        use_case_id: str,
        kind: str,
        actor: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        self._require(use_case_id)
        self._note(use_case_id, kind, actor, message, data)

    # --- queries --------------------------------------------------------------------------

    def get(self, use_case_id: str) -> UseCase:
        return self._require(use_case_id)

    def view(self, use_case_id: str) -> UseCaseView:
        use_case = self._require(use_case_id)
        return UseCaseView(use_case, self._repo.runs(use_case_id), self._repo.timeline(use_case_id))

    def list(self, tenant_id: str, limit: int = 100) -> list[UseCase]:
        return self._repo.list(tenant_id, limit)

    # --- helpers --------------------------------------------------------------------------

    def _require(self, use_case_id: str) -> UseCase:
        use_case = self._repo.get(use_case_id)
        if use_case is None:
            raise NotFoundError(f"use case {use_case_id} not found")
        return use_case

    def _note(
        self,
        use_case_id: str,
        kind: str,
        actor: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        self._repo.append(
            use_case_id, TimelineEntry(self._clock.now(), kind, actor, message, data or {})
        )
