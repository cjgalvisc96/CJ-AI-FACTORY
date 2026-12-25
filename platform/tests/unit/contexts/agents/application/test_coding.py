import pytest

from factory.contexts.agents.application.coding import CodingController, CodingLimits
from factory.contexts.agents.domain.model import CommitStatus, Outcome, SandboxState
from factory.contexts.shared.domain.stages import Stage
from tests.support.agents import SUCCEEDED, FakeCodeHost, FakeProjects, FakeSandboxes, FakeSleeper
from tests.support.builders import make_project, make_task, make_work
from tests.support.shared import InMemoryArtifacts

REPO = "factory/shop"
INFRA_REPO = "factory/infra-live"
BRANCH = "factory/7-csv-export-of-orders"
GREEN = {"ci/build": CommitStatus("success")}
RED = {"ci/build": CommitStatus("failure", "2 tests failed", "https://ci.test/1")}
PENDING = {"ci/build": CommitStatus("pending")}
RUNNING = SandboxState("running")
CRASHED = SandboxState("failed", log_tail="Traceback: boom")
WORK = make_work(
    facts={"ticket_number": 7, "ticket_title": "CSV export of orders", "spec_key": "spec.md"},
    links={"ticket": "https://tickets.test/task/7"},
)


class World:
    def __init__(self, *runs, limits=None):
        self.sandboxes = FakeSandboxes(*runs)
        self.code = FakeCodeHost()
        self.sleeper = FakeSleeper()
        self.beats = 0
        self.controller = CodingController(
            self.sandboxes,
            self.code,
            InMemoryArtifacts(**{"spec.md": "# Spec: CSV export"}),
            FakeProjects(make_project()),
            self.sleeper,
            limits or CodingLimits(max_attempts=3, poll_seconds=10),
        )

    def ci(self, *snapshots, sha="sha-1"):
        self.code.set_statuses(REPO, sha, *snapshots)

    def beat(self):
        self.beats += 1

    def handle(self, work=WORK, **task):
        return self.controller.handle(make_task(Stage.IMPLEMENT, **task), work, self.beat)


def test_a_green_first_attempt_ends_with_an_open_pull_request():
    world = World()
    world.ci(GREEN)

    result = world.handle()

    (spec,) = world.sandboxes.launched
    assert (spec.use_case_id, spec.attempt) == ("uc-1", 1)
    assert (spec.repository, spec.branch, spec.base_branch) == (
        "https://git.test/factory/shop.git",
        BRANCH,
        "main",
    )
    assert spec.instructions == "# Spec: CSV export"
    (opened,) = world.code.opened
    assert opened == {
        "repository": REPO,
        "branch": BRANCH,
        "base": "main",
        "title": "CSV export of orders (ticket 7)",
        "body": "Ticket: https://tickets.test/task/7\n\nUse case `uc-1`.\n\nImplemented the change",
    }
    assert result.outcome is Outcome.OK
    assert result.summary == "PR #1 is green after 1 attempt(s)"
    assert result.output == {"pullRequest": 1, "attempts": 1, "degraded": False}
    assert result.links == {"pullRequest": "https://git.test/factory/shop/pulls/1"}
    assert result.facts == {"branch": BRANCH, "pull_request": 1, "commit": "sha-1"}
    assert world.sleeper.slept == []


def test_the_sandbox_gets_a_scoped_token_that_is_revoked_afterwards():
    world = World()
    world.ci(GREEN)

    world.handle()

    (token,) = world.code.minted
    assert token.id == "sandbox-uc-1-1"
    assert world.sandboxes.launched[0].git_token == token
    assert world.code.revoked == [token]
    assert world.sandboxes.cleaned == ["job-1"]


def test_without_ticket_or_spec_the_use_case_itself_names_the_work():
    world = World()
    world.ci(GREEN)

    result = world.handle(make_work())

    spec = world.sandboxes.launched[0]
    assert spec.branch == "factory/uc-1-add-csv-export"
    assert spec.instructions == "Customers want to export orders as CSV."
    assert world.code.opened[0]["title"] == "Add CSV export (ticket uc-1)"
    assert result.facts["branch"] == "factory/uc-1-add-csv-export"


def test_a_rework_continues_on_the_existing_branch_and_pull_request():
    world = World()
    existing = world.code.seed_pull_request(REPO, "factory/7-old-name")
    world.ci(GREEN, sha=existing.head_sha)

    result = world.handle(
        make_work(facts=WORK.facts | {"branch": "factory/7-old-name"}),
        feedback="Use semicolons as separator",
    )

    spec = world.sandboxes.launched[0]
    assert spec.branch == "factory/7-old-name"
    assert spec.instructions == (
        "# Spec: CSV export\n\n## Reviewer feedback\n\nUse semicolons as separator\n"
    )
    assert world.code.opened == []
    assert result.output["pullRequest"] == existing.number


