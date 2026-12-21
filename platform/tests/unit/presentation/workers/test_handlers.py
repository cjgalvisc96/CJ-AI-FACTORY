import logging

import pytest

from factory.contexts.agents.application.ops import OpsTriageAgent
from factory.contexts.agents.application.runner import AgentRunner
from factory.contexts.agents.application.tickets import TicketSync
from factory.contexts.agents.domain.model import AgentResult, Outcome, TicketState
from factory.contexts.governance.application.service import GovernanceService
from factory.contexts.governance.domain.model import AutonomyMode
from factory.contexts.integrations.application.service import SaveIntegration, SaveWorkflow
from factory.contexts.integrations.domain.model import Step
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.domain.model import Status
from factory.presentation.workers import handlers
from tests.support.agents import (
    FakeJournal,
    FakeProjects,
    FakeTickets,
    InMemoryFindings,
    InMemoryLedger,
)
from tests.support.builders import TENANT, make_facts, make_project, make_reasoner, make_work
from tests.support.governance import (
    FakeDirectory,
    FakePolicy,
    FakePolicyAdmin,
    InMemoryGateRepository,
    RecordingCallback,
)
from tests.support.integrations import ADMIN, IntegrationsWorld
from tests.support.shared import FakeClock, InMemoryIdempotency, RecordingEvents
from tests.support.usecases import FakeWorkflow, InMemoryUseCaseRepository


@pytest.fixture(autouse=True)
def capture_logs(caplog):
    caplog.set_level(logging.INFO, logger=handlers.__name__)


class RecordingAgent:
    def __init__(self):
        self.tasks = []

    def handle(self, task, work, beat):
        self.tasks.append(task)
        return AgentResult(Outcome.OK, "done")


TASK_BODY = {
    "taskToken": "tok-1",
    "useCaseId": "uc-1",
    "tenantId": TENANT,
    "stage": "release",
    "environment": "prod",
    "feedback": {"feedback": "again", "mode": "APPROVAL"},
}


class TestAgentTasks:
    @pytest.fixture
    def reporter(self):
        return RecordingCallback()

    @pytest.fixture
    def agent(self):
        return RecordingAgent()

    @pytest.fixture
    def handle(self, reporter, agent):
        runner = AgentRunner(FakeJournal(make_work()), reporter, InMemoryIdempotency())
        return handlers.agent_tasks(runner, agent)

    def test_the_message_becomes_an_agent_task(self, handle, agent, reporter, caplog):
        handle(TASK_BODY)

        (task,) = agent.tasks
        assert (task.task_token, task.use_case_id, task.tenant_id) == ("tok-1", "uc-1", TENANT)
        assert (task.stage, task.environment) == (Stage.RELEASE, "prod")
        assert task.feedback == {"feedback": "again", "mode": "APPROVAL"}
        assert reporter.succeeded == [("tok-1", {"status": "ok", "summary": "done"})]
        (record,) = caplog.records
        assert record.getMessage() == "agent finished"
        assert record.context == {
            "useCaseId": "uc-1",
            "stage": Stage.RELEASE,
            "outcome": Outcome.OK,
        }

    def test_factory_stages_default_to_the_factory_environment(self, handle, agent):
        handle({"taskToken": "t", "useCaseId": "uc-1", "tenantId": TENANT, "stage": "spec"})

        assert (agent.tasks[0].environment, agent.tasks[0].feedback) == ("factory", {})

    def test_null_feedback_is_no_feedback(self, handle, agent):
        handle(TASK_BODY | {"feedback": None})

        assert agent.tasks[0].feedback == {}

    def test_a_redelivered_message_is_done_without_running_again(self, handle, agent, caplog):
        handle(TASK_BODY)
        caplog.clear()

        handle(TASK_BODY)

        assert len(agent.tasks) == 1
        assert caplog.records == []

    def test_a_malformed_message_raises_so_it_ends_in_the_dead_letter_queue(self, handle, agent):
        with pytest.raises(ValueError, match="deploy"):
            handle(TASK_BODY | {"stage": "deploy"})
        with pytest.raises(KeyError):
            handle({"useCaseId": "uc-1"})

        assert agent.tasks == []


