from dataclasses import dataclass

from factory.contexts.agents.domain.model import (
    AgentResult,
    AgentTask,
    Heartbeat,
    Outcome,
    WorkItem,
)
from factory.contexts.agents.domain.ports import CodeHost, ProjectCatalog, Sleeper
from factory.contexts.shared.domain.errors import RetryableError


@dataclass(frozen=True)
class ReviewLimits:
    # Shorter than the workflow's task timeout: the workflow retries the wait until the
    # review window it allows is over.
    window_seconds: int = 6000
    poll_seconds: float = 10


class TechReviewAgent:
    """Waits for a developer to review and merge the pull request. The factory cannot merge:
    its code host port has no such call. A commit pushed after the business approval sends
    the change back for approval instead of being released unseen."""

    def __init__(
        self, code: CodeHost, projects: ProjectCatalog, sleeper: Sleeper, limits: ReviewLimits
    ) -> None:
        self._code, self._projects, self._sleeper, self._limits = code, projects, sleeper, limits

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        number = work.facts.get("pull_request")
        if number is None:
            return AgentResult(Outcome.NEEDS_HUMAN, "There is no pull request to review")
        approved = str(work.facts.get("commit") or "")
        links = {"pullRequest": work.links["pullRequest"]} if "pullRequest" in work.links else {}
        waited = 0.0
        while True:
            pull = self._code.pull_request(project.repository, int(number))
            if approved and pull.head_sha != approved:
                return AgentResult(
                    Outcome.NEEDS_HUMAN,
                    f"PR #{pull.number} changed after the business approval "
                    f"({approved[:10]} -> {pull.head_sha[:10]}): it needs approval again",
                    output={"pullRequest": pull.number, "changedAfterApproval": True},
                    links=links,
                    facts={"commit": pull.head_sha, "changed_after_approval": True},
                )
            if pull.merged and pull.merge_commit_sha:
                who = pull.merged_by or "a developer"
                return AgentResult(
                    Outcome.OK,
                    f"PR #{pull.number} was reviewed and merged by {who}",
                    output={"pullRequest": pull.number, "mergedBy": pull.merged_by},
                    links=links,
                    facts={"merge_commit": pull.merge_commit_sha, "merged_by": pull.merged_by},
                )
            if not pull.open and not pull.merged:
                return AgentResult(
                    Outcome.NEEDS_HUMAN,
                    f"PR #{pull.number} was closed without being merged",
                    output={"pullRequest": pull.number},
                    links=links,
                )
            if waited >= self._limits.window_seconds:
                raise RetryableError(f"PR #{pull.number} still waits for a developer to merge it")
            beat()
            self._sleeper.sleep(self._limits.poll_seconds)
            waited += self._limits.poll_seconds


class ByStage:
    """One worker, several stages: picks the agent by the stage of the task."""

    def __init__(self, agents: dict[str, object]) -> None:
        self._agents = agents

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        return self._agents[task.stage].handle(task, work, beat)  # type: ignore[attr-defined]
