from dataclasses import asdict
from typing import Any, Literal

from pydantic import BaseModel, Field

from factory.contexts.governance.domain.model import Gate
from factory.contexts.usecases.domain.model import StageRun, TimelineEntry, UseCase


class LoginRequest(BaseModel):
    email: str
    password: str


class SubmitRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    project: str | None = None
    environments: list[str] | None = None


class DecisionRequest(BaseModel):
    decision: Literal["approved", "rework", "rejected"]
    feedback: str = ""
    targetStage: str | None = None  # noqa: N815 - wire format


class FeedbackRequest(BaseModel):
    kind: Literal["comment", "rework", "rejected"]
    text: str = Field(min_length=1)
    targetStage: str | None = None  # noqa: N815 - wire format


class PolicyRequest(BaseModel):
    statement: str = Field(min_length=1)


class KillSwitchRequest(BaseModel):
    on: bool


class IntegrationRequest(BaseModel):
    kind: str
    name: str = Field(max_length=80)
    settings: dict[str, str] = {}
    enabled: bool = True


class StepRequest(BaseModel):
    integrationId: str  # noqa: N815 - wire format
    action: str
    params: dict[str, str] = {}


class WorkflowRequest(BaseModel):
    name: str = Field(max_length=80)
    trigger: str
    conditions: dict[str, str] = {}
    steps: list[StepRequest] = Field(default=[], max_length=10)
    enabled: bool = True


def use_case(u: UseCase) -> dict[str, Any]:
    return {
        "id": u.id,
        "title": u.title,
        "description": u.description,
        "source": u.source,
        "requester": u.requester,
        "project": u.project,
        "environments": u.environments,
        "status": u.status.value,
        "stage": u.stage,
        "environment": u.environment,
        "waitingForApproval": u.waiting_for_approval,
        "needsHuman": u.needs_human,
        "infraTouching": u.infra_touching,
        "securityTouching": u.security_touching,
        "guardrailTripped": u.guardrail_tripped,
        "links": u.links,
        "facts": u.facts,
        "tokensUsed": u.tokens_used,
        "createdAt": u.created_at.isoformat(),
        "updatedAt": u.updated_at.isoformat(),
    }


def run(r: StageRun) -> dict[str, Any]:
    return {
        "stage": r.stage,
        "environment": r.environment,
        "attempt": r.attempt,
        "status": r.status.value,
        "summary": r.summary,
        "output": r.output,
        "startedAt": r.started_at.isoformat(),
        "endedAt": r.ended_at.isoformat() if r.ended_at else None,
    }


def entry(e: TimelineEntry) -> dict[str, Any]:
    return {
        "at": e.at.isoformat(),
        "kind": e.kind,
        "actor": e.actor,
        "message": e.message,
        "data": e.data,
    }


def gate(g: Gate) -> dict[str, Any]:
    return {
        "id": g.id,
        "useCaseId": g.use_case_id,
        "title": g.title,
        "stage": g.context.stage,
        "environment": g.context.environment,
        "mode": g.mode.value,
        "status": g.status.value,
        "context": asdict(g.context),
        "summary": g.summary,
        "decidedBy": g.decided_by,
        "decidedAt": g.decided_at.isoformat() if g.decided_at else None,
        "feedback": g.feedback,
        "targetStage": g.target_stage,
        "createdAt": g.created_at.isoformat(),
    }
