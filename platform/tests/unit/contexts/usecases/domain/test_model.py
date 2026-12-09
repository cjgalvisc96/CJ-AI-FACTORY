from datetime import timedelta

import pytest

from factory.contexts.shared.domain.errors import ConflictError, ValidationError
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.domain.model import (
    STATUS_BY_STAGE,
    RunStatus,
    StageRun,
    Status,
)
from tests.support.builders import make_use_case
from tests.support.shared import T0

LATER = T0 + timedelta(minutes=5)


def make_run(**overrides):
    arguments = {
        "use_case_id": "uc-1",
        "stage": Stage.IMPLEMENT,
        "environment": "factory",
        "attempt": 2,
        "started_at": T0,
        "task_token": "token",
    }
    return StageRun(**(arguments | overrides))


class TestSubmit:
    def test_starts_received_with_trimmed_text(self):
        use_case = make_use_case(title="  Add export  ", description="  details \n")

        assert use_case.status is Status.RECEIVED
        assert use_case.title == "Add export"
        assert use_case.description == "details"
        assert use_case.created_at == use_case.updated_at == T0
        assert use_case.stage is None
        assert not use_case.is_terminal

    def test_caps_the_title_at_200_characters(self):
        assert len(make_use_case(title="x" * 500).title) == 200

    @pytest.mark.parametrize("title", ["", "   ", "\n\t"])
    def test_refuses_a_blank_title(self, title):
        with pytest.raises(ValidationError, match="title"):
            make_use_case(title=title)

    def test_refuses_no_target_environment(self):
        with pytest.raises(ValidationError, match="environment"):
            make_use_case(environments=[])


class TestWorkflow:
    def test_records_the_execution(self):
        use_case = make_use_case()

        use_case.workflow_started("arn:1", LATER)

        assert use_case.execution_arn == "arn:1"
        assert use_case.updated_at == LATER

    def test_refuses_a_second_workflow(self):
        use_case = make_use_case()
        use_case.workflow_started("arn:1", T0)

        with pytest.raises(ConflictError, match="already has a workflow"):
            use_case.workflow_started("arn:2", LATER)

        assert use_case.execution_arn == "arn:1"


class TestStages:
    @pytest.mark.parametrize(("stage", "status"), list(STATUS_BY_STAGE.items()))
    def test_entering_a_stage_sets_the_matching_status(self, stage, status):
        use_case = make_use_case()

        use_case.enter(stage, "dev", LATER)

        assert (use_case.stage, use_case.environment, use_case.status) == (stage, "dev", status)
        assert use_case.updated_at == LATER

    def test_entering_a_stage_clears_the_approval_wait(self):
        use_case = make_use_case()
        use_case.await_approval(T0)

        use_case.enter(Stage.SPEC, "factory", LATER)

        assert not use_case.waiting_for_approval

    @pytest.mark.parametrize("status", [Status.MONITORING, Status.REJECTED, Status.FAILED])
    def test_a_closed_use_case_cannot_change_stage_or_wait(self, status):
        use_case = make_use_case()
        use_case.close(status, T0)

        assert use_case.is_terminal
        with pytest.raises(ConflictError, match="cannot change stage"):
            use_case.enter(Stage.SPEC, "factory", LATER)
        with pytest.raises(ConflictError):
            use_case.await_approval(LATER)

    def test_stage_finished_records_whether_a_human_is_needed(self):
        use_case = make_use_case()

        use_case.stage_finished(True, LATER)
        assert use_case.needs_human
        use_case.stage_finished(False, LATER)
        assert not use_case.needs_human

    def test_resolving_an_approval_clears_wait_and_needs_human(self):
        use_case = make_use_case()
        use_case.stage_finished(True, T0)
        use_case.await_approval(T0)
        assert use_case.waiting_for_approval

        use_case.approval_resolved(LATER)

        assert not use_case.waiting_for_approval
        assert not use_case.needs_human
        assert use_case.updated_at == LATER


class TestLearn:
    def test_keeps_facts_and_links(self):
        use_case = make_use_case()

        use_case.learn(LATER, {"ticket": "https://t/1"}, ticket_number=1, kind="bug")
        use_case.learn(LATER, {"pullRequest": "https://p/2"}, pull_request=2)

        assert use_case.facts == {"ticket_number": 1, "kind": "bug", "pull_request": 2}
        assert use_case.links == {"ticket": "https://t/1", "pullRequest": "https://p/2"}
        assert use_case.updated_at == LATER

    def test_ignores_facts_without_a_value(self):
        use_case = make_use_case()
        use_case.learn(T0, branch="b")

        use_case.learn(LATER, branch=None, commit=None)

        assert use_case.facts == {"branch": "b"}

    @pytest.mark.parametrize("flag", ["infra_touching", "security_touching", "guardrail_tripped"])
    def test_risk_flags_ratchet_up_and_never_down(self, flag):
        use_case = make_use_case()

        use_case.learn(T0, **{flag: True})
        use_case.learn(LATER, **{flag: False})

        assert getattr(use_case, flag) is True
        assert flag not in use_case.facts


class TestSpendAndClose:
    def test_spend_adds_up_and_ignores_negative_amounts(self):
        use_case = make_use_case()

        use_case.spend(120)
        use_case.spend(-50)
        use_case.spend(30)

        assert use_case.tokens_used == 150

    def test_close_sets_a_terminal_status_and_stops_waiting(self):
        use_case = make_use_case()
        use_case.await_approval(T0)

        use_case.close(Status.REJECTED, LATER)

        assert use_case.status is Status.REJECTED
        assert not use_case.waiting_for_approval
        assert use_case.updated_at == LATER

    def test_close_refuses_a_status_that_is_not_terminal(self):
        use_case = make_use_case()

        with pytest.raises(ValidationError, match="not a terminal status"):
            use_case.close(Status.IMPLEMENTING, LATER)

        assert use_case.status is Status.RECEIVED


class TestStageRun:
    def test_key_sorts_attempts_within_a_stage_and_environment(self):
        assert make_run().key == "implement#factory#002"
        assert make_run(attempt=10).key > make_run(attempt=9).key

    def test_finish_records_the_result(self):
        run = make_run()

        run.finish(RunStatus.SUCCEEDED, "done", {"pullRequest": 4}, LATER)

        assert (run.status, run.summary, run.output, run.ended_at) == (
            RunStatus.SUCCEEDED,
            "done",
            {"pullRequest": 4},
            LATER,
        )

    def test_a_finished_run_cannot_be_finished_again(self):
        run = make_run()
        run.finish(RunStatus.FAILED, "boom", {}, LATER)

        with pytest.raises(ConflictError, match="already finished as FAILED"):
            run.finish(RunStatus.SUCCEEDED, "done", {}, LATER)

        assert run.summary == "boom"
