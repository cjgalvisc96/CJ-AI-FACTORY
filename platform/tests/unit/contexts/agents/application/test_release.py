from dataclasses import replace

import pytest

from factory.contexts.agents.application.release import ReleaseAgent, ReleaseLimits, set_digest
from factory.contexts.agents.domain.model import (
    CommitStatus,
    Deployment,
    DeploymentRecord,
    Outcome,
)
from factory.contexts.shared.domain.errors import RetryableError
from factory.contexts.shared.domain.stages import Stage
from tests.support.agents import (
    FakeCodeHost,
    FakeObserver,
    FakeProjects,
    FakeSleeper,
    FakeSmoke,
    InMemoryLedger,
)
from tests.support.builders import DIGEST, OTHER_DIGEST, make_project, make_task, make_work
from tests.support.shared import FakeClock

REPO = "factory/shop"
GITOPS = "factory/shop-gitops"
SHORT = DIGEST[:19]
OLD_VALUES = f'replicas: 2\nimage:\n  repository: registry.test/shop\n  digest: "{OTHER_DIGEST}"\n'
NEW_VALUES = f'replicas: 2\nimage:\n  repository: registry.test/shop\n  digest: "{DIGEST}"\n'
IMAGE_BUILT = {"ci/image": CommitStatus("success", f"pushed registry.test/shop@{DIGEST}")}
RUNNING = Deployment(True, synced=True, healthy=True, images=(f"registry.test/shop@{DIGEST}",))
OLD_RUNNING = Deployment(
    True, synced=True, healthy=True, images=(f"registry.test/shop@{OTHER_DIGEST}",)
)
PROGRESSING = Deployment(True, synced=True, images=(f"registry.test/shop@{DIGEST}",))
DEGRADED = replace(PROGRESSING, degraded=True)
WORK = make_work(facts={"pull_request": 1})


class TestSetDigest:
    def test_replaces_the_digest_and_nothing_else(self):
        assert set_digest(OLD_VALUES, DIGEST) == NEW_VALUES

    def test_keeps_indentation_and_following_lines(self):
        values = 'app:\n    digest:   "old"   # pinned by the factory\n    tag: v1\nother: 1\n'

        assert set_digest(values, DIGEST) == (
            f'app:\n    digest:   "{DIGEST}"\n    tag: v1\nother: 1\n'
        )

    def test_only_the_first_digest_line_is_pinned(self):
        values = 'image:\n  digest: "a"\nsidecar:\n  digest: "b"\n'

        assert (
            set_digest(values, DIGEST) == f'image:\n  digest: "{DIGEST}"\nsidecar:\n  digest: "b"\n'
        )

    def test_an_empty_digest_value_is_filled_without_eating_the_next_line(self):
        values = "image:\n  digest:\n  tag: v1\n"

        assert set_digest(values, DIGEST) == f'image:\n  digest: "{DIGEST}"\n  tag: v1\n'

    @pytest.mark.parametrize(
        ("values", "expected"),
        [
            ("", f'\nimage:\n  digest: "{DIGEST}"\n'),
            ("replicas: 2\n", f'replicas: 2\nimage:\n  digest: "{DIGEST}"\n'),
            ("replicas: 2\n\n\n", f'replicas: 2\nimage:\n  digest: "{DIGEST}"\n'),
        ],
    )
    def test_appends_an_image_block_when_there_is_no_digest(self, values, expected):
        assert set_digest(values, DIGEST) == expected

    def test_is_idempotent(self):
        assert set_digest(NEW_VALUES, DIGEST) == NEW_VALUES


class World:
    def __init__(self, *rollout, limits=None, smoke=True, merge_commits=True, values=OLD_VALUES):
        self.code = FakeCodeHost(produces_merge_commits=merge_commits)
        self.change = self.code.seed_pull_request(REPO, "factory/7-export")
        self.code.set_statuses(REPO, "merge-1", IMAGE_BUILT)
        if values is not None:
            for path in ("envs/dev/values.yaml", "envs/prod/values.yaml"):
                self.code.seed_file(GITOPS, path, values)
        self.observer = FakeObserver(*(rollout or (RUNNING,)))
        self.smoke = FakeSmoke(smoke)
        self.ledger = InMemoryLedger()
        self.sleeper = FakeSleeper()
        self.clock = FakeClock()
        self.beats = 0
        self.agent = ReleaseAgent(
            self.code,
            self.observer,
            self.smoke,
            self.ledger,
            FakeProjects(make_project()),
            self.sleeper,
            self.clock,
            limits or ReleaseLimits(poll_seconds=10),
        )

    def beat(self):
        self.beats += 1

    def handle(self, work=WORK, environment="dev", **feedback):
        task = make_task(Stage.RELEASE, environment=environment, **feedback)
        return self.agent.handle(task, work, self.beat)

    def values(self, environment="dev", branch="main"):
        return self.code.file(GITOPS, f"envs/{environment}/values.yaml", branch)


