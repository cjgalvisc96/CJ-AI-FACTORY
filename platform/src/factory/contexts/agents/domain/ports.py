from typing import Any, Protocol

from factory.contexts.agents.domain.harness import AppSettings
from factory.contexts.agents.domain.model import (
    CommitStatus,
    Deployment,
    DeploymentRecord,
    Finding,
    LlmReply,
    Project,
    ProjectLoad,
    PullRequest,
    SandboxSpec,
    SandboxState,
    ScopedToken,
    Screened,
    Ticket,
    TicketState,
    WorkItem,
)
from factory.contexts.shared.domain.stages import Stage


class LlmClient(Protocol):
    def complete(
        self, system: str, prompt: str, *, tier: str = "default", max_tokens: int = 2000
    ) -> LlmReply: ...


class Guardrail(Protocol):
    def screen(self, text: str, direction: str = "input") -> Screened: ...


class TicketTracker(Protocol):
    def find_open(self, repository: str, title: str) -> Ticket | None: ...

    def create(self, repository: str, title: str, body: str, labels: list[str]) -> Ticket: ...

    def comment(self, repository: str, number: int, body: str) -> None: ...

    def move(self, repository: str, number: int, status: str) -> None:
        """Put the ticket under one of `TICKET_STATUSES`; a ticket that is gone is ignored."""
        ...


class CodeHost(Protocol):
    def mint_token(self, name: str) -> ScopedToken: ...

    def revoke_token(self, token: ScopedToken) -> None: ...

    def clone_url(self, repository: str) -> str: ...

    def find_pull_request(self, repository: str, branch: str) -> PullRequest | None: ...

    def open_pull_request(
        self, repository: str, branch: str, base: str, title: str, body: str
    ) -> PullRequest: ...

    def pull_request(self, repository: str, number: int) -> PullRequest: ...

    def diff(self, repository: str, number: int) -> str: ...

    def comment(self, repository: str, number: int, body: str) -> None: ...

    def statuses(self, repository: str, sha: str) -> dict[str, CommitStatus]: ...

    def read_file(self, repository: str, path: str, ref: str) -> str | None: ...

    def write_file(
        self, repository: str, path: str, content: str, message: str, branch: str, base: str
    ) -> str:
        """Create or update one file on `branch` (created from `base` when missing); returns the commit sha."""
        ...


class SandboxRunner(Protocol):
    def launch(self, spec: SandboxSpec) -> str: ...

    def state(self, job: str) -> SandboxState: ...

    def cleanup(self, job: str) -> None: ...


class DeploymentObserver(Protocol):
    def status(self, application: str) -> Deployment: ...


class SmokeTester(Protocol):
    def healthy(self, url: str) -> bool: ...


class Sleeper(Protocol):
    def sleep(self, seconds: float) -> None: ...


class ProjectCatalog(Protocol):
    def get(self, name: str) -> Project: ...


class Harness(Protocol):
    def settings(self, project: Project) -> AppSettings | None:
        """The app's own factory settings; None when its repository has not registered."""
        ...


class DeploymentLedger(Protocol):
    def record(self, record: DeploymentRecord) -> None: ...

    def latest(self, project: str, environment: str) -> DeploymentRecord | None: ...

    def list(self, project: str) -> list[DeploymentRecord]: ...


class FindingStore(Protocol):
    def save(self, finding: Finding) -> None: ...

    def list(self, tenant_id: str, limit: int = 100) -> list[Finding]: ...


class UseCaseJournal(Protocol):
    """How agents read and write use cases without importing that context."""

    def work_item(self, use_case_id: str) -> WorkItem: ...

    def load(self, tenant_id: str, project: str) -> ProjectLoad: ...

    def ticket_state(self, use_case_id: str) -> TicketState | None:
        """None while the use case has no ticket, or when the use case is unknown."""
        ...

    def begin(self, use_case_id: str, stage: Stage, environment: str, task_token: str) -> Any:
        """Open a stage run; the returned handle is opaque and goes back into `finish`."""
        ...

    def finish(
        self,
        handle: Any,
        outcome: str,
        summary: str,
        output: dict[str, Any],
        links: dict[str, str],
        facts: dict[str, Any],
        tokens: int,
    ) -> None: ...


class TaskReporter(Protocol):
    def succeed(self, task_token: str, output: dict[str, Any]) -> None: ...

    def fail(self, task_token: str, error: str, cause: str) -> None: ...

    def heartbeat(self, task_token: str) -> None: ...
