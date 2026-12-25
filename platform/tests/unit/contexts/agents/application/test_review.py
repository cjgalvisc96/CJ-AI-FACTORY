from dataclasses import replace

import pytest

from factory.contexts.agents.application.review import ByStage, ReviewLimits, TechReviewAgent
from factory.contexts.agents.domain.model import AgentResult, Outcome
from factory.contexts.shared.domain.errors import RetryableError
from factory.contexts.shared.domain.stages import Stage
from tests.support.agents import FakeCodeHost, FakeProjects, FakeSleeper
from tests.support.builders import make_project, make_task, make_work

REPO = "factory/shop"
URL = "https://git.test/factory/shop/pulls/1"


class World:
    def __init__(self, limits=None):
        self.code = FakeCodeHost()
        self.pull = self.code.seed_pull_request(REPO, "factory/7-export")
        self.sleeper = FakeSleeper()
        self.beats = 0
        self.agent = TechReviewAgent(
            self.code,
            FakeProjects(make_project()),
            self.sleeper,
            limits or ReviewLimits(window_seconds=30, poll_seconds=10),
        )

    def beat(self):
        self.beats += 1

    def handle(self, **facts):
        work = make_work(
            facts={"pull_request": 1, "commit": "sha-1"} | facts, links={"pullRequest": URL}
        )
        return self.agent.handle(make_task(Stage.REVIEW), work, self.beat)


def test_a_merge_by_a_developer_ends_the_review():
    world = World()
    world.code.developer_merges(REPO, 1, by="dana")

    result = world.handle()

    assert result.outcome is Outcome.OK
    assert result.summary == "PR #1 was reviewed and merged by dana"
    assert result.output == {"pullRequest": 1, "mergedBy": "dana"}
    assert result.links == {"pullRequest": URL}
    assert result.facts == {"merge_commit": "merge-1", "merged_by": "dana"}
    assert world.sleeper.slept == []


def test_waits_for_the_merge_and_keeps_the_task_alive():
    world = World()
    merged = replace(world.pull, merged=True, open=False, merge_commit_sha="abc")
    world.code.then_pull_request(REPO, 1, world.pull, world.pull, merged)

    result = world.handle()

    assert result.summary == "PR #1 was reviewed and merged by a developer"
    assert result.facts["merge_commit"] == "abc"
    assert (world.sleeper.slept, world.beats) == ([10, 10], 2)


def test_asks_to_be_retried_when_the_window_ends_without_a_merge():
    world = World()

    with pytest.raises(RetryableError, match="PR #1 still waits for a developer to merge it"):
        world.handle()

    assert world.sleeper.slept == [10, 10, 10]


@pytest.mark.parametrize("merged", [False, True])
def test_a_commit_after_the_business_approval_needs_approval_again(merged):
    world = World()
    world.code.then_pull_request(REPO, 1, replace(world.pull, head_sha="sha-newer"))
    if merged:
        world.code.developer_merges(REPO, 1)

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == (
        "PR #1 changed after the business approval (sha-1 -> sha-newer): it needs approval again"
    )
    assert result.output == {"pullRequest": 1, "changedAfterApproval": True}
    assert result.facts == {"commit": "sha-newer", "changed_after_approval": True}


def test_a_pull_request_closed_without_merge_goes_to_a_person():
    world = World()
    world.code.then_pull_request(REPO, 1, replace(world.pull, open=False))

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == "PR #1 was closed without being merged"


def test_a_merge_that_has_no_commit_yet_is_waited_for():
    world = World()
    world.code.produces_merge_commits = False
    world.code.developer_merges(REPO, 1)

    with pytest.raises(RetryableError):
        world.handle()


def test_nothing_to_review_without_a_pull_request():
    world = World()

    result = world.agent.handle(make_task(Stage.REVIEW), make_work(), world.beat)

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == "There is no pull request to review"


def test_without_a_recorded_approval_any_merged_head_is_accepted():
    world = World()
    world.code.developer_merges(REPO, 1)

    result = world.agent.handle(
        make_task(Stage.REVIEW), make_work(facts={"pull_request": 1}), world.beat
    )

    assert result.outcome is Outcome.OK
    assert result.links == {}


def test_one_worker_serves_each_stage_with_its_own_agent():
    class Named:
        def __init__(self, name):
            self.name = name

        def handle(self, task, work, beat):
            return AgentResult(Outcome.OK, self.name)

    agent = ByStage({Stage.REVIEW: Named("review"), Stage.RELEASE: Named("release")})

    assert agent.handle(make_task(Stage.REVIEW), make_work(), lambda: None).summary == "review"
    assert agent.handle(make_task(Stage.RELEASE), make_work(), lambda: None).summary == "release"