class TestDirectRelease:
    def test_merges_pins_the_digest_in_git_and_records_the_deployment(self):
        world = World()

        result = world.handle()

        assert world.code.merged == [(REPO, 1)]
        assert world.values("dev") == NEW_VALUES
        assert world.values("prod") == OLD_VALUES
        (write,) = world.code.writes
        assert (write["repository"], write["branch"], write["base"]) == (GITOPS, "main", "main")
        assert write["message"] == f"Release shop {SHORT} to dev (uc-1)"
        assert world.code.opened == []
        assert world.observer.asked == ["shop-dev"]
        assert world.smoke.urls == ["https://dev.shop.test/healthz"]
        assert world.ledger.records == [
            DeploymentRecord("shop", "dev", DIGEST, "uc-1", "merge-1", world.clock.now())
        ]
        assert result.outcome is Outcome.OK
        assert result.summary == f"dev runs {SHORT}"
        assert result.output == {"environment": "dev", "digest": DIGEST}
        assert result.facts == {"image_digest": DIGEST, "merge_commit": "merge-1"}
        assert result.links == {"deployment:dev": "https://argo.test/applications/shop-dev"}

    def test_an_environment_without_console_has_no_link(self):
        result = World().handle(environment="prod")

        assert result.links == {}
        assert result.outcome is Outcome.OK

    def test_a_pull_request_that_is_already_merged_is_not_merged_again(self):
        world = World()
        world.code.merge(REPO, 1)
        world.code.merged.clear()

        result = world.handle()

        assert world.code.merged == []
        assert result.facts["merge_commit"] == "merge-1"

    def test_promotion_reuses_the_merge_commit_and_digest_of_earlier_environments(self):
        world = World()
        work = make_work(facts={"merge_commit": "abc", "image_digest": DIGEST})

        result = world.handle(work, environment="prod")

        assert world.code.merged == []
        assert world.values("prod") == NEW_VALUES
        assert world.ledger.records[0].commit == "abc"
        assert result.facts == {"image_digest": DIGEST, "merge_commit": "abc"}
        assert world.sleeper.slept == []

    def test_a_missing_values_file_is_created(self):
        world = World(values=None)

        world.handle()

        assert world.values("dev") == f'\nimage:\n  digest: "{DIGEST}"\n'

    def test_nothing_is_written_when_git_already_pins_the_digest(self):
        world = World(values=NEW_VALUES)

        result = world.handle()

        assert world.code.writes == []
        assert result.outcome is Outcome.OK
        assert len(world.ledger.records) == 1

    def test_a_merge_without_merge_commit_is_retried_later(self):
        world = World(merge_commits=False)

        with pytest.raises(RetryableError, match="PR #1 has no merge commit yet"):
            world.handle()

        assert world.code.writes == []


