import pytest

from factory.contexts.agents.application.runner import FAILED_ERROR, RETRYABLE_ERROR, AgentRunner
from factory.contexts.agents.domain.model import AgentResult, Outcome
from factory.contexts.shared.domain.errors import (
    BudgetExceededError,
    NotFoundError,
    RetryableError,
)
from factory.contexts.shared.domain.stages import Stage
from tests.support.agents import FakeJournal
from tests.support.builders import make_task, make_work
from tests.support.governance import RecordingCallback
from tests.support.shared import InMemoryIdempotency


class StubAgent:
    def __init__(self, result=None, error=None, beats=0):
        self.result, self.error, self.beats = result, error, beats
        self.handled = []

    def handle(self, task, work, beat):
        self.handled.append((task, work))
        for _ in range(self.beats):
            beat()
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def journal():
    return FakeJournal(make_work())


@pytest.fixture
def reporter():
    return RecordingCallback()


@pytest.fixture
def idempotency():
    return InMemoryIdempotency()


@pytest.fixture
def runner(journal, reporter, idempotency):
    return AgentRunner(journal, reporter, idempotency)


def test_success_journals_the_run_and_answers_the_workflow(runner, journal, reporter):
    result = AgentResult(
        Outcome.OK,
        "Ticket #7",
        output={"ticket": 7, "tokens": 150},
        links={"ticket": "https://t/7"},
        facts={"ticket_number": 7},
    )
    agent = StubAgent(result)
    task = make_task(Stage.INTAKE)

    assert runner.run(task, agent) is result

    assert agent.handled == [(task, make_work())]
    assert journal.begun == [("uc-1", Stage.INTAKE, "factory", "token-1")]
    assert journal.finished == [
        {
            "handle": 1,
            "outcome": Outcome.OK,
            "summary": "Ticket #7",
            "output": {"ticket": 7},
            "links": {"ticket": "https://t/7"},
            "facts": {"ticket_number": 7},
            "tokens": 150,
        }
    ]
    assert reporter.succeeded == [
        ("token-1", {"status": "ok", "summary": "Ticket #7", "ticket": 7})
    ]
    assert reporter.failed == []


def test_a_redelivered_task_is_not_run_again(runner, journal, reporter):
    agent = StubAgent(AgentResult(Outcome.OK, "done"))
    runner.run(make_task(), agent)

    assert runner.run(make_task(), agent) is None

    assert len(agent.handled) == len(journal.begun) == len(reporter.succeeded) == 1


def test_needs_human_still_succeeds_the_task(runner, journal, reporter):
    runner.run(make_task(), StubAgent(AgentResult(Outcome.NEEDS_HUMAN, "unclear")))

    assert reporter.succeeded == [("token-1", {"status": "needs_human", "summary": "unclear"})]
    assert journal.finished[0]["outcome"] is Outcome.NEEDS_HUMAN
    assert journal.finished[0]["tokens"] == 0


def test_a_failed_result_fails_the_task(runner, journal, reporter):
    result = runner.run(make_task(), StubAgent(AgentResult(Outcome.FAILED, "x" * 300)))

    assert result.outcome is Outcome.FAILED
    assert reporter.failed == [("token-1", FAILED_ERROR, "x" * 250)]
    assert reporter.succeeded == []
    assert journal.finished[0]["outcome"] is Outcome.FAILED


def test_an_exhausted_budget_hands_over_to_a_human(runner, journal, reporter):
    agent = StubAgent(error=BudgetExceededError("the daily token budget (10) is spent"))

    result = runner.run(make_task(), agent)

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert reporter.succeeded == [
        ("token-1", {"status": "needs_human", "summary": "the daily token budget (10) is spent"})
    ]
    assert journal.finished[0]["summary"] == "the daily token budget (10) is spent"


def test_a_retryable_error_asks_the_workflow_to_retry(runner, journal, reporter):
    result = runner.run(make_task(), StubAgent(error=RetryableError("no image digest yet")))

    assert (result.outcome, result.summary) == (Outcome.FAILED, "no image digest yet")
    assert reporter.failed == [("token-1", RETRYABLE_ERROR, "no image digest yet")]
    assert reporter.succeeded == []
    (finished,) = journal.finished
    assert (finished["outcome"], finished["summary"]) == (
        Outcome.FAILED,
        "retrying: no image digest yet",
    )


def test_an_unexpected_error_fails_the_task_and_never_leaves_it_unanswered(
    runner, journal, reporter
):
    result = runner.run(make_task(), StubAgent(error=KeyError("pull_request")))

    assert result.outcome is Outcome.FAILED
    assert reporter.failed == [("token-1", FAILED_ERROR, "KeyError: 'pull_request'")]
    (finished,) = journal.finished
    assert (finished["outcome"], finished["summary"]) == (
        Outcome.FAILED,
        "KeyError: 'pull_request'",
    )


def test_long_error_causes_are_truncated_for_the_workflow(runner, reporter):
    runner.run(make_task(), StubAgent(error=RuntimeError("y" * 400)))

    assert len(reporter.failed[0][2]) == 250


def test_the_agent_heartbeats_through_the_task_token(runner, reporter):
    runner.run(make_task(task_token="tok-9"), StubAgent(AgentResult(Outcome.OK, "ok"), beats=3))

    assert reporter.heartbeats == ["tok-9"] * 3


def test_an_unknown_use_case_is_raised_to_the_caller(runner, journal, reporter, idempotency):
    with pytest.raises(NotFoundError):
        runner.run(make_task(use_case_id="uc-nope"), StubAgent(AgentResult(Outcome.OK, "ok")))

    assert journal.begun == []
    assert reporter.succeeded == reporter.failed == []
    assert idempotency.claims == {}


def test_a_task_that_could_not_start_is_run_when_it_is_redelivered(reporter, idempotency):
    class FlakyJournal(FakeJournal):
        failures = 1

        def begin(self, use_case_id, stage, environment, task_token):
            if self.failures:
                self.failures -= 1
                raise ConnectionError("database unavailable")
            return super().begin(use_case_id, stage, environment, task_token)

    journal = FlakyJournal(make_work())
    runner = AgentRunner(journal, reporter, idempotency)
    agent = StubAgent(AgentResult(Outcome.OK, "done"))
    with pytest.raises(ConnectionError):
        runner.run(make_task(), agent)
    assert agent.handled == []
    assert idempotency.claims == {}

    result = runner.run(make_task(), agent)

    assert result.outcome is Outcome.OK
    assert reporter.succeeded == [("token-1", {"status": "ok", "summary": "done"})]


def test_a_task_that_started_keeps_its_claim_even_when_the_agent_fails(runner, idempotency):
    agent = StubAgent(error=RuntimeError("boom"))
    runner.run(make_task(), agent)

    assert runner.run(make_task(), agent) is None
    assert len(agent.handled) == 1
    assert len(idempotency.claims) == 1