def test_a_degraded_sandbox_run_is_reported_as_such():
    world = World([SandboxState("succeeded", {"summary": "offline", "degraded": True})])
    world.ci(GREEN)

    assert world.handle().output["degraded"] is True


def test_waits_for_the_sandbox_and_for_ci_with_heartbeats():
    world = World([RUNNING, RUNNING, SUCCEEDED])
    world.ci(PENDING, {}, GREEN)

    result = world.handle()

    assert result.outcome is Outcome.OK
    assert world.sleeper.slept == [10, 10, 10, 10]
    assert world.beats == 4


def test_a_sandbox_failure_is_fed_into_the_next_attempt():
    world = World([CRASHED], [SUCCEEDED])
    world.ci(GREEN)

    result = world.handle()

    first, second = world.sandboxes.launched
    assert (first.attempt, second.attempt) == (1, 2)
    assert second.instructions == (
        "# Spec: CSV export\n\n## Previous attempt failed in the sandbox\n\n"
        "```\nTraceback: boom\n```\n"
    )
    assert result.summary == "PR #1 is green after 2 attempt(s)"
    assert [t.id for t in world.code.revoked] == ["sandbox-uc-1-1", "sandbox-uc-1-2"]
    assert world.sandboxes.cleaned == ["job-1", "job-2"]


def test_only_the_tail_of_a_long_sandbox_log_is_passed_on():
    world = World([SandboxState("failed", log_tail="A" * 500 + "Z" * 2000)], [SUCCEEDED])
    world.ci(GREEN)

    world.handle()

    instructions = world.sandboxes.launched[1].instructions
    assert "Z" * 2000 in instructions
    assert "A" not in instructions.split("```")[1]


def test_a_ci_failure_is_fed_into_the_next_attempt_on_the_same_pull_request():
    world = World()
    world.ci(RED, GREEN)

    result = world.handle()

    second = world.sandboxes.launched[1]
    assert second.instructions == (
        "# Spec: CSV export\n\n## CI failed on the previous attempt\n\n"
        "`ci/build` reported failure: 2 tests failed https://ci.test/1\n\n"
        "Fix the failure without weakening the tests.\n"
    )
    assert len(world.code.opened) == 1
    assert result.outcome is Outcome.OK
    assert result.output == {"pullRequest": 1, "attempts": 2, "degraded": False}


def test_the_fix_loop_is_bounded_and_then_a_human_takes_over():
    world = World(limits=CodingLimits(max_attempts=2, poll_seconds=10))
    world.ci({"ci/build": CommitStatus("error", "runner died")})

    result = world.handle()

    assert len(world.sandboxes.launched) == 2
    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == "No green pull request after 2 attempts"
    assert result.output == {"attempts": 2, "pullRequest": 1}
    assert result.links == {"pullRequest": "https://git.test/factory/shop/pulls/1"}
    assert result.facts == {"branch": BRANCH, "pull_request": 1, "commit": "sha-1"}
    assert len(world.code.revoked) == 2


def test_when_every_sandbox_attempt_fails_there_is_no_pull_request_to_show():
    world = World([CRASHED], [CRASHED], [CRASHED])

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.output == {"attempts": 3}
    assert result.links == {}
    assert result.facts == {"branch": BRANCH}
    assert world.code.opened == []


def test_a_sandbox_that_never_finishes_times_out_and_is_cleaned_up():
    limits = CodingLimits(max_attempts=1, sandbox_timeout_seconds=30, poll_seconds=10)
    world = World([RUNNING], limits=limits)

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert world.sleeper.slept == [10, 10, 10]
    assert world.beats == 3
    assert world.code.revoked == world.code.minted
    assert world.sandboxes.cleaned == ["job-1"]
    assert world.code.opened == []


def test_a_sandbox_timeout_is_reported_to_the_next_attempt():
    limits = CodingLimits(max_attempts=2, sandbox_timeout_seconds=10, poll_seconds=10)
    world = World([RUNNING], [SUCCEEDED], limits=limits)
    world.ci(GREEN)

    world.handle()

    assert "```\nsandbox timed out\n```" in world.sandboxes.launched[1].instructions


def test_ci_that_never_reports_counts_as_a_failed_attempt():
    limits = CodingLimits(max_attempts=2, ci_timeout_seconds=20, poll_seconds=10)
    world = World(limits=limits)

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert world.sleeper.slept == [10, 10, 10, 10]
    assert "`ci/build` did not report within 20s" in world.sandboxes.launched[1].instructions


