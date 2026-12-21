"""In-memory stand-ins for the agents context's ports."""

from dataclasses import replace
from typing import Any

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
from factory.contexts.shared.domain.errors import NotFoundError
from factory.contexts.shared.domain.stages import Stage


class ScriptedLlm:
    """Returns queued replies in order; a string is wrapped, an exception is raised."""

    def __init__(self, *replies: str | LlmReply | Exception) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(
        self, system: str, prompt: str, *, tier: str = "default", max_tokens: int = 2000
    ) -> LlmReply:
        self.calls.append({"system": system, "prompt": prompt, "tier": tier})
        if not self.replies:
            raise AssertionError("the model was asked more often than the test scripted")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return LlmReply(reply, tokens_in=100, tokens_out=20, model="fake-model")
        return reply

    @property
    def prompts(self) -> list[str]:
        return [c["prompt"] for c in self.calls]


class FakeGuardrail:
    """Blocks text containing a blocked term and replaces the configured redactions."""

    def __init__(self, blocked: tuple[str, ...] = (), redact: dict[str, str] | None = None) -> None:
        self.blocked, self.redact = blocked, dict(redact or {})
        self.calls: list[tuple[str, str]] = []

    def screen(self, text: str, direction: str = "input") -> Screened:
        self.calls.append((direction, text))
        hits = tuple(term for term in self.blocked if term in text)
        if hits:
            return Screened(text, True, tuple(f"blocked:{term}" for term in hits))
        findings = tuple(f"redacted:{term}" for term in self.redact if term in text)
        for term, replacement in self.redact.items():
            text = text.replace(term, replacement)
        return Screened(text, False, findings)


class FakeTickets:
    def __init__(self) -> None:
        self.tickets: dict[str, list[Ticket]] = {}
        self.created: list[dict[str, Any]] = []
        self.comments: list[tuple[str, int, str]] = []
        self.searches: list[tuple[str, str]] = []
        self.moves: list[tuple[str, int, str]] = []

    def add(self, repository: str, title: str) -> Ticket:
        number = 1 + sum(len(v) for v in self.tickets.values())
        ticket = Ticket(number, f"https://tickets.test/task/{number}", title)
        self.tickets.setdefault(repository, []).append(ticket)
        return ticket

    def find_open(self, repository: str, title: str) -> Ticket | None:
        self.searches.append((repository, title))
        return next((t for t in self.tickets.get(repository, []) if t.title == title), None)

    def create(self, repository: str, title: str, body: str, labels: list[str]) -> Ticket:
        ticket = self.add(repository, title)
        self.created.append(
            {"repository": repository, "title": title, "body": body, "labels": labels}
        )
        return ticket

    def comment(self, repository: str, number: int, body: str) -> None:
        self.comments.append((repository, number, body))

    def move(self, repository: str, number: int, status: str) -> None:
        self.moves.append((repository, number, status))


