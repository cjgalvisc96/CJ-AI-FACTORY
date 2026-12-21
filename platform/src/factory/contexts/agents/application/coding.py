from dataclasses import dataclass

from factory.contexts.agents.application import risk
from factory.contexts.agents.domain.harness import HARNESS_DIR, touches_harness
from factory.contexts.agents.domain.model import (
    AgentResult,
    AgentTask,
    Heartbeat,
    Outcome,
    Project,
    PullRequest,
    SandboxSpec,
    SandboxState,
    WorkItem,
)
from factory.contexts.agents.domain.ports import CodeHost, ProjectCatalog, SandboxRunner, Sleeper
from factory.contexts.shared.application.ports import ArtifactStore


@dataclass(frozen=True)
class CodingLimits:
    max_attempts: int = 3
    sandbox_timeout_seconds: int = 1800
    ci_timeout_seconds: int = 1200
    poll_seconds: float = 10


class CodingController:
    """Never writes code itself. It runs one isolated sandbox Job per attempt, opens the pull
    request, and drives the bounded CI-fix loop; when the loop is exhausted a human takes over."""

    def __init__(
        self,
        sandboxes: SandboxRunner,
        code: CodeHost,
        artifacts: ArtifactStore,
        projects: ProjectCatalog,
        sleeper: Sleeper,
        limits: CodingLimits,
    ) -> None:
        self._sandboxes, self._code, self._artifacts = sandboxes, code, artifacts
        self._projects, self._sleeper, self._limits = projects, sleeper, limits

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        ticket = work.facts.get("ticket_number", work.id)
        title = str(work.facts.get("ticket_title", work.title))
        branch = str(work.facts.get("branch") or f"factory/{ticket}-{risk.slug(title)}")
        spec = (
            self._artifacts.get_text(str(work.facts["spec_key"]))
            if work.facts.get("spec_key")
            else work.description
        )
        instructions = spec + (
            f"\n\n## Reviewer feedback\n\n{task.human_feedback}\n" if task.human_feedback else ""
        )
        facts: dict[str, object] = {"branch": branch}
        links: dict[str, str] = {}

        if changes := work.facts.get("infra_changes"):
            links["infraPullRequest"] = self._propose_infrastructure(
                project, work, list(changes)
            ).url

        # The app's own settings decide how often a task of this complexity may be retried and
        # which models it may use; later attempts move on to the next model in that list.
        attempts = (
            int(work.facts["retries"]) + 1 if "retries" in work.facts else self._limits.max_attempts
        )
        models = [str(m) for m in work.facts.get("models") or [work.model]]
        failure = ""
        for attempt in range(1, attempts + 1):
            model = models[min(attempt, len(models)) - 1]
            state = self._run_sandbox(
                work, project, branch, attempt, instructions + failure, model, beat
            )
            if state.phase != "succeeded":
                failure = f"\n\n## Previous attempt failed in the sandbox\n\n```\n{state.log_tail[-2000:]}\n```\n"
                continue
            pull = self._code.find_pull_request(
                project.repository, branch
            ) or self._code.open_pull_request(
                project.repository,
                branch,
                project.default_branch,
                f"{title} (ticket {ticket})",
                f"Ticket: {work.links.get('ticket') or ticket}\n\nUse case `{work.id}`.\n\n"
                f"{state.result.get('summary', '')}",
            )
            links["pullRequest"] = pull.url
            facts |= {"pull_request": pull.number, "commit": pull.head_sha}
            if touches_harness(self._code.diff(project.repository, pull.number)):
                failure = f"\n\n## The previous attempt changed `{HARNESS_DIR}/`\n\nThat directory belongs to the app's team. Undo every change under it.\n"
                continue
            ci = self._await_ci(project, pull, beat)
            if ci == "success":
                return AgentResult(
                    Outcome.OK,
                    f"PR #{pull.number} is green after {attempt} attempt(s)",
                    output={
                        "pullRequest": pull.number,
                        "attempts": attempt,
                        "degraded": bool(state.result.get("degraded")),
                    },
                    links=links,
                    facts=facts,
                )
            failure = f"\n\n## CI failed on the previous attempt\n\n{ci}\n\nFix the failure without weakening the tests.\n"

        return AgentResult(
            Outcome.NEEDS_HUMAN,
            f"No green pull request after {attempts} attempts",
            output={
                "attempts": attempts,
                **({"pullRequest": facts["pull_request"]} if "pull_request" in facts else {}),
            },
            links=links,
            facts=facts,
        )

    def _run_sandbox(
        self,
        work: WorkItem,
        project: Project,
        branch: str,
        attempt: int,
        instructions: str,
        model: str,
        beat: Heartbeat,
    ) -> SandboxState:
        token = self._code.mint_token(f"sandbox-{work.id}-{attempt}")
        job = self._sandboxes.launch(
            SandboxSpec(
                work.id,
                attempt,
                self._code.clone_url(project.repository),
                branch,
                project.default_branch,
                instructions,
                token,
                model,
            )
        )
        try:
            waited = 0.0
            while (state := self._sandboxes.state(job)).phase == "running":
                if waited >= self._limits.sandbox_timeout_seconds:
                    return SandboxState("failed", log_tail="sandbox timed out")
                beat()
                self._sleeper.sleep(self._limits.poll_seconds)
                waited += self._limits.poll_seconds
            return state
        finally:
            self._code.revoke_token(token)
            self._sandboxes.cleanup(job)

    def _await_ci(self, project: Project, pull: PullRequest, beat: Heartbeat) -> str:
        """Returns "success" or a description of the failure."""
        waited = 0.0
        while waited < self._limits.ci_timeout_seconds:
            head = self._code.pull_request(project.repository, pull.number).head_sha
            status = self._code.statuses(project.repository, head).get(project.ci_context)
            if status and status.state == "success":
                return "success"
            if status and status.state in ("failure", "error"):
                return f"`{project.ci_context}` reported {status.state}: {status.description} {status.url}".strip()
            beat()
            self._sleeper.sleep(self._limits.poll_seconds)
            waited += self._limits.poll_seconds
        return f"`{project.ci_context}` did not report within {self._limits.ci_timeout_seconds}s"

    def _propose_infrastructure(
        self, project: Project, work: WorkItem, changes: list[str]
    ) -> PullRequest:
        """Agents never run Terragrunt. Infrastructure needs arrive as a pull request that the
        pipeline plans and a human approves."""
        branch = f"factory/{work.id}-infra"
        existing = self._code.find_pull_request(project.infra_repository, branch)
        if existing:
            return existing
        body = (
            f"# Infrastructure request for use case `{work.id}`\n\n"
            + "\n".join(f"- {c}" for c in changes)
            + "\n"
        )
        self._code.write_file(
            project.infra_repository,
            f"proposals/{work.id}.md",
            body,
            f"Propose infrastructure for {work.id}",
            branch,
            "main",
        )
        return self._code.open_pull_request(
            project.infra_repository,
            branch,
            "main",
            f"Infrastructure for {work.title}",
            f"Requested by the coding agent for use case `{work.id}`. Plan is produced by the pipeline; apply needs a human approval.\n\n{body}",
        )
