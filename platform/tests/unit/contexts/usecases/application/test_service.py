import pytest

from factory.contexts.shared.domain.errors import ConflictError, NotFoundError, ValidationError
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.domain.model import RunStatus, Status
from tests.support.builders import TENANT, make_submit, make_use_case
from tests.support.shared import T0, FakeClock, RecordingEvents
from tests.support.usecases import FakeWorkflow, InMemoryUseCaseRepository


class World:
    def __init__(self):
        self.repo = InMemoryUseCaseRepository()
        self.workflow = FakeWorkflow()
        self.events = RecordingEvents()
        self.clock = FakeClock()
        self.service = UseCaseService(self.repo, self.workflow, self.events, self.clock)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def started(world):
    world.service.start(make_submit("uc-1"))
    return world


class TestRequest:
    def test_announces_the_request_without_storing_anything(self, world):
        use_case_id = world.service.request(make_submit(use_case_id=None))

        assert use_case_id.startswith("uc-")
        (event,) = world.events.events
        assert (event.type, event.source, event.tenant_id) == (
            "usecase.requested",
            "factory.usecases",
            TENANT,
        )
        assert event.use_case_id == use_case_id
        assert event.data == {
            "title": "Add CSV export",
            "description": "Customers want to export orders as CSV.",
            "source": "gui",
            "requester": "ana",
            "project": "shop",
            "environments": ["dev", "prod"],
        }
        assert world.repo.get(use_case_id) is None
        assert world.workflow.started == []

    def test_keeps_a_given_id(self, world):
        assert world.service.request(make_submit("uc-given")) == "uc-given"


class TestStart:
    def test_creates_the_use_case_and_starts_its_workflow(self, world):
        use_case = world.service.start(make_submit("uc-1"))

        stored = world.repo.get("uc-1")
        assert stored == use_case
        assert stored.status is Status.RECEIVED
        assert stored.execution_arn == "arn:execution:uc-1"
        assert stored.created_at == T0
        assert world.workflow.started == ["uc-1"]
        (entry,) = world.repo.timeline("uc-1")
        assert (entry.kind, entry.actor, entry.message) == (
            "usecase.received",
            "ana",
            "Received from gui",
        )

    def test_generates_an_id_when_none_is_given(self, world):
        use_case = world.service.start(make_submit(use_case_id=None))

        assert use_case.id.startswith("uc-")
        assert world.repo.get(use_case.id) is not None

    def test_is_a_no_op_for_a_use_case_that_already_has_a_workflow(self, started):
        again = started.service.start(make_submit("uc-1", title="Something else"))

        assert again.title == "Add CSV export"
        assert started.workflow.started == ["uc-1"]
        assert len(started.repo.timeline("uc-1")) == 1

    def test_resumes_a_use_case_that_was_stored_but_never_started(self, world):
        world.repo.save(make_use_case("uc-1", title="Stored title"))

        use_case = world.service.start(make_submit("uc-1", title="Redelivered title"))

        assert use_case.title == "Stored title"
        assert world.repo.get("uc-1").execution_arn == "arn:execution:uc-1"
        assert world.workflow.started == ["uc-1"]

    def test_rejects_an_invalid_request_before_starting_anything(self, world):
        with pytest.raises(ValidationError):
            world.service.start(make_submit("uc-1", title=" "))

        assert world.repo.get("uc-1") is None
        assert world.workflow.started == []


