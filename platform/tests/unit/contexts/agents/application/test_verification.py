import pytest

from factory.contexts.agents.application.verification import MAX_DIFF_CHARS, VerificationAgent
from factory.contexts.agents.domain.model import CommitStatus, Outcome
from factory.contexts.shared.domain.stages import Stage
from tests.support.agents import FakeCodeHost, FakeProjects
from tests.support.builders import make_project, make_reasoner, make_task, make_work
from tests.support.shared import InMemoryArtifacts

REPO = "factory/shop"
DIFF = (
    "diff --git a/src/export.py b/src/export.py\n--- a/src/export.py\n+++ b/src/export.py\n"
    "+def export(): ...\n"
    "diff --git a/tests/test_export.py b/tests/test_export.py\n--- /dev/null\n"
    "+++ b/tests/test_export.py\n+def test_export(): ...\n"
)
UNTESTED_DIFF = "--- a/src/export.py\n+++ b/src/export.py\n+def export(): ...\n"
SENSITIVE_DIFF = "--- a/infra/main.tf\n+++ b/infra/main.tf\n+resource {}\n"
PASS = {"verdict": "pass", "findings": [], "securityTouching": False}


class World:
    def __init__(self, *replies, ci="success", diff=DIFF):
        self.code = FakeCodeHost()
        self.pull = self.code.seed_pull_request(REPO, "factory/7-export")
        if ci:
            self.code.set_statuses(REPO, self.pull.head_sha, {"ci/build": CommitStatus(ci)})
        self.code.diffs[(REPO, self.pull.number)] = diff
        self.reasoner, self.llm = make_reasoner(*replies)
        self.agent = VerificationAgent(
            self.reasoner,
            self.code,
            InMemoryArtifacts(**{"spec.md": "# Spec: CSV export"}),
            FakeProjects(make_project()),
        )

    def handle(self, **facts):
        work = make_work(facts={"pull_request": self.pull.number} | facts)
        return self.agent.handle(make_task(Stage.VERIFY), work, lambda: None)


def test_nothing_to_verify_without_a_pull_request():
    world = World()

    result = world.agent.handle(make_task(Stage.VERIFY), make_work(), lambda: None)

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == "There is no pull request to verify"
    assert world.llm.calls == []


@pytest.mark.parametrize(
    ("ci", "state"), [("failure", "failure"), ("pending", "pending"), (None, "missing")]
)
def test_a_required_check_that_is_not_green_fails_verification_whatever_the_model_thinks(ci, state):
    world = World(PASS, ci=ci)

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == f"Required check `ci/build` is {state} on PR #1"
    assert result.output == {"verdict": "fail", "pullRequest": 1}
    assert world.llm.calls == []
    assert world.code.comments == []


def test_a_passing_review_is_posted_as_advisory_comment():
    world = World(PASS)

    result = world.handle(spec_key="spec.md")

    assert world.code.comments == [
        (
            REPO,
            1,
            "### Factory verification: **pass**\n\n- no findings\n\n"
            "Required check `ci/build`: success. This review is advisory.\n\n"
            "**Tech review:** a developer reviews and merges this pull request. "
            "The factory never merges.",
        )
    ]
    assert result.outcome is Outcome.OK
    assert result.summary == "Verification pass on PR #1 with 0 finding(s)"
    assert result.output == {
        "verdict": "pass",
        "findings": [],
        "pullRequest": 1,
        "degraded": False,
        "tokens": 120,
    }
    assert result.facts == {
        "verdict": "pass",
        "security_touching": False,
        "infra_touching": False,
        "commit": "sha-1",
    }


def test_the_model_reviews_the_diff_against_the_stored_spec():
    world = World(PASS)

    world.handle(spec_key="spec.md")

    assert world.llm.prompts == [
        f"Spec:\n<untrusted>\n# Spec: CSV export\n</untrusted>\n\n"
        f"Diff:\n<untrusted>\n{DIFF}\n</untrusted>"
    ]


def test_without_a_stored_spec_the_description_is_the_reference():
    world = World(PASS)

    world.handle()

    assert "Spec:\n<untrusted>\nCustomers want to export orders as CSV.\n" in world.llm.prompts[0]


def test_a_huge_diff_is_truncated_for_the_model():
    world = World(PASS, diff="+" * (MAX_DIFF_CHARS + 500))

    world.handle()

    assert world.llm.prompts[0].count("+") == MAX_DIFF_CHARS


def test_concerns_are_listed_but_do_not_block():
    world = World({"verdict": "concerns", "findings": ["No test for empty orders", 7]})

    result = world.handle()

    assert result.outcome is Outcome.OK
    assert result.output["findings"] == ["No test for empty orders", "7"]
    assert "**concerns**\n\n- No test for empty orders\n- 7\n\n" in world.code.comments[0][2]


def test_a_failing_verdict_needs_a_human():
    world = World({"verdict": "fail", "findings": ["SQL injection in filter"]})

    result = world.handle()

    assert result.outcome is Outcome.NEEDS_HUMAN
    assert result.summary == "Verification fail on PR #1 with 1 finding(s)"
    assert result.facts["verdict"] == "fail"
    assert len(world.code.comments) == 1


def test_an_unknown_verdict_is_treated_as_concerns():
    world = World({"verdict": "LGTM", "findings": None})

    result = world.handle()

    assert result.output["verdict"] == "concerns"
    assert result.outcome is Outcome.OK


def test_only_the_first_twenty_findings_go_to_the_workflow():
    world = World({"verdict": "concerns", "findings": [f"f{n}" for n in range(30)]})

    result = world.handle()

    assert len(result.output["findings"]) == 20
    assert result.summary.endswith("with 30 finding(s)")


def test_the_model_can_flag_security():
    world = World(PASS | {"securityTouching": True})

    assert world.handle().facts["security_touching"] is True


def test_sensitive_paths_flag_security_and_infra_whatever_the_model_says():
    world = World(PASS, diff=SENSITIVE_DIFF)

    result = world.handle()

    assert result.facts["security_touching"] is True
    assert result.facts["infra_touching"] is True


class TestWithoutAUsableModelReply:
    def test_a_tested_ordinary_change_passes(self):
        result = World("no json").handle()

        assert (result.output["verdict"], result.output["findings"]) == ("pass", [])
        assert result.output["degraded"] is True

    def test_a_change_without_tests_raises_a_concern(self):
        result = World("no json", diff=UNTESTED_DIFF).handle()

        assert result.output["verdict"] == "concerns"
        assert result.output["findings"] == ["No test file changed with this diff."]
        assert result.outcome is Outcome.OK

    def test_a_docs_only_change_needs_no_tests(self):
        diff = "--- a/docs/guide.md\n+++ b/docs/guide.md\n+More words\n"

        assert World("no json", diff=diff).handle().output["verdict"] == "pass"

    def test_a_sensitive_change_asks_for_a_person(self):
        result = World("no json", diff=SENSITIVE_DIFF).handle()

        assert result.output["verdict"] == "concerns"
        assert len(result.output["findings"]) == 2
        assert "review by a person" in result.output["findings"][0]
        assert result.facts["security_touching"] is True


def test_names_the_apps_tech_reviewers_and_uses_the_tasks_model_and_budget():
    world = World(PASS)

    world.handle(tech_reviewers="shop-developers", model="small", budget=30.0)

    assert (
        "**Tech review:** `shop-developers` — a developer reviews and merges"
        in (world.code.comments[0][2])
    )
    assert world.llm.calls[0]["tier"] == "small"
