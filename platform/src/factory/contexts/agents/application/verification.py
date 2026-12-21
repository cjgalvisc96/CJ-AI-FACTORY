from typing import Any

from factory.contexts.agents.application import risk
from factory.contexts.agents.application.reasoning import Reasoner, untrusted
from factory.contexts.agents.domain.model import (
    AgentResult,
    AgentTask,
    Heartbeat,
    Outcome,
    WorkItem,
)
from factory.contexts.agents.domain.ports import CodeHost, ProjectCatalog
from factory.contexts.shared.application.ports import ArtifactStore

ROLE = (
    "You are the verification agent of a software factory. You did not write this change. "
    "Review the diff against the spec for correctness, missing tests and security problems. "
    'Reply with JSON: {"verdict": "pass"|"concerns"|"fail", "findings": [str], "securityTouching": bool}.'
)
MAX_DIFF_CHARS = 60000


class VerificationAgent:
    """Advisory second opinion from a separate identity and model session. Required CI checks
    and branch protection stay authoritative: a red check fails verification whatever the model says."""

    def __init__(
        self, reasoner: Reasoner, code: CodeHost, artifacts: ArtifactStore, projects: ProjectCatalog
    ) -> None:
        self._reasoner, self._code, self._artifacts, self._projects = (
            reasoner,
            code,
            artifacts,
            projects,
        )

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        number = work.facts.get("pull_request")
        if number is None:
            return AgentResult(Outcome.NEEDS_HUMAN, "There is no pull request to verify")
        pull = self._code.pull_request(project.repository, int(number))
        ci = self._code.statuses(project.repository, pull.head_sha).get(project.ci_context)
        if not ci or ci.state != "success":
            state = ci.state if ci else "missing"
            return AgentResult(
                Outcome.NEEDS_HUMAN,
                f"Required check `{project.ci_context}` is {state} on PR #{pull.number}",
                output={"verdict": "fail", "pullRequest": pull.number},
            )

        diff = self._code.diff(project.repository, pull.number)
        spec = (
            self._artifacts.get_text(str(work.facts["spec_key"]))
            if work.facts.get("spec_key")
            else work.description
        )
        sensitive = risk.diff_touches_sensitive_paths(diff)
        answer = self._reasoner.ask(
            actor="verification",
            use_case_id=work.id,
            stage=task.stage,
            role=ROLE,
            prompt=f"Spec:\n{untrusted(spec)}\n\nDiff:\n{untrusted(diff[:MAX_DIFF_CHARS])}",
            required=("verdict", "findings"),
            fallback=lambda: self._heuristic(diff, sensitive),
            tier=work.model,
            budget=work.budget,
        )
        verdict = (
            str(answer.data["verdict"])
            if answer.data["verdict"] in ("pass", "concerns", "fail")
            else "concerns"
        )
        findings = [str(f) for f in answer.data.get("findings") or []]
        security = bool(answer.data.get("securityTouching")) or sensitive
        report = (
            f"### Factory verification: **{verdict}**\n\n"
            + ("\n".join(f"- {f}" for f in findings) or "- no findings")
            + f"\n\nRequired check `{project.ci_context}`: success. This review is advisory."
            + "\n\n**Tech review:** "
            + (f"`{reviewers}` — " if (reviewers := work.facts.get("tech_reviewers")) else "")
            + "a developer reviews and merges this pull request. The factory never merges."
        )
        self._code.comment(project.repository, pull.number, report)
        return AgentResult(
            Outcome.NEEDS_HUMAN if verdict == "fail" else Outcome.OK,
            f"Verification {verdict} on PR #{pull.number} with {len(findings)} finding(s)",
            output={
                "verdict": verdict,
                "findings": findings[:20],
                "pullRequest": pull.number,
                "degraded": answer.degraded,
                "tokens": answer.tokens,
            },
            facts={
                "verdict": verdict,
                "security_touching": security,
                "infra_touching": risk.diff_touches_infra(diff),
                "commit": pull.head_sha,
            },
        )

    @staticmethod
    def _heuristic(diff: str, sensitive: bool) -> dict[str, Any]:
        findings = []
        if sensitive:
            findings.append(
                "The change touches build, deployment, auth or infrastructure paths: review by a person."
            )
        if "\n+++ b/tests" not in diff and "\n+++ b/test" not in diff and "+++ b/docs/" not in diff:
            findings.append("No test file changed with this diff.")
        return {
            "verdict": "concerns" if findings else "pass",
            "findings": findings,
            "securityTouching": sensitive,
        }