class TestGates:
    @pytest.fixture
    def gates(self):
        return InMemoryGateRepository()

    @pytest.fixture
    def policy(self):
        return FakePolicy({"release": AutonomyMode.AUTO})

    @pytest.fixture
    def callback(self):
        return RecordingCallback()

    @pytest.fixture
    def handle(self, gates, policy, callback):
        governance = GovernanceService(
            gates,
            policy,
            FakePolicyAdmin(),
            FakeDirectory(make_facts()),
            callback,
            RecordingEvents(),
            InMemoryIdempotency(),
            FakeClock(),
        )
        return handlers.gates(governance)

    def test_the_message_opens_a_gate(self, handle, gates, callback):
        handle(
            {
                "taskToken": "gate-tok",
                "useCaseId": "uc-1",
                "tenantId": TENANT,
                "stage": "release",
                "environment": "prod",
                "result": {"status": "ok", "digest": "sha256:1"},
            }
        )

        (gate,) = gates.for_use_case("uc-1")
        assert (gate.context.stage, gate.context.environment) == ("release", "prod")
        assert gate.summary == {"status": "ok", "digest": "sha256:1"}
        assert gate.tenant_id == TENANT
        assert callback.succeeded[0][0] == "gate-tok"

    @pytest.mark.parametrize("result", [None, "ok", ["needs_human"]])
    def test_environment_and_result_have_safe_defaults(self, handle, gates, policy, result):
        body = {"taskToken": "t", "useCaseId": "uc-1", "tenantId": TENANT, "stage": "spec"}

        handle(body | ({"result": result} if result is not None else {}))

        (gate,) = gates.pending(TENANT)
        assert gate.context.environment == "factory"
        assert gate.summary == {}
        assert policy.asked[0].needs_human is False


class TestLifecycle:
    @pytest.fixture
    def repo(self):
        return InMemoryUseCaseRepository()

    @pytest.fixture
    def workflow(self):
        return FakeWorkflow()

    @pytest.fixture
    def handle(self, repo, workflow):
        use_cases = UseCaseService(repo, workflow, RecordingEvents(), FakeClock())
        return handlers.lifecycle(use_cases, default_tenant="default-tenant")

    def requested(self, kind="usecase.requested", **detail):
        data = {
            "title": "Add export",
            "description": "as CSV",
            "source": "slack",
            "requester": "U1",
            "project": "shop",
            "environments": ["dev"],
        }
        return {
            "detail-type": kind,
            "detail": {"useCaseId": "uc-1", "tenantId": TENANT, "data": data} | detail,
        }

    @pytest.mark.parametrize("kind", ["usecase.requested", "finding.detected"])
    def test_a_request_starts_a_use_case_and_its_workflow(self, handle, repo, workflow, kind):
        handle(self.requested(kind))

        use_case = repo.get("uc-1")
        assert (use_case.tenant_id, use_case.title, use_case.description) == (
            TENANT,
            "Add export",
            "as CSV",
        )
        assert (use_case.source, use_case.requester, use_case.project, use_case.environments) == (
            "slack",
            "U1",
            "shop",
            ["dev"],
        )
        assert workflow.started == ["uc-1"]

    def test_a_redelivered_request_starts_nothing_new(self, handle, workflow):
        handle(self.requested())
        handle(self.requested())

        assert workflow.started == ["uc-1"]

    def test_missing_fields_fall_back_to_defaults(self, handle, repo):
        handle(
            {
                "detail-type": "usecase.requested",
                "detail": {"useCaseId": "uc-2", "data": {"title": "T", "environments": ["dev"]}},
            }
        )

        use_case = repo.get("uc-2")
        assert use_case.tenant_id == "default-tenant"
        assert (use_case.source, use_case.requester, use_case.project, use_case.description) == (
            "api",
            "unknown",
            "",
            "",
        )

    @pytest.mark.parametrize(
        "data",
        [{"title": "", "environments": ["dev"]}, {"title": "No environments"}, None],
        ids=["no title", "no environments", "no data"],
    )
    def test_an_invalid_request_is_dropped_not_retried(self, handle, repo, workflow, data, caplog):
        handle(self.requested(data=data))

        assert repo.get("uc-1") is None
        assert workflow.started == []
        assert "dropping invalid request" in caplog.text

    @pytest.mark.parametrize(
        ("kind", "status", "reason"),
        [
            (
                "usecase.monitoring",
                Status.MONITORING,
                "Released to every target environment; now monitored",
            ),
            ("usecase.rejected", Status.REJECTED, "Rejected at a gate"),
            ("usecase.failed", Status.FAILED, "The workflow failed"),
        ],
    )
    def test_the_end_of_a_workflow_closes_the_use_case(self, handle, repo, kind, status, reason):
        handle(self.requested())

        handle({"detail-type": kind, "detail": {"useCaseId": "uc-1"}})

        assert repo.get("uc-1").status is status
        assert repo.timeline("uc-1")[-1].message == reason

    def test_closing_an_unknown_use_case_is_logged_and_dropped(self, handle, caplog):
        handle({"detail-type": "usecase.failed", "detail": {"useCaseId": "uc-nope"}})

        assert "could not close use case: use case uc-nope not found" in caplog.text

    @pytest.mark.parametrize("body", [{"detail-type": "stage.succeeded", "detail": {}}, {}])
    def test_other_events_are_ignored(self, handle, repo, workflow, body, caplog):
        handle(body)

        assert workflow.started == []
        assert "ignoring event of type" in caplog.text


