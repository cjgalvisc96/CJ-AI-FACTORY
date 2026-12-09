import pytest

from factory.contexts.governance.application.service import (
    DISABLED_ERROR,
    INTERRUPTED_ERROR,
    GateRequest,
    GovernanceService,
)
from factory.contexts.governance.domain.model import (
    AutonomyMode,
    Decision,
    GateStatus,
    Principal,
)
from factory.contexts.governance.domain.ports import PolicyDocument
from factory.contexts.shared.domain.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from tests.support.builders import TENANT, make_facts
from tests.support.governance import (
    FakeDirectory,
    FakePolicy,
    FakePolicyAdmin,
    InMemoryGateRepository,
    RecordingCallback,
)
from tests.support.shared import FakeClock, InMemoryIdempotency, RecordingEvents

ANA = Principal("ana")
STRANGER = Principal("mallory")
ADMIN = Principal("root", frozenset({"admins"}))


class World:
    def __init__(self, *facts, modes=None, running=None, callback=None):
        self.gates = InMemoryGateRepository()
        self.policy = FakePolicy(modes, approvers={"ana"})
        self.policies = FakePolicyAdmin(PolicyDocument("release-prod", "Prod releases", "permit;"))
        self.directory = FakeDirectory(*(facts or (make_facts(),)), running=running)
        self.callback = callback or RecordingCallback()
        self.events = RecordingEvents()
        self.clock = FakeClock()
        self.idempotency = InMemoryIdempotency()
        self.service = GovernanceService(
            self.gates,
            self.policy,
            self.policies,
            self.directory,
            self.callback,
            self.events,
            self.idempotency,
            self.clock,
        )

    def open(self, stage="spec", token="gate-token", environment="factory", result=None):
        return self.service.open_gate(
            GateRequest(token, "uc-1", TENANT, stage, environment, result or {"status": "ok"})
        )

    def only_gate(self):
        (gate,) = self.gates.for_use_case("uc-1")
        return gate


