import re
from dataclasses import dataclass

from factory.contexts.agents.domain.model import (
    AgentResult,
    AgentTask,
    DeploymentRecord,
    EnvironmentTarget,
    Heartbeat,
    Outcome,
    Project,
    WorkItem,
)
from factory.contexts.agents.domain.ports import (
    CodeHost,
    DeploymentLedger,
    DeploymentObserver,
    ProjectCatalog,
    Sleeper,
    SmokeTester,
)
from factory.contexts.shared.application.ports import Clock
from factory.contexts.shared.domain.errors import RetryableError

_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_DIGEST_LINE = re.compile(r"^(\s*digest:)([ \t]*).*$", re.MULTILINE)


@dataclass(frozen=True)
class ReleaseLimits:
    image_timeout_seconds: int = 1200
    rollout_timeout_seconds: int = 900
    approval_timeout_seconds: int = 86400
    poll_seconds: float = 10


def set_digest(values: str, digest: str) -> str:
    """Pin the image digest in an environment's values file, keeping everything else byte for byte."""
    if _DIGEST_LINE.search(values):
        return _DIGEST_LINE.sub(
            lambda m: f'{m.group(1)}{m.group(2) or " "}"{digest}"', values, count=1
        )
    return values.rstrip("\n") + f'\nimage:\n  digest: "{digest}"\n'


class ReleaseBlockedError(Exception):
    """The release cannot proceed and retrying will not change that."""