class TestOpsSignals:
    @pytest.fixture
    def findings(self):
        return InMemoryFindings()

    @pytest.fixture
    def handle(self, findings):
        reasoner, _ = make_reasoner(*["model unavailable"] * 4)
        ops = OpsTriageAgent(
            reasoner,
            InMemoryLedger(),
            findings,
            FakeProjects(make_project("shop"), make_project("billing")),
            RecordingEvents(),
            InMemoryIdempotency(),
            FakeClock(),
        )
        return handlers.ops_signals(ops, default_tenant="default-tenant", default_project="shop")

    def test_a_factory_alert_event_is_triaged(self, handle, findings, caplog):
        handle(
            {
                "source": "factory.channels",
                "detail-type": "alert.fired",
                "detail": {
                    "tenantId": TENANT,
                    "data": {
                        "source": "alertmanager",
                        "title": "HighErrorRate",
                        "description": "5xx above 5%",
                        "severity": "critical",
                        "project": "billing",
                        "environment": "prod",
                        "resource": "api-1",
                    },
                },
            }
        )

        (finding,) = findings.findings
        assert (finding.tenant_id, finding.source, finding.project, finding.environment) == (
            TENANT,
            "alertmanager",
            "billing",
            "prod",
        )
        assert (finding.title, finding.summary, finding.severity, finding.actionable) == (
            "HighErrorRate",
            "5xx above 5%",
            "critical",
            True,
        )
        (record,) = caplog.records
        assert record.getMessage() == "finding triaged"
        assert record.context == {"findingId": finding.id, "actionable": True}

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("aws.guardduty", "guardduty"),
            ("aws.inspector2", "inspector"),
            ("aws.securityhub", "securityhub"),
            ("aws.config", "config"),
            ("aws.cloudwatch", "cloudwatch"),
        ],
    )
    def test_native_aws_events_carry_the_signal_in_the_detail_itself(
        self, handle, findings, source, expected
    ):
        handle(
            {
                "source": source,
                "detail-type": "Native Finding",
                "detail": {"title": "Something odd", "description": "details", "severity": "low"},
            }
        )

        (finding,) = findings.findings
        assert (finding.source, finding.title, finding.summary) == (
            expected,
            "Something odd",
            "details",
        )
        assert (finding.tenant_id, finding.project, finding.environment) == (
            "default-tenant",
            "shop",
            "",
        )

    @pytest.mark.parametrize(
        ("score", "severity"),
        [(9.5, "critical"), (9, "critical"), (8.9, "high"), (7, "high"), (4, "medium"), (1, "low")],
    )
    def test_guardduty_scores_become_severities(self, handle, findings, score, severity):
        handle(
            {
                "source": "aws.guardduty",
                "detail-type": "GuardDuty Finding",
                "detail": {"title": "Port probe", "severity": score},
            }
        )

        assert findings.findings[0].severity == severity

    @pytest.mark.parametrize(
        ("nested", "severity"),
        [({"Label": "HIGH"}, "high"), ({"label": "low"}, "low"), ({"Normalized": 70}, "medium")],
    )
    def test_nested_severity_labels_are_unwrapped(self, handle, findings, nested, severity):
        handle(
            {
                "source": "aws.securityhub",
                "detail-type": "Security Hub Findings - Imported",
                "detail": {"title": "Public bucket", "severity": nested},
            }
        )

        assert findings.findings[0].severity == severity

    def test_cloudwatch_alarms_are_named_by_their_alarm(self, handle, findings):
        handle(
            {
                "source": "aws.cloudwatch",
                "detail-type": "CloudWatch Alarm State Change",
                "detail": {"alarmName": "dlq-not-empty"},
            }
        )

        assert findings.findings[0].title == "dlq-not-empty"

    def test_a_signal_without_any_name_is_named_by_its_event_type(self, handle, findings):
        handle({"source": "aws.config", "detail-type": "Config Rules Compliance Change"})

        (finding,) = findings.findings
        assert finding.title == "Config Rules Compliance Change"
        assert finding.severity == "medium"

    def test_an_event_from_an_unknown_source_is_still_triaged(self, handle, findings):
        handle({"detail": {"data": {"title": "Mystery"}}})
        handle({})

        assert [(f.source, f.title) for f in findings.findings] == [
            ("unknown", "Mystery"),
            ("unknown", "signal"),
        ]

    def test_a_duplicate_signal_is_done_without_a_new_finding(self, handle, findings, caplog):
        body = {"source": "aws.guardduty", "detail": {"title": "Port probe", "severity": 8}}
        handle(body)
        caplog.clear()

        handle(body)

        assert len(findings.findings) == 1
        assert caplog.records == []