class FakeCodeHost:
    """Repositories, branches, pull requests, commit statuses and scoped tokens in memory.
    Merging a pull request copies its branch onto the base, as a real host would. Only a test
    can merge (`developer_merges`): the port the factory sees has no such call."""

    def __init__(self, produces_merge_commits: bool = True) -> None:
        self.produces_merge_commits = produces_merge_commits
        self.minted: list[ScopedToken] = []
        self.revoked: list[ScopedToken] = []
        self.opened: list[dict[str, Any]] = []
        self.comments: list[tuple[str, int, str]] = []
        self.writes: list[dict[str, Any]] = []
        self.diffs: dict[tuple[str, int], str] = {}
        self._branches: dict[tuple[str, str], dict[str, str]] = {}
        self._pulls: dict[tuple[str, int], dict[str, Any]] = {}
        self._future: dict[tuple[str, int], list[PullRequest]] = {}
        self._statuses: dict[tuple[str, str], list[dict[str, CommitStatus]]] = {}

    # --- arrange ---------------------------------------------------------------------------

    def seed_file(self, repository: str, path: str, content: str, branch: str = "main") -> None:
        self._branches.setdefault((repository, branch), {})[path] = content

    def seed_pull_request(
        self, repository: str, branch: str, base: str = "main", **changes: Any
    ) -> PullRequest:
        number = 1 + len(self._pulls)
        pull = PullRequest(
            number, f"https://git.test/{repository}/pulls/{number}", f"sha-{number}", False, True
        )
        pull = replace(pull, **changes)
        self._pulls[(repository, number)] = {"pull": pull, "branch": branch, "base": base}
        return pull

    def developer_merges(self, repository: str, number: int, by: str = "dana") -> None:
        entry = self._pulls[(repository, number)]
        entry["pull"] = replace(
            entry["pull"],
            merged=True,
            open=False,
            merge_commit_sha=f"merge-{number}" if self.produces_merge_commits else None,
            merged_by=by,
        )
        self._copy_branch(repository, entry["branch"], entry["base"])

    def then_pull_request(self, repository: str, number: int, *states: PullRequest) -> None:
        """Later reads of the pull request return these states in turn; the last one sticks."""
        self._future[(repository, number)] = list(states)

    def set_statuses(self, repository: str, sha: str, *snapshots: dict[str, CommitStatus]) -> None:
        """Each read of the commit's statuses returns the next snapshot; the last one sticks."""
        self._statuses[(repository, sha)] = list(snapshots)

    def file(self, repository: str, path: str, branch: str = "main") -> str | None:
        return self._branches.get((repository, branch), {}).get(path)

    # --- CodeHost --------------------------------------------------------------------------

    def mint_token(self, name: str) -> ScopedToken:
        token = ScopedToken(name, f"secret-{name}")
        self.minted.append(token)
        return token

    def revoke_token(self, token: ScopedToken) -> None:
        self.revoked.append(token)

    def clone_url(self, repository: str) -> str:
        return f"https://git.test/{repository}.git"

    def find_pull_request(self, repository: str, branch: str) -> PullRequest | None:
        return next(
            (
                entry["pull"]
                for (repo, _), entry in self._pulls.items()
                if repo == repository and entry["branch"] == branch and entry["pull"].open
            ),
            None,
        )

    def open_pull_request(
        self, repository: str, branch: str, base: str, title: str, body: str
    ) -> PullRequest:
        pull = self.seed_pull_request(repository, branch, base)
        self.opened.append(
            {"repository": repository, "branch": branch, "base": base, "title": title, "body": body}
        )
        return pull

    def pull_request(self, repository: str, number: int) -> PullRequest:
        entry = self._pulls[(repository, number)]
        future = self._future.get((repository, number))
        if future:
            entry["pull"] = future.pop(0) if len(future) > 1 else future[0]
            if entry["pull"].merged:
                self._copy_branch(repository, entry["branch"], entry["base"])
        return entry["pull"]

    def diff(self, repository: str, number: int) -> str:
        return self.diffs.get((repository, number), "")

    def comment(self, repository: str, number: int, body: str) -> None:
        self.comments.append((repository, number, body))

    def statuses(self, repository: str, sha: str) -> dict[str, CommitStatus]:
        snapshots = self._statuses.get((repository, sha))
        if not snapshots:
            return {}
        return snapshots.pop(0) if len(snapshots) > 1 else snapshots[0]

    def read_file(self, repository: str, path: str, ref: str) -> str | None:
        return self.file(repository, path, ref)

    def write_file(
        self, repository: str, path: str, content: str, message: str, branch: str, base: str
    ) -> str:
        if (repository, branch) not in self._branches:
            self._copy_branch(repository, base, branch)
        self._branches.setdefault((repository, branch), {})[path] = content
        self.writes.append(
            {
                "repository": repository,
                "path": path,
                "content": content,
                "message": message,
                "branch": branch,
                "base": base,
            }
        )
        return f"commit-{len(self.writes)}"

    def _copy_branch(self, repository: str, source: str, target: str) -> None:
        files = self._branches.get((repository, source), {})
        self._branches.setdefault((repository, target), {}).update(files)


SUCCEEDED = SandboxState("succeeded", {"summary": "Implemented the change"})