def test_ci_is_read_from_the_current_head_of_the_pull_request():
    world = World()
    world.ci(RED, sha="sha-1")
    world.code.set_statuses(REPO, "sha-fixed", GREEN)
    pull = world.code.seed_pull_request(REPO, BRANCH)
    world.code.then_pull_request(
        REPO, pull.number, pull, type(pull)(1, pull.url, "sha-fixed", False, True)
    )

    result = world.handle()

    assert result.output["attempts"] == 2


def test_only_the_projects_required_check_counts():
    limits = CodingLimits(max_attempts=1, ci_timeout_seconds=10, poll_seconds=10)
    world = World(limits=limits)
    world.ci({"lint/optional": CommitStatus("success")})

    assert world.handle().outcome is Outcome.NEEDS_HUMAN


class TestInfrastructureProposal:
    WORK = make_work(facts=WORK.facts | {"infra_changes": ["S3 bucket", "SQS queue"]})

    def test_infrastructure_needs_become_a_pull_request_for_humans(self):
        world = World()
        world.ci(GREEN, sha="sha-2")

        result = world.handle(self.WORK)

        body = "# Infrastructure request for use case `uc-1`\n\n- S3 bucket\n- SQS queue\n"
        assert world.code.file(INFRA_REPO, "proposals/uc-1.md", "factory/uc-1-infra") == body
        assert world.code.file(INFRA_REPO, "proposals/uc-1.md", "main") is None
        (write,) = world.code.writes
        assert (write["message"], write["base"]) == ("Propose infrastructure for uc-1", "main")
        infra, change = world.code.opened
        assert (infra["repository"], infra["branch"], infra["base"], infra["title"]) == (
            INFRA_REPO,
            "factory/uc-1-infra",
            "main",
            "Infrastructure for Add CSV export",
        )
        assert infra["body"].endswith(body)
        assert "apply needs a human approval" in infra["body"]
        assert change["repository"] == REPO
        assert result.links == {
            "infraPullRequest": "https://git.test/factory/infra-live/pulls/1",
            "pullRequest": "https://git.test/factory/shop/pulls/2",
        }

    def test_an_open_proposal_is_reused(self):
        world = World()
        existing = world.code.seed_pull_request(INFRA_REPO, "factory/uc-1-infra")
        world.ci(GREEN, sha="sha-2")

        result = world.handle(self.WORK)

        assert world.code.writes == []
        assert [o["repository"] for o in world.code.opened] == [REPO]
        assert result.links["infraPullRequest"] == existing.url

    def test_the_proposal_link_survives_a_failed_implementation(self):
        world = World([CRASHED], limits=CodingLimits(max_attempts=1))

        result = world.handle(self.WORK)

        assert result.outcome is Outcome.NEEDS_HUMAN
        assert list(result.links) == ["infraPullRequest"]

    @pytest.mark.parametrize("changes", [[], None])
    def test_no_infrastructure_changes_no_proposal(self, changes):
        world = World()
        world.ci(GREEN)

        result = world.handle(make_work(facts=WORK.facts | {"infra_changes": changes}))

        assert world.code.writes == []
        assert "infraPullRequest" not in result.links


class TestAppSettings:
    WORK = make_work(
        facts=WORK.facts | {"retries": 1, "models": ["small", "default"], "model": "small"}
    )

    def test_the_apps_retries_bound_the_loop_and_later_attempts_use_the_next_model(self):
        world = World([CRASHED], [CRASHED], limits=CodingLimits(max_attempts=5, poll_seconds=10))

        result = world.handle(self.WORK)

        assert [s.model for s in world.sandboxes.launched] == ["small", "default"]
        assert result.outcome is Outcome.NEEDS_HUMAN
        assert result.summary == "No green pull request after 2 attempts"
        assert result.output == {"attempts": 2}

    def test_without_app_settings_the_factory_defaults_apply(self):
        world = World()
        world.ci(GREEN)

        world.handle()

        assert [s.model for s in world.sandboxes.launched] == ["default"]

    def test_a_change_under_the_apps_harness_is_never_offered_for_review(self):
        world = World()
        world.code.diffs[(REPO, 1)] = "--- a/.ai-factory/factory.yml\n+++ b/.ai-factory/factory.yml"

        result = world.handle(self.WORK)

        assert result.outcome is Outcome.NEEDS_HUMAN
        assert len(world.sandboxes.launched) == 2
        assert "## The previous attempt changed `.ai-factory/`" in (
            world.sandboxes.launched[1].instructions
        )
        assert world.sleeper.slept == []