def test_a_factory_event_runs_the_workflows_configured_for_it(caplog):
    world = IntegrationsWorld()
    hook = world.integration_service.create(
        ADMIN, SaveIntegration("webhook", "Hook", {"url": "https://in.test/x"})
    )
    world.workflow_service.create(
        ADMIN, SaveWorkflow("Out", "stage.failed", {}, [Step(hook.id, "post_event", {})])
    )
    tickets, journal = FakeTickets(), FakeJournal()
    journal.ticket_states["uc-1"] = TicketState("shop", 7, "failed")
    sync = TicketSync(tickets, FakeProjects(make_project()), journal)
    handle = handlers.integration_events(world.runner, sync)

    handle({"detail-type": "stage.failed", "detail": {"id": "evt-1", "useCaseId": "uc-1"}})
    handle({"detail-type": "stage.succeeded"})

    assert [c["params"]["event"] for c in world.connectors.calls] == ["stage.failed"]
    assert "workflow ran" in caplog.text
    assert tickets.moves == [("factory/shop", 7, "failed")]


def test_a_tracker_that_fails_does_not_hold_the_workflows_back(caplog):
    class BrokenSync:
        def sync(self, use_case_id, event_type):
            raise RuntimeError("tracker down")

    world = IntegrationsWorld()
    hook = world.integration_service.create(
        ADMIN, SaveIntegration("webhook", "Hook", {"url": "https://in.test/x"})
    )
    world.workflow_service.create(
        ADMIN, SaveWorkflow("Out", "stage.failed", {}, [Step(hook.id, "post_event", {})])
    )
    handle = handlers.integration_events(world.runner, BrokenSync())

    handle({"detail-type": "stage.failed", "detail": {"id": "evt-1", "useCaseId": "uc-1"}})

    assert len(world.connectors.calls) == 1
    assert "could not move the ticket of uc-1" in caplog.text