class TestBeginStage:
    def test_opens_a_run_and_moves_the_use_case(self, started):
        started.clock.advance(60)

        run = started.service.begin_stage("uc-1", Stage.SPEC, "factory", "token-1")

        assert (run.stage, run.environment, run.attempt, run.task_token) == (
            Stage.SPEC,
            "factory",
            1,
            "token-1",
        )
        assert run.status is RunStatus.RUNNING
        assert run.started_at == started.clock.now()
        assert started.repo.runs("uc-1") == [run]
        stored = started.repo.get("uc-1")
        assert (stored.status, stored.stage, stored.environment) == (
            Status.SPECIFYING,
            Stage.SPEC,
            "factory",
        )
        entry = started.repo.timeline("uc-1")[-1]
        assert (entry.kind, entry.actor) == ("stage.started", "agent:spec")
        assert entry.message == "spec started (factory, attempt 1)"
        (event,) = started.events.of_type("stage.started")
        assert (event.use_case_id, event.data) == (
            "uc-1",
            {"stage": "spec", "environment": "factory", "attempt": 1},
        )

    def test_counts_attempts_per_stage_and_environment(self, started):
        service = started.service
        service.begin_stage("uc-1", Stage.RELEASE, "dev", "t1")
        service.begin_stage("uc-1", Stage.RELEASE, "dev", "t2")
        prod = service.begin_stage("uc-1", Stage.RELEASE, "prod", "t3")
        dev = service.begin_stage("uc-1", Stage.RELEASE, "dev", "t4")

        assert prod.attempt == 1
        assert dev.attempt == 3
        assert len(started.repo.runs("uc-1")) == 4

    def test_unknown_use_case(self, world):
        with pytest.raises(NotFoundError, match="uc-nope"):
            world.service.begin_stage("uc-nope", Stage.SPEC, "factory", "t")

    def test_closed_use_case_cannot_begin_a_stage(self, started):
        started.service.close("uc-1", Status.REJECTED, "no")

        with pytest.raises(ConflictError):
            started.service.begin_stage("uc-1", Stage.SPEC, "factory", "t")

        assert started.repo.runs("uc-1") == []


class TestFinishStage:
    def test_records_result_facts_links_tokens_and_announces_it(self, started):
        run = started.service.begin_stage("uc-1", Stage.INTAKE, "factory", "t1")
        started.clock.advance(30)

        started.service.finish_stage(
            run,
            RunStatus.SUCCEEDED,
            "Ticket #7",
            {"ticket": 7},
            links={"ticket": "https://t/7"},
            facts={"ticket_number": 7, "infra_touching": True},
            tokens=150,
        )

        (stored_run,) = started.repo.runs("uc-1")
        assert (stored_run.status, stored_run.summary, stored_run.output) == (
            RunStatus.SUCCEEDED,
            "Ticket #7",
            {"ticket": 7},
        )
        assert (stored_run.ended_at - stored_run.started_at).total_seconds() == 30
        use_case = started.repo.get("uc-1")
        assert use_case.facts == {"ticket_number": 7}
        assert use_case.links == {"ticket": "https://t/7"}
        assert use_case.infra_touching
        assert use_case.tokens_used == 150
        assert not use_case.needs_human
        entry = started.repo.timeline("uc-1")[-1]
        assert (entry.kind, entry.actor, entry.message, entry.data) == (
            "stage.succeeded",
            "agent:intake",
            "Ticket #7",
            {"environment": "factory"},
        )
        (event,) = started.events.of_type("stage.succeeded")
        assert event.use_case_id == "uc-1"
        assert event.tenant_id == TENANT
        assert event.data == {
            "stage": "intake",
            "environment": "factory",
            "attempt": 1,
            "summary": "Ticket #7",
        }

    def test_needs_human_marks_the_use_case(self, started):
        run = started.service.begin_stage("uc-1", Stage.VERIFY, "factory", "t1")

        started.service.finish_stage(run, RunStatus.NEEDS_HUMAN, "concerns", {})

        assert started.repo.get("uc-1").needs_human
        assert started.events.types == ["stage.started", "stage.needs_human"]
        assert started.repo.timeline("uc-1")[-1].kind == "stage.needs_human"

    def test_a_later_success_clears_needs_human(self, started):
        first = started.service.begin_stage("uc-1", Stage.VERIFY, "factory", "t1")
        started.service.finish_stage(first, RunStatus.NEEDS_HUMAN, "concerns", {})
        second = started.service.begin_stage("uc-1", Stage.VERIFY, "factory", "t2")

        started.service.finish_stage(second, RunStatus.SUCCEEDED, "fine", {})

        assert not started.repo.get("uc-1").needs_human

    def test_a_run_cannot_be_finished_twice(self, started):
        run = started.service.begin_stage("uc-1", Stage.SPEC, "factory", "t1")
        started.service.finish_stage(run, RunStatus.SUCCEEDED, "ok", {})

        with pytest.raises(ConflictError):
            started.service.finish_stage(run, RunStatus.FAILED, "late", {}, tokens=99)

        assert started.repo.get("uc-1").tokens_used == 0
        assert started.events.types == ["stage.started", "stage.succeeded"]


