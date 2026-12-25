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
from factory.contexts.agents.domain.ports import ProjectCatalog, TicketTracker
from factory.contexts.shared.application.ports import ArtifactStore

ROLE = (
    "You are the specification agent of a software factory. Write an implementable spec for the ticket. "
    'Reply with JSON: {"problem": str, "acceptanceCriteria": [str], "approach": str, "testPlan": [str], '
    '"infraChanges": [str], "risks": [str]}. Leave infraChanges empty unless new cloud infrastructure is required.'
)


def render(work: WorkItem, spec: dict[str, Any]) -> str:
    def bullets(items: list[Any]) -> str:
        return "\n".join(f"- {item}" for item in items) or "- none"

    return (
        f"# Spec: {work.facts.get('ticket_title', work.title)}\n\n"
        f"Use case `{work.id}` · ticket #{work.facts.get('ticket_number', '?')}\n\n"
        f"## Problem\n\n{spec['problem']}\n\n"
        f"## Acceptance criteria\n\n{bullets(spec['acceptanceCriteria'])}\n\n"
        f"## Approach\n\n{spec.get('approach', '')}\n\n"
        f"## Test plan\n\n{bullets(spec.get('testPlan', []))}\n\n"
        f"## Infrastructure changes\n\n{bullets(spec.get('infraChanges', []))}\n\n"
        f"## Risks\n\n{bullets(spec.get('risks', []))}\n"
    )


class SpecAgent:
    def __init__(
        self,
        reasoner: Reasoner,
        tickets: TicketTracker,
        artifacts: ArtifactStore,
        projects: ProjectCatalog,
    ) -> None:
        self._reasoner, self._tickets, self._artifacts, self._projects = (
            reasoner,
            tickets,
            artifacts,
            projects,
        )

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        request = f"{work.title}\n\n{work.description}"
        prompt = f"Ticket:\n{untrusted(request)}"
        if task.human_feedback:
            prompt += f"\n\nA reviewer sent the previous spec back with this feedback:\n{untrusted(task.human_feedback)}"
        answer = self._reasoner.ask(
            actor="spec",
            use_case_id=work.id,
            stage=task.stage,
            role=ROLE,
            prompt=prompt,
            required=("problem", "acceptanceCriteria"),
            fallback=lambda: self._heuristic(work, task.human_feedback),
            tier=work.model,
            budget=work.budget,
        )
        spec = answer.data
        infra_changes = [str(c) for c in spec.get("infraChanges") or []]
        document = render(work, spec)
        key = f"usecases/{work.id}/spec.md"
        self._artifacts.put_text(key, document)
        if number := work.facts.get("ticket_number"):
            self._tickets.comment(project.repository, int(number), document)
        return AgentResult(
            Outcome.OK,
            f"Spec with {len(spec['acceptanceCriteria'])} acceptance criteria"
            + (f", {len(infra_changes)} infrastructure change(s)" if infra_changes else ""),
            output={"specKey": key, "degraded": answer.degraded, "tokens": answer.tokens},
            facts={
                "spec_key": key,
                "infra_changes": infra_changes,
                "infra_touching": bool(infra_changes) or risk.infra_touching(request),
            },
        )

    @staticmethod
    def _heuristic(work: WorkItem, feedback: str) -> dict[str, Any]:
        lines = [
            line.strip(" -*\t") for line in work.description.splitlines() if line.strip(" -*\t")
        ]
        criteria = lines[:8] or [work.title]
        if feedback:
            criteria.append(f"Addresses reviewer feedback: {feedback}")
        return {
            "problem": work.description or work.title,
            "acceptanceCriteria": criteria,
            "approach": "Smallest change that satisfies the acceptance criteria, with tests.",
            "testPlan": ["Existing test suite passes", "New behaviour is covered by a test"],
            "infraChanges": [],
            "risks": [],
        }
