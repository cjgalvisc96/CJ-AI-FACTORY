import pytest

from factory.contexts.agents.domain.model import Outcome
from factory.contexts.governance.domain.ports import UseCaseFacts
from factory.contexts.shared.domain.errors import NotFoundError
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.service import UseCaseService
from factory.contexts.usecases.domain.model import RunStatus
from factory.core.bridges import AgentJournal, GovernanceDirectory, RequestTitles
from tests.support.builders import TENANT, make_submit
from tests.support.shared import FakeClock, FakeMetrics, RecordingEvents
from tests.support.usecases import FakeWorkflow, InMemoryUseCaseRepository


class World:
    def __init__(self):
        self.repo = InMemoryUseCaseRepository()
        self.clock = FakeClock()
        self.metrics = FakeMetrics()
        self.use_cases = UseCaseService(self.repo, FakeWorkflow(), RecordingEvents(), self.clock)
        self.use_cases.start(make_submit("uc-1"))
        self.directory = GovernanceDirectory(self.use_cases)
        self.journal = AgentJournal(self.use_cases, self.metrics)


@pytest.fixture
def world():
    return World()


class TestGovernanceDirectory:
    def test_facts_expose_only_what_governance_needs(self, world):
        run = world.use_cases.begin_stage("uc-1", Stage.VERIFY, "factory", "t1")
        world.use_cases.finish_stage(
            run, RunStatus.NEEDS_HUMAN, "concerns", {}, facts={"security_touching": True}
        )

        assert world.directory.facts("uc-1") == UseCaseFacts(
            use_case_id="uc-1",
            tenant_id=TENANT,
            title="Add CSV export",
            stage="verify",
            infra_touching=False,
            security_touching=True,
            needs_human=True,
            guardrail_tripped=False,
        )

    def test_facts_of_a_use_case_that_has_not_started_a_stage(self, world):
        assert world.directory.facts("uc-1").stage is None

    def test_facts_of_an_unknown_use_case(self, world):
        with pytest.raises(NotFoundError):
            world.directory.facts("uc-nope")

    def test_approval_wait_is_forwarded(self, world):
        world.directory.awaiting_approval("uc-1")
        assert world.repo.get("uc-1").waiting_for_approval

        world.directory.approval_resolved("uc-1")
        assert not world.repo.get("uc-1").waiting_for_approval

    def test_interrupt_returns_the_running_task_token(self, world):
        assert world.directory.interrupt_running("uc-1") is None

        world.use_cases.begin_stage("uc-1", Stage.SPEC, "factory", "t1")

        assert world.directory.interrupt_running("uc-1") == "t1"
        assert world.repo.runs("uc-1")[0].status is RunStatus.INTERRUPTED

    def test_notes_land_on_the_timeline(self, world):
        world.directory.note("uc-1", "gate.pending", "policy", "waiting", {"gateId": "g1"})

        entry = world.repo.timeline("uc-1")[-1]
        assert (entry.kind, entry.actor, entry.message, entry.data) == (
            "gate.pending",
            "policy",
            "waiting",
            {"gateId": "g1"},
        )


class TestAgentJournal:
    def test_work_item_is_the_agents_view_of_the_use_case(self, world):
        run = world.use_cases.begin_stage("uc-1", Stage.INTAKE, "factory", "t1")
        world.use_cases.finish_stage(
            run, RunStatus.SUCCEEDED, "ok", {}, links={"ticket": "u"}, facts={"ticket_number": 7}
        )

        work = world.journal.work_item("uc-1")

        assert (work.id, work.tenant_id, work.title, work.project) == (
            "uc-1",
            TENANT,
            "Add CSV export",
            "shop",
        )
        assert (work.description, work.source, work.requester, work.environments) == (
            "Customers want to export orders as CSV.",
            "gui",
            "ana",
            ["dev", "prod"],
        )
        assert work.facts == {"ticket_number": 7}
        assert work.links == {"ticket": "u"}

    def test_an_agent_cannot_change_the_use_case_through_its_work_item(self, world):
        work = world.journal.work_item("uc-1")

        work.facts["sneaky"] = True
        work.links["sneaky"] = "x"

        assert world.repo.get("uc-1").facts == {}
        assert world.repo.get("uc-1").links == {}

    def test_begin_opens_a_stage_run(self, world):
        handle = world.journal.begin("uc-1", Stage.SPEC, "factory", "t1")

        assert world.repo.runs("uc-1") == [handle]
        assert (handle.stage, handle.status, handle.task_token) == (
            Stage.SPEC,
            RunStatus.RUNNING,
            "t1",
        )

    @pytest.mark.parametrize(
        ("outcome", "status"),
        [
            (Outcome.OK, RunStatus.SUCCEEDED),
            (Outcome.NEEDS_HUMAN, RunStatus.NEEDS_HUMAN),
            (Outcome.FAILED, RunStatus.FAILED),
        ],
    )
    def test_finish_translates_the_outcome_and_times_the_stage(self, world, outcome, status):
        handle = world.journal.begin("uc-1", Stage.IMPLEMENT, "factory", "t1")
        world.clock.advance(42)

        world.journal.finish(
            handle, outcome, "summary", {"pullRequest": 3}, {"pr": "u"}, {"branch": "b"}, 250
        )

        (run,) = world.repo.runs("uc-1")
        assert (run.status, run.summary, run.output) == (status, "summary", {"pullRequest": 3})
        use_case = world.repo.get("uc-1")
        assert (use_case.facts, use_case.links, use_case.tokens_used) == (
            {"branch": "b"},
            {"pr": "u"},
            250,
        )
        assert world.metrics.stage_records == [("uc-1", "implement", outcome, 42.0)]

    def test_finish_accepts_the_outcome_as_plain_text(self, world):
        handle = world.journal.begin("uc-1", Stage.SPEC, "factory", "t1")

        world.journal.finish(handle, "needs_human", "s", {}, {}, {}, 0)

        assert world.repo.runs("uc-1")[0].status is RunStatus.NEEDS_HUMAN


def test_request_titles_answer_for_known_requests_and_stay_quiet_for_unknown_ones(world):
    titles = RequestTitles(world.use_cases)

    assert titles.title("uc-1") == world.use_cases.get("uc-1").title
    assert titles.title("uc-missing") == ""