class ReleaseAgent:
    """Releases by writing to Git and nothing else: it holds no cluster credentials. Argo CD
    syncs the commit, Argo Rollouts decides whether the new version survives, and this agent
    watches the result through the Argo CD API and promotes the same digest onwards."""

    def __init__(
        self,
        code: CodeHost,
        observer: DeploymentObserver,
        smoke: SmokeTester,
        ledger: DeploymentLedger,
        projects: ProjectCatalog,
        sleeper: Sleeper,
        clock: Clock,
        limits: ReleaseLimits,
    ) -> None:
        self._code, self._observer, self._smoke, self._ledger = code, observer, smoke, ledger
        self._projects, self._sleeper, self._clock, self._limits = projects, sleeper, clock, limits

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        target = project.target(task.environment)
        try:
            commit = self._merge_commit(project, work)
        except ReleaseBlockedError as error:
            return AgentResult(Outcome.FAILED, str(error))
        try:
            digest = str(work.facts.get("image_digest") or self._await_image(project, commit, beat))
        except ReleaseBlockedError as error:
            return AgentResult(Outcome.FAILED, str(error), facts={"merge_commit": commit})
        facts = {"image_digest": digest, "merge_commit": commit}
        links = {f"deployment:{target.name}": target.console_url} if target.console_url else {}

        previous = (
            self._code.read_file(
                project.gitops_repository, target.values_path, project.default_branch
            )
            or ""
        )
        desired = set_digest(previous, digest)
        changed = desired != previous
        if changed:
            needs_review = task.feedback.get("mode") == "APPROVAL"
            self._write(project, target, desired, digest, work, needs_review, links, beat)

        if not self._await_rollout(target, digest, beat):
            if changed:
                # Rollouts has already aborted the canary; put Git back so desired state matches reality.
                self._code.write_file(
                    project.gitops_repository,
                    target.values_path,
                    previous,
                    f"Roll back {project.name} in {target.name}: {digest[:19]} did not become healthy ({work.id})",
                    project.default_branch,
                    project.default_branch,
                )
            return AgentResult(
                Outcome.FAILED,
                f"{target.name}: {digest[:19]} did not become healthy"
                + (" and was rolled back" if changed else ""),
                output={"environment": target.name, "digest": digest, "rolledBack": changed},
                links=links,
                facts=facts,
            )
        if not self._smoke.healthy(target.health_url):
            return AgentResult(
                Outcome.FAILED,
                f"{target.name}: rollout finished but the smoke test against {target.health_url} failed",
                output={"environment": target.name, "digest": digest, "rolledBack": False},
                links=links,
                facts=facts,
            )
        self._ledger.record(
            DeploymentRecord(project.name, target.name, digest, work.id, commit, self._clock.now())
        )
        return AgentResult(
            Outcome.OK,
            f"{target.name} runs {digest[:19]}",
            output={"environment": target.name, "digest": digest},
            links=links,
            facts=facts,
        )

    def _merge_commit(self, project: Project, work: WorkItem) -> str:
        """The factory has no way to merge: a developer did, in the tech review."""
        if commit := work.facts.get("merge_commit"):
            return str(commit)
        pull = self._code.pull_request(project.repository, int(work.facts["pull_request"]))
        if not pull.merged or not pull.merge_commit_sha:
            raise ReleaseBlockedError(f"PR #{pull.number} is not merged; a developer merges it")
        return pull.merge_commit_sha

    def _await_image(self, project: Project, commit: str, beat: Heartbeat) -> str:
        """CI publishes the built, scanned and signed image's digest as a commit status."""
        waited = 0.0
        while waited < self._limits.image_timeout_seconds:
            statuses = self._code.statuses(project.repository, commit)
            status = statuses.get(project.image_context)
            if (
                status
                and status.state == "success"
                and (found := _DIGEST.search(status.description))
            ):
                return found.group(0)
            failed = [c for c, s in statuses.items() if s.state in ("failure", "error")]
            if failed:
                # Waiting cannot help: the pipeline that should publish the digest is red.
                raise ReleaseBlockedError(
                    f"CI failed on {commit[:10]} ({', '.join(sorted(failed))}); no image to release"
                )
            beat()
            self._sleeper.sleep(self._limits.poll_seconds)
            waited += self._limits.poll_seconds
        raise RetryableError(f"no image digest was published for {commit[:10]}")

    def _write(
        self,
        project: Project,
        target: EnvironmentTarget,
        desired: str,
        digest: str,
        work: WorkItem,
        needs_review: bool,
        links: dict[str, str],
        beat: Heartbeat,
    ) -> None:
        message = f"Release {project.name} {digest[:19]} to {target.name} ({work.id})"
        base = project.default_branch
        if not needs_review:
            self._code.write_file(
                project.gitops_repository, target.values_path, desired, message, base, base
            )
            return
        # Environments that need approval get a pull request: the VCS review is the second gate.
        branch = f"release/{work.id}-{target.name}"
        self._code.write_file(
            project.gitops_repository, target.values_path, desired, message, branch, base
        )
        pull = self._code.find_pull_request(
            project.gitops_repository, branch
        ) or self._code.open_pull_request(
            project.gitops_repository,
            branch,
            base,
            message,
            f"Promotes the digest verified in earlier environments.\n\nUse case `{work.id}`.",
        )
        links[f"releasePullRequest:{target.name}"] = pull.url
        waited = 0.0
        while not (pull := self._code.pull_request(project.gitops_repository, pull.number)).merged:
            if not pull.open or waited >= self._limits.approval_timeout_seconds:
                raise RetryableError(
                    f"release PR #{pull.number} for {target.name} was closed or timed out"
                )
            beat()
            self._sleeper.sleep(self._limits.poll_seconds)
            waited += self._limits.poll_seconds

    def _await_rollout(self, target: EnvironmentTarget, digest: str, beat: Heartbeat) -> bool:
        waited = 0.0
        seen_new_version = False
        while waited < self._limits.rollout_timeout_seconds:
            status = self._observer.status(target.application)
            if status.runs(digest):
                return True
            seen_new_version = seen_new_version or any(digest in image for image in status.images)
            if seen_new_version and status.degraded:
                return False
            beat()
            self._sleeper.sleep(self._limits.poll_seconds)
            waited += self._limits.poll_seconds
        return False