class TestOpenGate:
    def test_approval_mode_parks_the_gate_for_a_human(self):
        world = World()

        mode = world.open(result={"status": "ok", "specKey": "k"})

        assert mode is AutonomyMode.APPROVAL
        gate = world.only_gate()
        assert gate.status is GateStatus.PENDING
        assert (gate.title, gate.tenant_id, gate.task_token) == (
            "Add CSV export",
            TENANT,
            "gate-token",
        )
        assert gate.summary == {"status": "ok", "specKey": "k"}
        assert gate.created_at == world.clock.now()
        assert world.directory.awaiting == ["uc-1"]
        assert world.callback.succeeded == world.callback.failed == []
        (note,) = world.directory.notes
        assert (note["kind"], note["actor"]) == ("gate.pending", "policy")
        assert note["message"] == "spec/factory is waiting for a human approval"
        assert note["data"] == {"gateId": gate.id, "stage": "spec", "environment": "factory"}
        (event,) = world.events.events
        assert (event.type, event.source, event.use_case_id) == (
            "approval.requested",
            "factory.governance",
            "uc-1",
        )
        assert event.data == {
            "gateId": gate.id,
            "stage": "spec",
            "environment": "factory",
            "mode": "APPROVAL",
            "title": "Add CSV export",
        }

    def test_auto_mode_answers_the_workflow_without_a_human(self):
        world = World(modes={"spec": AutonomyMode.AUTO})

        assert world.open() is AutonomyMode.AUTO

        gate = world.only_gate()
        assert (gate.status, gate.decided_by) == (GateStatus.APPROVED, "policy")
        assert world.callback.succeeded == [
            (
                "gate-token",
                {"decision": "approved", "actor": "policy", "mode": "AUTO", "feedback": ""},
            )
        ]
        assert world.directory.awaiting == []
        assert world.directory.note_kinds == ["gate.auto"]
        assert world.directory.notes[0]["message"] == "spec/factory approved by policy (AUTO)"
        assert world.events.events == []

    def test_notify_mode_approves_and_tells_people(self):
        world = World(modes={"release": AutonomyMode.NOTIFY})

        assert world.open("release", environment="dev") is AutonomyMode.NOTIFY

        assert world.only_gate().status is GateStatus.APPROVED
        assert world.callback.succeeded[0][1]["mode"] == "NOTIFY"
        (event,) = world.events.events
        assert event.type == "approval.notified"
        assert event.data["environment"] == "dev"

    def test_disabled_mode_fails_the_task(self):
        world = World(modes={"release": AutonomyMode.DISABLED})

        assert world.open("release", environment="prod") is AutonomyMode.DISABLED

        gate = world.only_gate()
        assert (gate.status, gate.decided_by, gate.feedback) == (
            GateStatus.REJECTED,
            "policy",
            "disabled by policy",
        )
        assert world.callback.failed == [
            ("gate-token", DISABLED_ERROR, "release/prod is disabled by policy or the kill switch")
        ]
        assert world.callback.succeeded == []
        assert world.directory.note_kinds == ["gate.disabled"]
        assert world.events.events == []
        assert world.directory.awaiting == []

    def test_the_kill_switch_disables_even_automatic_stages(self):
        world = World(modes={"spec": AutonomyMode.AUTO})
        world.service.set_kill_switch(ADMIN, True)

        assert world.open() is AutonomyMode.DISABLED

        assert world.only_gate().context.kill_switch
        assert world.callback.failed[0][1] == DISABLED_ERROR

    def test_policy_sees_the_risk_facts_of_the_use_case(self):
        world = World(make_facts(infra_touching=True, guardrail_tripped=True))

        world.open("implement", environment="factory")

        (context,) = world.policy.asked
        assert (context.stage, context.environment) == ("implement", "factory")
        assert context.infra_touching
        assert context.guardrail_tripped
        assert not context.security_touching
        assert not context.needs_human
        assert not context.kill_switch

    @pytest.mark.parametrize(
        ("facts", "result", "expected"),
        [
            (make_facts(), {"status": "needs_human"}, True),
            (make_facts(needs_human=True), {"status": "ok"}, True),
            (make_facts(), {"status": "ok"}, False),
            (make_facts(), {}, False),
        ],
    )
    def test_needs_human_comes_from_the_use_case_or_the_stage_result(self, facts, result, expected):
        world = World(facts)

        world.service.open_gate(GateRequest("t", "uc-1", TENANT, "verify", "factory", result))

        assert world.policy.asked[0].needs_human is expected

    def test_a_redelivered_request_is_ignored(self):
        world = World(modes={"spec": AutonomyMode.AUTO})
        world.open()

        assert world.open() is None

        assert len(world.gates.for_use_case("uc-1")) == 1
        assert len(world.callback.succeeded) == 1
        assert len(world.directory.notes) == 1

    def test_different_task_tokens_open_different_gates(self):
        world = World()

        world.open(token="t1")
        world.open(token="t2")

        assert len(world.gates.pending(TENANT)) == 2

    def test_unknown_use_case(self):
        world = World()

        with pytest.raises(NotFoundError):
            world.service.open_gate(GateRequest("t", "uc-nope", TENANT, "spec", "factory", {}))

        assert world.idempotency.claims == {}

    def test_a_gate_that_could_not_be_answered_is_answered_on_redelivery(self):
        class FlakyCallback(RecordingCallback):
            failures = 1

            def succeed(self, task_token, output):
                if self.failures:
                    self.failures -= 1
                    raise ConnectionError("workflow engine unavailable")
                super().succeed(task_token, output)

        world = World(modes={"spec": AutonomyMode.AUTO}, callback=FlakyCallback())
        with pytest.raises(ConnectionError):
            world.open()

        assert world.open() is AutonomyMode.AUTO
        assert [token for token, _ in world.callback.succeeded] == ["gate-token"]


