"""Queue message -> application call. One handler per kind of queue; each returns normally
when the message is done with (so it is deleted) and raises to have it redelivered."""

import logging
from collections.abc import Callable
from typing import Any

from factory.contexts.agents.application.ops import OpsTriageAgent, Signal
from factory.contexts.agents.application.runner import Agent, AgentRunner
from factory.contexts.agents.application.tickets import TicketSync
from factory.contexts.agents.domain.model import AgentTask
from factory.contexts.governance.application.service import GateRequest, GovernanceService
from factory.contexts.integrations.application.service import WorkflowRunner
from factory.contexts.shared.domain.errors import DomainError
from factory.contexts.shared.domain.stages import FACTORY_ENVIRONMENT, Stage
from factory.contexts.usecases.application.service import SubmitUseCase, UseCaseService
from factory.contexts.usecases.domain.model import Status

log = logging.getLogger(__name__)
Handler = Callable[[dict[str, Any]], None]

CLOSING = {
    "usecase.monitoring": (
        Status.MONITORING,
        "Released to every target environment; now monitored",
    ),
    "usecase.rejected": (Status.REJECTED, "Rejected at a gate"),
    "usecase.failed": (Status.FAILED, "The workflow failed"),
}
NATIVE_SOURCES = {
    "aws.guardduty": "guardduty",
    "aws.inspector2": "inspector",
    "aws.securityhub": "securityhub",
    "aws.config": "config",
    "aws.cloudwatch": "cloudwatch",
}


def agent_tasks(runner: AgentRunner, agent: Agent) -> Handler:
    def handle(body: dict[str, Any]) -> None:
        task = AgentTask(
            task_token=body["taskToken"],
            use_case_id=body["useCaseId"],
            tenant_id=body["tenantId"],
            stage=Stage(body["stage"]),
            environment=body.get("environment", FACTORY_ENVIRONMENT),
            feedback=body.get("feedback") or {},
        )
        result = runner.run(task, agent)
        if result:
            log.info(
                "agent finished",
                extra={
                    "context": {
                        "useCaseId": task.use_case_id,
                        "stage": task.stage,
                        "outcome": result.outcome,
                    }
                },
            )

    return handle


def gates(governance: GovernanceService) -> Handler:
    def handle(body: dict[str, Any]) -> None:
        result = body.get("result")
        governance.open_gate(
            GateRequest(
                task_token=body["taskToken"],
                use_case_id=body["useCaseId"],
                tenant_id=body["tenantId"],
                stage=body["stage"],
                environment=body.get("environment", FACTORY_ENVIRONMENT),
                result=result if isinstance(result, dict) else {},
            )
        )

    return handle


def lifecycle(use_cases: UseCaseService, default_tenant: str) -> Handler:
    """Intake buffer: start workflows for requests, close use cases when their workflow ends."""

    def handle(body: dict[str, Any]) -> None:
        kind, detail = body.get("detail-type", ""), body.get("detail") or {}
        if kind in CLOSING:
            status, reason = CLOSING[kind]
            try:
                use_cases.close(detail["useCaseId"], status, reason)
            except DomainError as error:
                log.warning("could not close use case: %s", error)
            return
        if kind not in ("usecase.requested", "finding.detected"):
            log.warning("ignoring event of type %r", kind)
            return
        data = detail.get("data") or {}
        try:
            use_cases.start(
                SubmitUseCase(
                    tenant_id=detail.get("tenantId") or default_tenant,
                    title=str(data.get("title", "")),
                    description=str(data.get("description", "")),
                    source=str(data.get("source", "api")),
                    requester=str(data.get("requester", "unknown")),
                    project=str(data.get("project", "")),
                    environments=list(data.get("environments") or []),
                    use_case_id=detail.get("useCaseId"),
                )
            )
        except DomainError as error:
            # A malformed request will not get better by retrying it.
            log.warning("dropping invalid request: %s", error)

    return handle


def ops_signals(ops: OpsTriageAgent, default_tenant: str, default_project: str) -> Handler:
    def handle(body: dict[str, Any]) -> None:
        detail = body.get("detail") or {}
        native = NATIVE_SOURCES.get(body.get("source", ""))
        data = detail if native else (detail.get("data") or {})
        severity = data.get("severity")
        if isinstance(severity, dict):  # Inspector and Security Hub nest the label
            severity = severity.get("Label") or severity.get("label")
        elif isinstance(severity, int | float):  # GuardDuty scores 1-10
            severity = (
                "critical"
                if severity >= 9
                else "high"
                if severity >= 7
                else "medium"
                if severity >= 4
                else "low"
            )
        finding = ops.triage(
            Signal(
                source=native or str(data.get("source", "unknown")),
                title=str(
                    data.get("title") or data.get("alarmName") or body.get("detail-type", "signal")
                ),
                description=str(data.get("description", "")),
                tenant_id=detail.get("tenantId") or default_tenant,
                project=str(data.get("project") or default_project),
                environment=str(data.get("environment", "")),
                severity=str(severity or ""),
                resource=str(data.get("resource", "")),
            )
        )
        if finding:
            log.info(
                "finding triaged",
                extra={"context": {"findingId": finding.id, "actionable": finding.actionable}},
            )

    return handle


def integration_events(runner: WorkflowRunner, tickets: TicketSync) -> Handler:
    """Factory events -> the ticket's place on the board, and the workflows configured for them."""

    def handle(body: dict[str, Any]) -> None:
        use_case_id = (body.get("detail") or {}).get("useCaseId")
        if use_case_id:
            try:
                tickets.sync(str(use_case_id), body.get("detail-type", ""))
            except Exception:
                # The board is a view of the work; it must never hold a workflow back.
                log.exception("could not move the ticket of %s", use_case_id)
        for delivery in runner.handle(body.get("detail-type", ""), body.get("detail") or {}):
            log.info(
                "workflow ran",
                extra={
                    "context": {
                        "workflow": delivery.workflow_name,
                        "event": delivery.event_type,
                        "ok": delivery.ok,
                    }
                },
            )

    return handle
