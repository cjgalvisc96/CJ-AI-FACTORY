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
from factory.contexts.agents.domain.ports import Guardrail, ProjectCatalog, TicketTracker

ROLE = (
    "You are the intake agent of a software factory. Turn an incoming request into a ticket. "
    'Reply with JSON: {"title": str, "summary": str, "kind": "feature"|"bug"|"chore"|"ops", '
    '"infraTouching": bool, "securityTouching": bool, "confidence": number 0..1, "questions": [str]}.'
)
MIN_CONFIDENCE = 0.5


class IntakeAgent:
    """Screens untrusted input, classifies it, dedupes against open tickets and files a ticket."""

    def __init__(
        self,
        reasoner: Reasoner,
        guardrail: Guardrail,
        tickets: TicketTracker,
        projects: ProjectCatalog,
    ) -> None:
        self._reasoner, self._guardrail, self._tickets, self._projects = (
            reasoner,
            guardrail,
            tickets,
            projects,
        )

    def handle(self, task: AgentTask, work: WorkItem, beat: Heartbeat) -> AgentResult:
        project = self._projects.get(work.project)
        screened = self._guardrail.screen(f"{work.title}\n\n{work.description}", "input")
        if screened.blocked:
            return AgentResult(
                Outcome.NEEDS_HUMAN,
                "The request was blocked by the input guardrail: " + ", ".join(screened.findings),
                facts={"guardrail_tripped": True},
            )

        text = (
            f"{screened.text}\n\nReviewer feedback: {task.human_feedback}"
            if task.human_feedback
            else screened.text
        )
        answer = self._reasoner.ask(
            actor="intake",
            use_case_id=work.id,
            stage=task.stage,
            role=ROLE,
            prompt=f"Source: {work.source}\nRequest:\n{untrusted(text)}",
            required=("title", "summary", "kind"),
            fallback=lambda: self._heuristic(work, screened.text),
            tier="small",
        )
        triage = answer.data
        infra = bool(triage.get("infraTouching")) or risk.infra_touching(text)
        security = bool(triage.get("securityTouching")) or risk.security_touching(text)
        title = str(triage["title"])[:120]
        questions = [str(q) for q in triage.get("questions") or []]
        confidence = _confidence(triage.get("confidence", 1.0))

        existing = work.facts.get("ticket_number")
        duplicate = None if existing else self._tickets.find_open(project.repository, title)
        if existing:
            number, url = int(existing), work.links.get("ticket", "")
            self._tickets.comment(
                project.repository, number, f"Intake re-run after feedback:\n\n{triage['summary']}"
            )
        elif duplicate:
            number, url = duplicate.number, duplicate.url
            self._tickets.comment(
                project.repository,
                number,
                f"Another request for this ticket ({work.source}):\n\n{work.description}",
            )
        else:
            labels = (
                ["factory", str(triage["kind"])]
                + (["infra"] if infra else [])
                + (["security"] if security else [])
            )
            body = (
                f"{triage['summary']}\n\n---\nSource: `{work.source}` · Requester: `{work.requester}` · "
                f"Use case: `{work.id}`\n\n### Original request\n\n{screened.text}"
            )
            ticket = self._tickets.create(project.repository, title, body, labels)
            number, url = ticket.number, ticket.url

        needs_human = bool(questions) or confidence < MIN_CONFIDENCE
        if needs_human and questions:
            self._tickets.comment(
                project.repository,
                number,
                "Clarification needed:\n" + "\n".join(f"- {q}" for q in questions),
            )
        summary = f"Ticket #{number}: {title}" + (" (existing ticket)" if duplicate else "")
        return AgentResult(
            Outcome.NEEDS_HUMAN if needs_human else Outcome.OK,
            summary + (" — needs clarification" if needs_human else ""),
            output={
                "ticket": number,
                "kind": triage["kind"],
                "degraded": answer.degraded,
                "tokens": answer.tokens,
            },
            links={"ticket": url},
            facts={
                "ticket_number": number,
                "ticket_title": title,
                "kind": triage["kind"],
                "infra_touching": infra,
                "security_touching": security,
                "guardrail_tripped": bool(screened.findings),
            },
        )

    @staticmethod
    def _heuristic(work: WorkItem, text: str) -> dict[str, Any]:
        lowered = text.lower()
        kind = (
            "ops"
            if work.source == "ops"
            else "bug"
            if any(w in lowered for w in ("bug", "error", "fail", "broken", "fix"))
            else "feature"
        )
        return {
            "title": work.title,
            "summary": work.description or work.title,
            "kind": kind,
            "confidence": 0.6,
            "questions": [],
        }


def _confidence(value: object) -> float:
    """Models sometimes answer "high" where a number was asked for; treat that as unsure."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
