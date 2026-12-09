from datetime import timedelta

import pytest

from factory.contexts.governance.domain.model import (
    AutonomyMode,
    Decision,
    GateContext,
    GateStatus,
    Outcome,
    Principal,
    resolve_mode,
    validate_target,
)
from factory.contexts.shared.domain.errors import ConflictError, ValidationError
from tests.support.builders import make_gate
from tests.support.shared import T0

LATER = T0 + timedelta(minutes=1)


@pytest.mark.parametrize(
    ("run", "auto", "notify", "expected"),
    [
        (False, True, True, AutonomyMode.DISABLED),
        (False, False, False, AutonomyMode.DISABLED),
        (True, True, True, AutonomyMode.AUTO),
        (True, True, False, AutonomyMode.AUTO),
        (True, False, True, AutonomyMode.NOTIFY),
        (True, False, False, AutonomyMode.APPROVAL),
    ],
)
def test_resolve_mode_picks_the_most_permissive_allowed_mode(run, auto, notify, expected):
    assert resolve_mode(run=run, auto=auto, notify=notify) is expected


def test_principal_is_admin_only_through_the_admins_group():
    assert Principal("ana", frozenset({"admins", "devs"})).is_admin
    assert not Principal("bo", frozenset({"devs"})).is_admin
    assert not Principal("admins").is_admin


def test_gate_context_attributes_use_the_policy_store_names():
    context = GateContext("release", "prod", infra_touching=True, kill_switch=True)

    assert context.as_attributes() == {
        "stage": "release",
        "environment": "prod",
        "infraTouching": True,
        "securityTouching": False,
        "needsHuman": False,
        "guardrailTripped": False,
        "killSwitch": True,
    }


class TestOutcome:
    def test_workflow_body_without_a_target(self):
        outcome = Outcome(Decision.APPROVED, "ana", AutonomyMode.APPROVAL, "ship it")

        assert outcome.to_workflow() == {
            "decision": "approved",
            "actor": "ana",
            "mode": "APPROVAL",
            "feedback": "ship it",
        }

    def test_workflow_body_names_the_target_stage_of_a_rework(self):
        outcome = Outcome(Decision.REWORK, "ana", AutonomyMode.APPROVAL, "redo", "spec")

        assert outcome.to_workflow()["targetStage"] == "spec"


class TestValidateTarget:
    @pytest.mark.parametrize("stage", ["intake", "spec", "implement", "verify"])
    def test_defaults_to_the_current_factory_stage(self, stage):
        assert validate_target(None, stage) == stage

    @pytest.mark.parametrize("stage", ["release", "", "interrupt"])
    def test_has_no_default_outside_the_reworkable_stages(self, stage):
        assert validate_target(None, stage) is None

    def test_accepts_an_earlier_factory_stage(self):
        assert validate_target("spec", "verify") == "spec"
        assert validate_target("implement", "release") == "implement"

    @pytest.mark.parametrize("target", ["release", "prod", ""])
    def test_refuses_targets_that_are_not_factory_stages(self, target):
        with pytest.raises(ValidationError, match="cannot send work back"):
            validate_target(target, "verify")


class TestGateDecide:
    def test_approval_records_who_and_when(self):
        gate = make_gate(stage="verify")

        outcome = gate.decide(Decision.APPROVED, "ana", "ok", "spec", LATER)

        assert gate.status is GateStatus.APPROVED
        assert (gate.decided_by, gate.decided_at, gate.feedback) == ("ana", LATER, "ok")
        assert gate.target_stage is None
        assert outcome == Outcome(Decision.APPROVED, "ana", AutonomyMode.APPROVAL, "ok", None)

    def test_rejection_ignores_any_target_stage(self):
        gate = make_gate()

        outcome = gate.decide(Decision.REJECTED, "ana", "no", "intake", LATER)

        assert gate.status is GateStatus.REJECTED
        assert outcome.target_stage is None

    def test_rework_defaults_to_the_gates_own_stage(self):
        gate = make_gate(stage="implement")

        outcome = gate.decide(Decision.REWORK, "ana", "tests missing", None, LATER)

        assert gate.status is GateStatus.REWORK
        assert gate.target_stage == outcome.target_stage == "implement"

    def test_rework_can_go_back_to_an_earlier_stage(self):
        gate = make_gate(stage="verify")

        assert gate.decide(Decision.REWORK, "ana", "", "spec", LATER).target_stage == "spec"

    def test_a_release_gate_reworks_without_a_target(self):
        gate = make_gate(stage="release")

        outcome = gate.decide(Decision.REWORK, "ana", "", None, LATER)

        assert outcome.target_stage is None
        assert "targetStage" not in outcome.to_workflow()

    def test_an_invalid_rework_target_leaves_the_gate_pending(self):
        gate = make_gate()

        with pytest.raises(ValidationError):
            gate.decide(Decision.REWORK, "ana", "", "production", LATER)

        assert gate.status is GateStatus.PENDING
        assert gate.decided_by is None

    def test_a_gate_is_decided_once(self):
        gate = make_gate()
        gate.decide(Decision.APPROVED, "ana", "", None, LATER)

        with pytest.raises(ConflictError, match="already decided"):
            gate.decide(Decision.REJECTED, "bo", "", None, LATER)

        assert gate.status is GateStatus.APPROVED
        assert gate.decided_by == "ana"

    def test_the_outcome_carries_the_gates_mode(self):
        gate = make_gate(mode=AutonomyMode.NOTIFY)

        assert gate.decide(Decision.APPROVED, "policy", "", None, LATER).mode is AutonomyMode.NOTIFY