class TestImageDigest:
    def test_waits_for_ci_to_publish_the_digest(self):
        world = World()
        world.code.set_statuses(
            REPO,
            "merge-1",
            {},
            {"ci/image": CommitStatus("pending")},
            {"ci/image": CommitStatus("success", "pushed, digest follows")},
            IMAGE_BUILT,
        )

        result = world.handle()

        assert result.facts["image_digest"] == DIGEST
        assert world.sleeper.slept == [10, 10, 10]
        assert world.beats == 3

    @pytest.mark.parametrize(
        ("statuses", "named"),
        [
            ({"ci/image": CommitStatus("failure", "scan failed")}, "ci/image"),
            ({"ci/image": CommitStatus("error", "runner died")}, "ci/image"),
            ({"ci/build": CommitStatus("failure", "tests red")}, "ci/build"),
            (
                {
                    "ci/scan": CommitStatus("error"),
                    "ci/build": CommitStatus("failure"),
                    "ci/image": CommitStatus("pending"),
                },
                "ci/build, ci/scan",
            ),
            (
                {
                    "ci/image": CommitStatus("success", "pushed, digest follows"),
                    "ci/sign": CommitStatus("failure"),
                },
                "ci/sign",
            ),
        ],
        ids=["image failed", "image errored", "other check failed", "several failed", "no digest"],
    )
    def test_red_ci_on_the_merge_commit_fails_the_release_without_waiting(self, statuses, named):
        world = World()
        world.code.set_statuses(REPO, "merge-1", statuses)

        result = world.handle()

        assert result.outcome is Outcome.FAILED
        assert result.summary == f"CI failed on merge-1 ({named}); no image to release"
        assert result.facts == {"merge_commit": "merge-1"}
        assert result.output == result.links == {}
        assert world.sleeper.slept == []
        assert world.code.writes == []
        assert world.observer.asked == []
        assert world.ledger.records == []

    def test_a_published_digest_wins_over_another_red_check(self):
        world = World()
        world.code.set_statuses(REPO, "merge-1", IMAGE_BUILT | {"ci/docs": CommitStatus("failure")})

        result = world.handle()

        assert result.outcome is Outcome.OK
        assert result.facts["image_digest"] == DIGEST

    def test_ci_that_turns_red_while_waiting_fails_the_release(self):
        world = World()
        world.code.set_statuses(
            REPO,
            "merge-1",
            {"ci/build": CommitStatus("pending")},
            {"ci/build": CommitStatus("failure")},
        )

        result = world.handle()

        assert result.outcome is Outcome.FAILED
        assert world.sleeper.slept == [10]

    def test_gives_up_retryably_when_no_digest_appears(self):
        world = World(limits=ReleaseLimits(image_timeout_seconds=30, poll_seconds=10))
        world.code.set_statuses(REPO, "merge-1", {"ci/build": CommitStatus("success", DIGEST)})

        with pytest.raises(RetryableError, match="no image digest was published for merge-1"):
            world.handle()

        assert world.sleeper.slept == [10, 10, 10]


class TestReleaseThroughApprovalPullRequest:
    BRANCH = "release/uc-1-prod"

    def pull(self, **changes):
        url = "https://git.test/factory/shop-gitops/pulls/2"
        return replace(type(WORK_PULL)(2, url, "sha-2", False, True), **changes)

    def test_opens_a_pull_request_and_waits_for_its_merge(self):
        world = World()
        world.code.then_pull_request(
            GITOPS, 2, self.pull(), self.pull(), self.pull(merged=True, open=False)
        )

        result = world.handle(environment="prod", mode="APPROVAL")

        (write,) = world.code.writes
        assert (write["branch"], write["base"]) == (self.BRANCH, "main")
        assert world.values("prod", self.BRANCH) == NEW_VALUES
        (opened,) = world.code.opened
        assert (opened["repository"], opened["branch"], opened["base"], opened["title"]) == (
            GITOPS,
            self.BRANCH,
            "main",
            f"Release shop {SHORT} to prod (uc-1)",
        )
        assert "Use case `uc-1`" in opened["body"]
        assert world.code.merged == [(REPO, 1)]
        assert world.sleeper.slept == [10, 10]
        assert world.beats == 2
        assert world.values("prod") == NEW_VALUES
        assert result.outcome is Outcome.OK
        assert result.links == {
            "releasePullRequest:prod": "https://git.test/factory/shop-gitops/pulls/2"
        }
        assert len(world.ledger.records) == 1

    def test_an_open_release_pull_request_is_reused(self):
        world = World()
        existing = world.code.seed_pull_request(GITOPS, self.BRANCH)
        world.code.then_pull_request(GITOPS, 2, replace(existing, merged=True, open=False))

        result = world.handle(environment="prod", mode="APPROVAL")

        assert world.code.opened == []
        assert result.links["releasePullRequest:prod"] == existing.url

    def test_a_closed_release_pull_request_stops_the_release_retryably(self):
        world = World()
        world.code.then_pull_request(GITOPS, 2, self.pull(open=False))

        with pytest.raises(RetryableError, match="release PR #2 for prod was closed or timed out"):
            world.handle(environment="prod", mode="APPROVAL")

        assert world.values("prod") == OLD_VALUES
        assert world.ledger.records == []
        assert world.observer.asked == []

    def test_an_approval_that_never_comes_times_out(self):
        world = World(limits=ReleaseLimits(approval_timeout_seconds=20, poll_seconds=10))

        with pytest.raises(RetryableError, match="closed or timed out"):
            world.handle(environment="prod", mode="APPROVAL")

        assert world.sleeper.slept == [10, 10]

    @pytest.mark.parametrize("mode", ["AUTO", "NOTIFY"])
    def test_other_modes_write_directly(self, mode):
        world = World()

        world.handle(environment="prod", mode=mode)

        assert world.code.opened == []
        assert world.values("prod") == NEW_VALUES