class TestDecide:
    def test_approval_releases_the_workflow(self):
        world = World()
        world.open("verify")
        gate_id = world.only_gate().id
        world.clock.advance(120)

        decided = world.service.decide(gate_id, ANA, Decision.APPROVED, "ship it")

        assert decided.status is GateStatus.APPROVED
        assert world.gates.get(gate_id) == decided
        assert (decided.decided_by, decided.decided_at) == ("ana", world.clock.now())
        assert world.callback.succeeded == [
            (
                "gate-token",
                {"decision": "approved", "actor": "ana", "mode": "APPROVAL", "feedback": "ship it"},
            )
        ]
        assert world.directory.resolved == ["uc-1"]
        note = world.directory.notes[-1]
        assert (note["kind"], note["actor"], note["message"]) == ("gate.approved", "ana", "ship it")
        assert world.events.types == ["approval.requested", "approval.approved"]
        assert world.service.pending(TENANT) == []

    def test_the_note_names_the_decision_when_there_is_no_feedback(self):
        world = World()
        world.open()

        world.service.decide(world.only_gate().id, ANA, Decision.REJECTED)

        assert world.directory.notes[-1]["message"] == "rejected by ana"
        assert world.callback.succeeded[0][1]["decision"] == "rejected"
        assert world.events.types[-1] == "approval.rejected"

    def test_rework_sends_the_work_back_to_the_named_stage(self):
        world = World()
        world.open("verify")

        decided = world.service.decide(
            world.only_gate().id, ANA, Decision.REWORK, "wrong approach", "spec"
        )

        assert (decided.status, decided.target_stage) == (GateStatus.REWORK, "spec")
        assert world.callback.succeeded[0][1] == {
            "decision": "rework",
            "actor": "ana",
            "mode": "APPROVAL",
            "feedback": "wrong approach",
            "targetStage": "spec",
        }

    def test_an_invalid_rework_target_changes_nothing(self):
        world = World()
        world.open("verify")
        gate_id = world.only_gate().id

        with pytest.raises(ValidationError):
            world.service.decide(gate_id, ANA, Decision.REWORK, "", "prod")

        assert world.gates.get(gate_id).status is GateStatus.PENDING
        assert world.callback.succeeded == []
        assert world.directory.resolved == []

    def test_unknown_gate(self):
        with pytest.raises(NotFoundError, match="gate-nope"):
            World().service.decide("gate-nope", ANA, Decision.APPROVED)

    def test_a_gate_cannot_be_decided_twice(self):
        world = World()
        world.open()
        gate_id = world.only_gate().id
        world.service.decide(gate_id, ANA, Decision.APPROVED)

        with pytest.raises(ConflictError, match="already decided"):
            world.service.decide(gate_id, ANA, Decision.REJECTED)

        assert len(world.callback.succeeded) == 1
        assert world.gates.get(gate_id).status is GateStatus.APPROVED

    def test_a_gate_answered_by_policy_cannot_be_decided_by_a_person(self):
        world = World(modes={"spec": AutonomyMode.AUTO})
        world.open()

        with pytest.raises(ConflictError):
            world.service.decide(world.only_gate().id, ANA, Decision.REJECTED)

    def test_only_allowed_principals_decide(self):
        world = World()
        world.open("release", environment="prod")
        gate_id = world.only_gate().id

        with pytest.raises(ForbiddenError, match="mallory may not decide release/prod"):
            world.service.decide(gate_id, STRANGER, Decision.APPROVED)

        assert world.gates.get(gate_id).status is GateStatus.PENDING
        assert world.callback.succeeded == []

    def test_history_lists_every_gate_of_the_use_case(self):
        world = World()
        world.open("spec", token="t1")
        world.service.decide(world.only_gate().id, ANA, Decision.APPROVED)
        world.open("verify", token="t2")

        assert {g.context.stage for g in world.service.history("uc-1")} == {"spec", "verify"}
        assert [g.context.stage for g in world.service.pending(TENANT)] == ["verify"]
        assert world.service.pending("globex") == []


