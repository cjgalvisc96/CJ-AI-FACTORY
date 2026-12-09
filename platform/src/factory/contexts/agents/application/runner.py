"""Wraps every agent in the same contract: claim the task once, journal the stage run,
answer the workflow's task token, and never leave a token unanswered."""

from typing import Protocol

from factory.contexts.agents.domain.model import (
    AgentResult,
    AgentTask,
    Heartbeat,
    Outcome,
    WorkItem,
)
from factory.contexts.agents.domain.ports import TaskReporter, UseCaseJournal
from factory.contexts.shared.application.ports import Idempotency
from factory.contexts.shared.domain.errors import BudgetExceededError, RetryableError
from factory.contexts.shared.domain.ids import fingerprint

RETRYABLE_ERROR = "Factory.Retryable"
FAILED_ERROR = "Factory.AgentFailed"


class Agent(Protocol):
    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult: ...


class AgentRunner:
    def __init__(
        self, journal: UseCaseJournal, reporter: TaskReporter, idempotency: Idempotency
    ) -> None:
        self._journal, self._reporter, self._idempotency = journal, reporter, idempotency

    def run(self, task: AgentTask, agent: Agent) -> AgentResult | None:
        """Returns None when the task was already taken (a re-delivered message)."""
        key = f"task#{fingerprint(task.task_token)}"
        if not self._idempotency.claim(key):
            return None
        try:
            work = self._journal.work_item(task.use_case_id)
            handle = self._journal.begin(
                task.use_case_id, task.stage, task.environment, task.task_token
            )
        except Exception:
            # Nothing has started yet: give the claim back so the redelivered message is not lost.
            self._idempotency.release(key)
            raise

        def beat() -> None:
            self._reporter.heartbeat(task.task_token)

        try:
            result = agent.handle(task, work, beat)
        except BudgetExceededError as error:
            result = AgentResult(Outcome.NEEDS_HUMAN, str(error))
        except RetryableError as error:
            self._journal.finish(handle, Outcome.FAILED, f"retrying: {error}", {}, {}, {}, 0)
            self._reporter.fail(task.task_token, RETRYABLE_ERROR, str(error)[:250])
            return AgentResult(Outcome.FAILED, str(error))
        except Exception as error:
            self._journal.finish(
                handle, Outcome.FAILED, f"{type(error).__name__}: {error}", {}, {}, {}, 0
            )
            self._reporter.fail(
                task.task_token, FAILED_ERROR, f"{type(error).__name__}: {error}"[:250]
            )
            return AgentResult(Outcome.FAILED, str(error))

        tokens = int(result.output.pop("tokens", 0))
        self._journal.finish(
            handle,
            result.outcome,
            result.summary,
            result.output,
            result.links,
            result.facts,
            tokens,
        )
        if result.outcome is Outcome.FAILED:
            self._reporter.fail(task.task_token, FAILED_ERROR, result.summary[:250])
        else:
            self._reporter.succeed(task.task_token, result.to_workflow())
        return result