class FakeSandboxes:
    """Each launch plays the next scripted run: the states its job reports, the last one sticking."""

    def __init__(self, *runs: list[SandboxState]) -> None:
        self._script = list(runs)
        self._jobs: dict[str, list[SandboxState]] = {}
        self.launched: list[SandboxSpec] = []
        self.cleaned: list[str] = []

    def launch(self, spec: SandboxSpec) -> str:
        self.launched.append(spec)
        job = f"job-{len(self.launched)}"
        self._jobs[job] = self._script.pop(0) if self._script else [SUCCEEDED]
        return job

    def state(self, job: str) -> SandboxState:
        states = self._jobs[job]
        return states.pop(0) if len(states) > 1 else states[0]

    def cleanup(self, job: str) -> None:
        self.cleaned.append(job)


class FakeObserver:
    """Reports the scripted deployment states in turn; the last one sticks."""

    def __init__(self, *states: Deployment) -> None:
        self._states = list(states) or [Deployment(found=False)]
        self.asked: list[str] = []

    def status(self, application: str) -> Deployment:
        self.asked.append(application)
        return self._states.pop(0) if len(self._states) > 1 else self._states[0]


class FakeSmoke:
    def __init__(self, healthy: bool = True) -> None:
        self.is_healthy = healthy
        self.urls: list[str] = []

    def healthy(self, url: str) -> bool:
        self.urls.append(url)
        return self.is_healthy


class FakeSleeper:
    def __init__(self) -> None:
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


class FakeProjects:
    def __init__(self, *projects: Project) -> None:
        self._projects = {p.name: p for p in projects}

    def get(self, name: str) -> Project:
        if name not in self._projects:
            raise NotFoundError(f"project '{name}' is not in the catalog")
        return self._projects[name]

    def names(self) -> list[str]:
        return list(self._projects)


class FakeHarness:
    """An app's settings as its repository would hold them; an Exception is raised instead."""

    def __init__(self, settings: AppSettings | Exception | None = None) -> None:
        self.value = settings

    def settings(self, project: Project) -> AppSettings | None:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class InMemoryLedger:
    def __init__(self, *records: DeploymentRecord) -> None:
        self.records = list(records)

    def record(self, record: DeploymentRecord) -> None:
        self.records.append(record)

    def latest(self, project: str, environment: str) -> DeploymentRecord | None:
        return next((r for r in self.list(project) if r.environment == environment), None)

    def list(self, project: str) -> list[DeploymentRecord]:
        return sorted(
            (r for r in self.records if r.project == project), key=lambda r: r.at, reverse=True
        )


class InMemoryFindings:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def save(self, finding: Finding) -> None:
        self.findings.append(finding)

    def list(self, tenant_id: str, limit: int = 100) -> list[Finding]:
        return [f for f in self.findings if f.tenant_id == tenant_id][:limit]


class FakeJournal:
    """What agents see of use cases: work items in, stage runs out."""

    def __init__(self, *work_items: WorkItem) -> None:
        self._work = {w.id: w for w in work_items}
        self.loads: dict[str, ProjectLoad] = {}
        self.ticket_states: dict[str, TicketState] = {}
        self.begun: list[tuple[str, Stage, str, str]] = []
        self.finished: list[dict[str, Any]] = []

    def ticket_state(self, use_case_id: str) -> TicketState | None:
        return self.ticket_states.get(use_case_id)

    def load(self, tenant_id: str, project: str) -> ProjectLoad:
        return self.loads.get(project, ProjectLoad(1, ()))

    def work_item(self, use_case_id: str) -> WorkItem:
        if use_case_id not in self._work:
            raise NotFoundError(f"use case {use_case_id} not found")
        return self._work[use_case_id]

    def begin(self, use_case_id: str, stage: Stage, environment: str, task_token: str) -> Any:
        self.begun.append((use_case_id, stage, environment, task_token))
        return len(self.begun)

    def finish(
        self,
        handle: Any,
        outcome: str,
        summary: str,
        output: dict[str, Any],
        links: dict[str, str],
        facts: dict[str, Any],
        tokens: int,
    ) -> None:
        self.finished.append(
            {
                "handle": handle,
                "outcome": outcome,
                "summary": summary,
                "output": output,
                "links": links,
                "facts": facts,
                "tokens": tokens,
            }
        )
