from prometheus_client import start_http_server

from factory.core import logging as factory_logging
from factory.core import telemetry
from factory.core.container import Container
from factory.core.settings import settings
from factory.presentation.workers import handlers
from factory.presentation.workers.loop import Worker

AGENT_ROLES = ("intake", "spec", "coding", "verification", "release")


def build(role: str, c: Container) -> Worker:
    s = c.settings
    if role in AGENT_ROLES:
        return Worker(
            role,
            c.queue(f"agent-tasks-{role}"),
            handlers.agent_tasks(c.agent_runner, c.agent(role)),
        )
    if role == "approval":
        return Worker(role, c.queue("approval-requests"), handlers.gates(c.governance))
    if role == "workflow-starter":
        return Worker(role, c.queue("usecase-intake"), handlers.lifecycle(c.use_cases, s.tenant))
    if role == "ops":
        return Worker(
            role, c.queue("ops-findings"), handlers.ops_signals(c.ops, s.tenant, s.default_project)
        )
    if role == "integrations":
        return Worker(
            role,
            c.queue("integration-events"),
            handlers.integration_events(c.workflow_runner, c.ticket_sync),
        )
    raise SystemExit(f"unknown worker role '{role}'")


def main() -> None:
    s = settings()
    factory_logging.configure(s.log_level)
    telemetry.configure(f"factory-{s.role}", s.otlp_endpoint)
    worker = build(s.role, Container(s))
    start_http_server(s.metrics_port)
    worker.run_forever()