WORK_PULL = FakeCodeHost().seed_pull_request(REPO, "x")


class TestRollout:
    def test_waits_until_the_new_version_is_synced_and_healthy(self):
        world = World(OLD_RUNNING, PROGRESSING, RUNNING)

        result = world.handle()

        assert result.outcome is Outcome.OK
        assert world.observer.asked == ["shop-dev"] * 3
        assert world.sleeper.slept == [10, 10]
        assert world.beats == 2

    def test_a_degraded_new_version_is_rolled_back_in_git(self):
        world = World(PROGRESSING, DEGRADED)

        result = world.handle()

        assert world.values("dev") == OLD_VALUES
        release, rollback = world.code.writes
        assert release["content"] == NEW_VALUES
        assert rollback["content"] == OLD_VALUES
        assert (rollback["branch"], rollback["base"]) == ("main", "main")
        assert rollback["message"] == (
            f"Roll back shop in dev: {SHORT} did not become healthy (uc-1)"
        )
        assert result.outcome is Outcome.FAILED
        assert result.summary == f"dev: {SHORT} did not become healthy and was rolled back"
        assert result.output == {"environment": "dev", "digest": DIGEST, "rolledBack": True}
        assert result.facts == {"image_digest": DIGEST, "merge_commit": "merge-1"}
        assert result.links == {"deployment:dev": "https://argo.test/applications/shop-dev"}
        assert world.ledger.records == []
        assert world.smoke.urls == []

    def test_degradation_is_remembered_once_the_new_version_was_seen(self):
        gone_degraded = replace(OLD_RUNNING, healthy=False, degraded=True)
        world = World(PROGRESSING, gone_degraded, RUNNING)

        result = world.handle()

        assert result.output["rolledBack"] is True
        assert world.observer.asked == ["shop-dev"] * 2

    def test_a_degraded_old_version_does_not_abort_the_rollout(self):
        old_degraded = replace(OLD_RUNNING, healthy=False, degraded=True)
        world = World(old_degraded, RUNNING)

        assert world.handle().outcome is Outcome.OK

    def test_a_rollout_that_never_finishes_is_rolled_back(self):
        world = World(
            Deployment(found=False),
            limits=ReleaseLimits(rollout_timeout_seconds=30, poll_seconds=10),
        )

        result = world.handle()

        assert result.output["rolledBack"] is True
        assert world.sleeper.slept == [10, 10, 10]
        assert world.values("dev") == OLD_VALUES

    def test_a_failed_smoke_test_fails_the_release_but_is_not_rolled_back(self):
        world = World(smoke=False)

        result = world.handle()

        assert result.outcome is Outcome.FAILED
        assert result.summary == (
            "dev: rollout finished but the smoke test against https://dev.shop.test/healthz failed"
        )
        assert result.output == {"environment": "dev", "digest": DIGEST, "rolledBack": False}
        assert world.values("dev") == NEW_VALUES
        assert world.ledger.records == []

    def test_a_failed_rollout_of_an_already_pinned_digest_leaves_git_alone(self):
        world = World(DEGRADED, values=NEW_VALUES)

        result = world.handle()

        assert world.code.writes == []
        assert world.values("dev") == NEW_VALUES
        assert result.outcome is Outcome.FAILED
        assert result.summary == f"dev: {SHORT} did not become healthy"
        assert result.output == {"environment": "dev", "digest": DIGEST, "rolledBack": False}
        assert world.ledger.records == []