class TestInterruptRunning:
    def test_interrupts_the_running_stage_and_returns_its_token(self, started):
        done = started.service.begin_stage("uc-1", Stage.INTAKE, "factory", "t1")
        started.service.finish_stage(done, RunStatus.SUCCEEDED, "ok", {})
        started.service.begin_stage("uc-1", Stage.SPEC, "factory", "t2")
        started.clock.advance(10)

        assert started.service.interrupt_running("uc-1") == "t2"

        by_stage = {r.stage: r for r in started.repo.runs("uc-1")}
        assert by_stage[Stage.INTAKE].status is RunStatus.SUCCEEDED
        assert by_stage[Stage.SPEC].status is RunStatus.INTERRUPTED
        assert by_stage[Stage.SPEC].summary == "Interrupted by human feedback"
        assert by_stage[Stage.SPEC].ended_at == started.clock.now()

    def test_returns_nothing_when_no_stage_is_running(self, started):
        assert started.service.interrupt_running("uc-1") is None

        run = started.service.begin_stage("uc-1", Stage.SPEC, "factory", "t1")
        started.service.finish_stage(run, RunStatus.SUCCEEDED, "ok", {})

        assert started.service.interrupt_running("uc-1") is None


class TestApprovals:
    def test_waiting_and_resolving_are_persisted(self, started):
        started.service.awaiting_approval("uc-1")
        assert started.repo.get("uc-1").waiting_for_approval

        started.service.approval_resolved("uc-1")
        assert not started.repo.get("uc-1").waiting_for_approval

    def test_unknown_use_case(self, world):
        with pytest.raises(NotFoundError):
            world.service.awaiting_approval("uc-nope")
        with pytest.raises(NotFoundError):
            world.service.approval_resolved("uc-nope")


class TestClose:
    def test_closes_and_notes_the_reason(self, started):
        started.service.close("uc-1", Status.MONITORING, "Released everywhere")

        assert started.repo.get("uc-1").status is Status.MONITORING
        entry = started.repo.timeline("uc-1")[-1]
        assert (entry.kind, entry.actor, entry.message) == (
            "usecase.monitoring",
            "workflow",
            "Released everywhere",
        )

    def test_closing_twice_keeps_the_first_outcome(self, started):
        started.service.close("uc-1", Status.REJECTED, "Rejected at a gate")
        notes = len(started.repo.timeline("uc-1"))

        started.service.close("uc-1", Status.FAILED, "late failure")

        assert started.repo.get("uc-1").status is Status.REJECTED
        assert len(started.repo.timeline("uc-1")) == notes

    def test_unknown_use_case(self, world):
        with pytest.raises(NotFoundError):
            world.service.close("uc-nope", Status.FAILED, "x")


class TestNotesAndQueries:
    def test_note_appends_to_the_timeline(self, started):
        started.clock.advance(5)

        started.service.note("uc-1", "feedback.comment", "ana", "Looks good", {"k": 1})
        started.service.note("uc-1", "feedback.comment", "ana", "No data")

        first, second = started.repo.timeline("uc-1")[-2:]
        assert (first.at, first.kind, first.actor, first.message, first.data) == (
            started.clock.now(),
            "feedback.comment",
            "ana",
            "Looks good",
            {"k": 1},
        )
        assert second.data == {}

    def test_note_on_an_unknown_use_case(self, world):
        with pytest.raises(NotFoundError):
            world.service.note("uc-nope", "k", "a", "m")

        assert world.repo.timeline("uc-nope") == []

    def test_get_and_view(self, started):
        run = started.service.begin_stage("uc-1", Stage.SPEC, "factory", "t1")

        view = started.service.view("uc-1")

        assert started.service.get("uc-1") == view.use_case
        assert view.use_case.id == "uc-1"
        assert view.runs == [run]
        assert [e.kind for e in view.timeline] == ["usecase.received", "stage.started"]

    def test_get_and_view_of_an_unknown_use_case(self, world):
        with pytest.raises(NotFoundError):
            world.service.get("uc-nope")
        with pytest.raises(NotFoundError):
            world.service.view("uc-nope")

    def test_list_is_scoped_to_the_tenant_and_limited(self, world):
        for n in range(3):
            world.service.start(make_submit(f"uc-{n}"))
        world.service.start(make_submit("uc-other", tenant_id="globex"))

        assert {u.id for u in world.service.list(TENANT)} == {"uc-0", "uc-1", "uc-2"}
        assert len(world.service.list(TENANT, limit=2)) == 2
        assert [u.id for u in world.service.list("globex")] == ["uc-other"]
