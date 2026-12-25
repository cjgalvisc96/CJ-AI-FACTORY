import pytest

from factory.contexts.agents.domain.model import AgentResult, Deployment, Outcome
from tests.support.builders import DIGEST, OTHER_DIGEST, make_project, make_task, make_work

IMAGE = f"registry.test/shop@{DIGEST}"


class TestDeploymentRuns:
    def test_a_synced_healthy_deployment_runs_the_digest_it_shows(self):
        deployment = Deployment(True, synced=True, healthy=True, images=("sidecar:1", IMAGE))

        assert deployment.runs(DIGEST)
        assert not deployment.runs(OTHER_DIGEST)

    @pytest.mark.parametrize(
        "deployment",
        [
            Deployment(False, synced=True, healthy=True, images=(IMAGE,)),
            Deployment(True, synced=False, healthy=True, images=(IMAGE,)),
            Deployment(True, synced=True, healthy=False, images=(IMAGE,)),
            Deployment(True, synced=True, healthy=True, images=()),
        ],
        ids=["not found", "out of sync", "unhealthy", "no images"],
    )
    def test_anything_less_does_not_count_as_running(self, deployment):
        assert not deployment.runs(DIGEST)


class TestAgentTask:
    def test_human_feedback_is_the_feedback_text(self):
        assert make_task(feedback="add tests").human_feedback == "add tests"

    def test_human_feedback_is_empty_without_feedback(self):
        assert make_task().human_feedback == ""
        assert make_task(mode="APPROVAL").human_feedback == ""


class TestAgentResult:
    def test_workflow_body_merges_status_summary_and_output(self):
        result = AgentResult(Outcome.NEEDS_HUMAN, "look at this", {"pullRequest": 3})

        assert result.to_workflow() == {
            "status": "needs_human",
            "summary": "look at this",
            "pullRequest": 3,
        }

    def test_workflow_summary_is_capped(self):
        assert len(AgentResult(Outcome.OK, "x" * 900).to_workflow()["summary"]) == 500


def test_project_resolves_its_environment_targets():
    project = make_project()

    assert project.target("prod").application == "shop-prod"
    with pytest.raises(KeyError):
        project.target("staging")


class TestTaskTerms:
    def test_before_triage_a_task_uses_the_default_model_and_has_no_money_budget(self):
        work = make_work()

        assert (work.model, work.budget) == ("default", None)

    def test_after_triage_it_uses_what_the_app_allows(self):
        work = make_work(facts={"model": "small", "budget": 30})

        assert (work.model, work.budget) == ("small", 30.0)
