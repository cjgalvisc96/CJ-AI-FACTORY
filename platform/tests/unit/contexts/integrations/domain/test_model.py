from factory.contexts.integrations.domain.model import CATALOG, TRIGGERS, Workflow, render
from tests.support.builders import T0, TENANT


def workflow(**overrides):
    values = {
        "id": "wf-1",
        "tenant_id": TENANT,
        "name": "Tell the team",
        "trigger": "approval.requested",
        "conditions": {},
        "steps": [],
        "enabled": True,
        "created_by": "root",
        "created_at": T0,
    }
    return Workflow(**{**values, **overrides})


def test_render_substitutes_event_values_and_blanks_unknown_ones():
    assert render("{{title}} at {{ stage }}{{nope}}", {"title": "Fix", "stage": "spec"}) == (
        "Fix at spec"
    )


def test_render_never_expands_a_placeholder_that_arrives_inside_a_value():
    context = {"title": "{{secret}}", "secret": "hunter2"}

    assert render("New: {{title}}", context) == "New: {{secret}}"


def test_a_workflow_matches_its_trigger_only_when_enabled():
    assert workflow().matches("approval.requested", {})
    assert not workflow().matches("stage.failed", {})
    assert not workflow(enabled=False).matches("approval.requested", {})


def test_conditions_narrow_a_workflow_to_a_stage_or_environment():
    prod_only = workflow(conditions={"environment": "prod", "stage": ""})

    assert prod_only.matches("approval.requested", {"environment": "prod", "stage": "release"})
    assert not prod_only.matches("approval.requested", {"environment": "dev"})


def test_every_kind_offers_an_action_and_keeps_its_credentials_secret():
    for kind in CATALOG.values():
        assert kind.actions, kind.key
        for field in kind.settings:
            if any(word in field.key for word in ("token", "secret", "webhook")):
                assert field.secret, f"{kind.key}.{field.key}"
    assert {"slack", "msteams", "outlook", "jira", "trello", "github", "gitlab", "aws"} <= set(
        CATALOG
    )
    assert "approval.requested" in TRIGGERS