class TestFeedback:
    def test_a_comment_is_only_noted(self):
        world = World(running={"uc-1": "run-token"})

        assert world.service.feedback("uc-1", STRANGER, "comment", "nice work") == "noted"

        (note,) = world.directory.notes
        assert (note["kind"], note["actor"], note["message"]) == (
            "feedback.comment",
            "mallory",
            "nice work",
        )
        assert note["data"] == {"kind": "comment", "targetStage": None}
        assert world.callback.failed == []
        assert world.directory.running == {"uc-1": "run-token"}

    def test_approving_through_feedback_is_refused(self):
        world = World()
        world.open()

        with pytest.raises(ConflictError, match="approvals inbox"):
            world.service.feedback("uc-1", ANA, "approved", "ok")

        assert world.only_gate().status is GateStatus.PENDING

    def test_feedback_decides_the_pending_gate(self):
        world = World()
        world.open("verify")

        result = world.service.feedback("uc-1", ANA, "rework", "missing tests", "implement")

        assert result == "gate-decided"
        gate = world.only_gate()
        assert (gate.status, gate.target_stage, gate.feedback) == (
            GateStatus.REWORK,
            "implement",
            "missing tests",
        )
        assert world.callback.succeeded[0][1]["targetStage"] == "implement"
        assert world.callback.failed == []

    def test_feedback_on_a_pending_gate_still_needs_permission(self):
        world = World()
        world.open()

        with pytest.raises(ForbiddenError):
            world.service.feedback("uc-1", STRANGER, "rejected", "no")

    def test_rework_interrupts_the_running_stage(self):
        world = World(make_facts(stage="implement"), running={"uc-1": "run-token"})
        text = "x" * 300

        result = world.service.feedback("uc-1", ANA, "rework", text, "spec")

        assert result == "interrupted"
        assert world.callback.failed == [("run-token", INTERRUPTED_ERROR, "x" * 250)]
        note = world.directory.notes[-1]
        assert (note["kind"], note["actor"], note["message"]) == ("feedback.rework", "ana", text)
        assert note["data"] == {"kind": "rework", "targetStage": "spec"}
        assert world.gates.pop_interrupt("uc-1") == {
            "decision": "rework",
            "actor": "ana",
            "mode": "APPROVAL",
            "feedback": text,
            "targetStage": "spec",
        }

    def test_rework_without_a_target_restarts_the_current_stage(self):
        world = World(make_facts(stage="implement"), running={"uc-1": "run-token"})

        world.service.feedback("uc-1", ANA, "rework", "again")

        assert world.gates.pop_interrupt("uc-1")["targetStage"] == "implement"

    def test_rejecting_interrupts_without_a_target(self):
        world = World(make_facts(stage="release"), running={"uc-1": "run-token"})

        assert world.service.feedback("uc-1", ANA, "rejected", "stop", "spec") == "interrupted"

        stashed = world.gates.pop_interrupt("uc-1")
        assert stashed["decision"] == "rejected"
        assert "targetStage" not in stashed

    @pytest.mark.parametrize("stage", ["release", None])
    def test_a_stage_that_cannot_be_reworked_must_be_rejected_instead(self, stage):
        world = World(make_facts(stage=stage), running={"uc-1": "run-token"})

        with pytest.raises(ConflictError, match="cannot be reworked"):
            world.service.feedback("uc-1", ANA, "rework", "again")

        assert world.directory.running == {"uc-1": "run-token"}
        assert world.callback.failed == []

    def test_a_release_can_be_sent_back_to_a_named_factory_stage(self):
        world = World(make_facts(stage="release"), running={"uc-1": "run-token"})

        world.service.feedback("uc-1", ANA, "rework", "roll forward with a fix", "implement")

        assert world.gates.pop_interrupt("uc-1")["targetStage"] == "implement"

    def test_interrupting_needs_permission(self):
        world = World(running={"uc-1": "run-token"})

        with pytest.raises(ForbiddenError, match="may not interrupt"):
            world.service.feedback("uc-1", STRANGER, "rejected", "stop")

        assert world.directory.running == {"uc-1": "run-token"}

    def test_nothing_to_interrupt(self):
        world = World()

        with pytest.raises(ConflictError, match="nothing is running"):
            world.service.feedback("uc-1", ANA, "rejected", "stop")

        assert world.gates.pop_interrupt("uc-1") is None
        assert world.directory.notes == []

    def test_unknown_use_case(self):
        with pytest.raises(NotFoundError):
            World().service.feedback("uc-nope", ANA, "comment", "hi")


class TestResumeAfterInterrupt:
    def test_the_workflow_receives_the_stashed_decision(self):
        world = World(make_facts(stage="implement"), running={"uc-1": "run-token"})
        world.service.feedback("uc-1", ANA, "rework", "use the new API", "spec")

        assert world.open("interrupt", token="resume-token") is None

        assert world.callback.succeeded == [
            (
                "resume-token",
                {
                    "decision": "rework",
                    "actor": "ana",
                    "mode": "APPROVAL",
                    "feedback": "use the new API",
                    "targetStage": "spec",
                },
            )
        ]
        assert world.gates.for_use_case("uc-1") == []
        assert world.gates.pop_interrupt("uc-1") is None

    def test_an_interrupt_nobody_asked_for_rejects(self):
        world = World()

        world.open("interrupt", token="resume-token")

        assert world.callback.succeeded == [
            (
                "resume-token",
                {
                    "decision": "rejected",
                    "actor": "policy",
                    "mode": "APPROVAL",
                    "feedback": "interrupted",
                },
            )
        ]

    def test_a_redelivered_resume_is_answered_once(self):
        world = World()
        world.open("interrupt", token="resume-token")

        world.open("interrupt", token="resume-token")

        assert len(world.callback.succeeded) == 1


class TestAdministration:
    def test_admins_flip_the_kill_switch(self):
        world = World()
        assert world.service.kill_switch() is False

        world.service.set_kill_switch(ADMIN, True)
        assert world.service.kill_switch() is True

        world.service.set_kill_switch(ADMIN, False)
        assert world.service.kill_switch() is False

    def test_others_cannot_flip_the_kill_switch(self):
        world = World()

        with pytest.raises(ForbiddenError, match="administrators only"):
            world.service.set_kill_switch(ANA, True)

        assert world.service.kill_switch() is False

    def test_admins_edit_policies(self):
        world = World()

        world.service.update_policy(ADMIN, "release-prod", "forbid;")

        assert world.service.list_policies() == [
            PolicyDocument("release-prod", "Prod releases", "forbid;")
        ]

    def test_others_cannot_edit_policies(self):
        world = World()

        with pytest.raises(ForbiddenError):
            world.service.update_policy(ANA, "release-prod", "forbid;")

        assert world.service.list_policies()[0].statement == "permit;"
