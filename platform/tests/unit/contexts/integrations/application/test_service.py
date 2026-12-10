import pytest

from factory.contexts.integrations.application.service import (
    TEST_INTEGRATION,
    TEST_WORKFLOW,
    SaveIntegration,
    SaveWorkflow,
)
from factory.contexts.integrations.domain.model import Step
from factory.contexts.shared.domain.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from tests.support.integrations import ADMIN, VIEWER, IntegrationsWorld

SLACK = SaveIntegration("slack", " Team channel ", {"webhook_url": "https://hooks.test/T/B/x"})
JIRA = SaveIntegration(
    "jira",
    "Ops board",
    {
        "base_url": "https://acme.atlassian.net",
        "email": "bot@acme.test",
        "api_token": "jira-token",
        "project_key": "OPS",
    },
)


@pytest.fixture
def world() -> IntegrationsWorld:
    return IntegrationsWorld()


def notify(world: IntegrationsWorld, **overrides) -> SaveWorkflow:
    slack = world.integration_service.create(ADMIN, SLACK)
    values = {
        "name": "Ask for a decision",
        "trigger": "approval.requested",
        "conditions": {},
        "steps": [
            Step(slack.id, "post_message", {"text": "{{title}} waits at {{stage}}: {{url}}"})
        ],
    }
    return SaveWorkflow(**{**values, **overrides})


# --- integrations ---------------------------------------------------------------------------


def test_credentials_go_to_the_vault_and_never_into_the_stored_integration(world):
    created = world.integration_service.create(ADMIN, JIRA)

    assert created.name == "Ops board"
    assert created.settings == {
        "base_url": "https://acme.atlassian.net",
        "email": "bot@acme.test",
        "project_key": "OPS",
    }
    assert world.vault.secrets[created.id] == {"api_token": "jira-token"}
    assert world.integration_service.all() == [created]


def test_only_administrators_change_integrations_and_workflows(world):
    with pytest.raises(ForbiddenError):
        world.integration_service.create(VIEWER, SLACK)
    slack = world.integration_service.create(ADMIN, SLACK)
    for forbidden in (
        lambda: world.integration_service.update(VIEWER, slack.id, SLACK),
        lambda: world.integration_service.delete(VIEWER, slack.id),
        lambda: world.integration_service.test(VIEWER, slack.id),
        lambda: world.workflow_service.create(VIEWER, notify(world)),
        lambda: world.workflow_service.update(VIEWER, "wf", notify(world)),
        lambda: world.workflow_service.delete(VIEWER, "wf"),
        lambda: world.workflow_service.test(VIEWER, "wf"),
    ):
        with pytest.raises(ForbiddenError):
            forbidden()


@pytest.mark.parametrize(
    ("command", "message"),
    [
        (SaveIntegration("fax", "x", {}), "unknown kind"),
        (SaveIntegration("slack", "  ", {"webhook_url": "https://h.test"}), "needs a name"),
        (SaveIntegration("slack", "x", {}), "'Incoming webhook URL' is required"),
        (SaveIntegration("jira", "x", {"api_token": "t"}), "'Site URL' is required"),
        (
            SaveIntegration("webhook", "x", {"url": "ftp://files.test"}),
            "must be an http(s) URL",
        ),
    ],
)
def test_an_incomplete_or_malformed_integration_is_refused(world, command, message):
    with pytest.raises(ValidationError, match=message.replace("(", r"\(").replace(")", r"\)")):
        world.integration_service.create(ADMIN, command)


def test_defaults_fill_optional_settings_and_optional_secrets_may_be_omitted(world):
    github = world.integration_service.create(
        ADMIN, SaveIntegration("github", "Code", {"repository": "acme/shop", "token": "t"})
    )
    hook = world.integration_service.create(
        ADMIN, SaveIntegration("webhook", "Hook", {"url": "https://in.test/x"})
    )

    assert github.settings["api_url"] == "https://api.github.com"
    assert hook.id not in world.vault.secrets


def test_an_update_keeps_stored_credentials_unless_new_ones_are_given(world):
    jira = world.integration_service.create(ADMIN, JIRA)
    renamed = SaveIntegration("jira", "Board", {**JIRA.settings, "api_token": ""}, enabled=False)

    updated = world.integration_service.update(ADMIN, jira.id, renamed)

    assert (updated.name, updated.enabled) == ("Board", False)
    assert world.vault.secrets[jira.id] == {"api_token": "jira-token"}

    rotated = SaveIntegration("jira", "Board", {**JIRA.settings, "api_token": "new"})
    world.integration_service.update(ADMIN, jira.id, rotated)
    assert world.vault.secrets[jira.id] == {"api_token": "new"}


def test_an_update_cannot_change_the_kind_or_replace_only_part_of_the_credentials(world):
    hook = world.integration_service.create(
        ADMIN, SaveIntegration("webhook", "Hook", {"url": "https://in.test/x"})
    )
    outlook = world.integration_service.create(
        ADMIN,
        SaveIntegration(
            "outlook",
            "Mail",
            {"tenant_id": "t", "client_id": "c", "client_secret": "s", "sender": "f@acme.test"},
        ),
    )

    with pytest.raises(ValidationError, match="kind"):
        world.integration_service.update(ADMIN, outlook.id, SLACK)
    # An optional secret alone is a complete set for a webhook.
    world.integration_service.update(
        ADMIN,
        hook.id,
        SaveIntegration("webhook", "Hook", {"url": "https://in.test/x", "secret": "s"}),
    )
    assert world.vault.secrets[hook.id] == {"secret": "s"}
    with pytest.raises(NotFoundError):
        world.integration_service.update(ADMIN, "int-missing", SLACK)


def test_an_integration_in_use_cannot_be_deleted(world):
    workflow = world.workflow_service.create(ADMIN, notify(world))
    slack = world.integration_service.all()[0]

    with pytest.raises(ConflictError, match="Ask for a decision"):
        world.integration_service.delete(ADMIN, slack.id)

    world.workflow_service.delete(ADMIN, workflow.id)
    world.integration_service.delete(ADMIN, slack.id)
    assert world.integration_service.all() == []
    assert slack.id not in world.vault.secrets


def test_testing_is_handed_to_the_worker_and_shows_as_in_progress(world):
    slack = world.integration_service.create(ADMIN, SLACK)
    workflow = world.workflow_service.create(
        ADMIN,
        SaveWorkflow("W", "stage.failed", {}, [Step(slack.id, "post_message", {})]),
    )

    world.integration_service.test(ADMIN, slack.id)
    world.workflow_service.test(ADMIN, workflow.id)

    assert world.tests.requested == [
        (TEST_INTEGRATION, slack.id, "root"),
        (TEST_WORKFLOW, workflow.id, "root"),
    ]
    assert world.integration_service.all()[0].last_status == "testing"
    assert world.connectors.calls == []


# --- workflows ------------------------------------------------------------------------------


def test_a_workflow_is_stored_with_defaults_for_the_parameters_left_empty(world):
    slack = world.integration_service.create(ADMIN, SLACK)
    command = SaveWorkflow(
        " Failures ",
        "stage.failed",
        {"environment": " prod ", "stage": ""},
        [Step(slack.id, "post_message", {})],
    )

    created = world.workflow_service.create(ADMIN, command)

    assert created.name == "Failures"
    assert created.conditions == {"environment": "prod"}
    assert created.steps[0].params == {"text": "{{title}} · {{type}}\n{{url}}"}
    assert world.workflow_service.all() == [created]
    assert "stage.failed" in world.workflow_service.triggers()


def test_a_workflow_can_be_changed_and_keeps_its_identity(world):
    created = world.workflow_service.create(ADMIN, notify(world))
    slack = world.integration_service.all()[0]
    changed = SaveWorkflow(
        "Renamed", "stage.failed", {}, [Step(slack.id, "post_message", {"text": "x"})], False
    )

    updated = world.workflow_service.update(ADMIN, created.id, changed)

    assert (updated.id, updated.created_by) == (created.id, "root")
    assert (updated.name, updated.trigger, updated.enabled) == ("Renamed", "stage.failed", False)
    with pytest.raises(NotFoundError):
        world.workflow_service.update(ADMIN, "wf-missing", changed)


def test_an_invalid_workflow_is_refused(world):
    jira = world.integration_service.create(ADMIN, JIRA)
    step = Step(jira.id, "create_issue", {})
    for command, message in [
        (SaveWorkflow(" ", "stage.failed", {}, [step]), "needs a name"),
        (SaveWorkflow("w", "full.moon", {}, [step]), "unknown trigger"),
        (SaveWorkflow("w", "stage.failed", {"colour": "red"}, [step]), "unknown condition"),
        (SaveWorkflow("w", "stage.failed", {}, []), "at least one step"),
        (SaveWorkflow("w", "stage.failed", {}, [Step("int-x", "a", {})]), "does not exist"),
        (SaveWorkflow("w", "stage.failed", {}, [Step(jira.id, "dance", {})]), "cannot 'dance'"),
        (
            SaveWorkflow("w", "stage.failed", {}, [Step(jira.id, "add_comment", {})]),
            "step 1: Issue key is required",
        ),
    ]:
        with pytest.raises(ValidationError, match=message):
            world.workflow_service.create(ADMIN, command)


# --- running --------------------------------------------------------------------------------


def event(event_id: str = "evt-1", **data) -> dict:
    return {"id": event_id, "useCaseId": "uc-7", "data": {"stage": "release", **data}}


def test_a_matching_event_runs_the_steps_with_values_from_the_event(world):
    world.workflow_service.create(ADMIN, notify(world))
    world.titles.titles["uc-7"] = "Add dark mode"

    [delivery] = world.runner.handle("approval.requested", event(environment="prod"))

    [call] = world.connectors.calls
    assert call["kind"] == "slack"
    assert call["secrets"] == {"webhook_url": "https://hooks.test/T/B/x"}
    assert call["params"]["text"] == (
        "Add dark mode waits at release: https://factory.test/#/usecases/uc-7"
    )
    assert delivery.ok
    assert delivery.use_case_id == "uc-7"
    assert world.workflow_service.deliveries() == [delivery]


def test_the_title_in_the_event_wins_over_the_stored_one_and_nested_values_are_ignored(world):
    world.workflow_service.create(ADMIN, notify(world))

    world.runner.handle("approval.requested", event(title="From the gate", extra={"a": 1}))

    assert world.connectors.calls[0]["params"]["text"].startswith("From the gate waits")


def test_an_event_runs_a_workflow_once_even_when_it_is_delivered_twice(world):
    world.workflow_service.create(ADMIN, notify(world))

    world.runner.handle("approval.requested", event())
    again = world.runner.handle("approval.requested", event())

    assert again == []
    assert len(world.connectors.calls) == 1


def test_events_without_a_matching_or_enabled_workflow_do_nothing(world):
    world.workflow_service.create(ADMIN, notify(world, conditions={"environment": "prod"}))
    world.workflow_service.create(ADMIN, notify(world, name="Off", enabled=False))

    assert world.runner.handle("stage.failed", event()) == []
    assert world.runner.handle("approval.requested", event(environment="dev")) == []
    assert world.connectors.calls == []


def test_a_refused_step_is_recorded_and_stops_the_steps_after_it(world):
    slack = world.integration_service.create(ADMIN, SLACK)
    jira = world.integration_service.create(ADMIN, JIRA)
    steps = [Step(jira.id, "create_issue", {}), Step(slack.id, "post_message", {})]
    world.workflow_service.create(ADMIN, SaveWorkflow("Both", "stage.failed", {}, steps))
    world.connectors.refuse.add(("jira", "create_issue"))

    [delivery] = world.runner.handle("stage.failed", event(summary="CI is red"))

    assert not delivery.ok
    assert [(s.integration, s.ok, s.detail) for s in delivery.steps] == [
        ("Ops board", False, "refused with HTTP 401")
    ]
    assert [c["kind"] for c in world.connectors.calls] == ["jira"]
    assert "CI is red" in world.connectors.calls[0]["params"]["description"]


def test_a_step_on_a_disabled_or_removed_integration_fails_the_delivery(world):
    created = world.workflow_service.create(ADMIN, notify(world))
    slack = world.integration_service.all()[0]
    world.integration_service.update(
        ADMIN, slack.id, SaveIntegration("slack", "Team channel", {}, enabled=False)
    )

    [delivery] = world.runner.handle("approval.requested", event())

    assert delivery.steps[0].detail == "the integration is missing or disabled"
    assert world.connectors.calls == []
    assert delivery.workflow_id == created.id


def test_a_webhook_step_carries_the_event_itself(world):
    hook = world.integration_service.create(
        ADMIN, SaveIntegration("webhook", "Hook", {"url": "https://in.test/x"})
    )
    world.workflow_service.create(
        ADMIN, SaveWorkflow("Out", "usecase.rejected", {}, [Step(hook.id, "post_event", {})])
    )

    world.runner.handle("usecase.rejected", {"id": "evt-2", "data": {}})

    assert world.connectors.calls[0]["params"] == {
        "note": "",
        "event": "usecase.rejected",
        "useCaseId": "",
        "url": "https://factory.test",
    }


def test_a_requested_integration_test_runs_its_first_action_and_records_the_outcome(world):
    jira = world.integration_service.create(ADMIN, JIRA)
    outlook = world.integration_service.create(
        ADMIN,
        SaveIntegration(
            "outlook",
            "Mail",
            {"tenant_id": "t", "client_id": "c", "client_secret": "s", "sender": "f@acme.test"},
        ),
    )
    world.connectors.refuse.add(("outlook", "send_mail"))

    world.runner.handle(TEST_INTEGRATION, {"id": "evt-a", "data": {"targetId": jira.id}})
    world.runner.handle(TEST_INTEGRATION, {"id": "evt-a", "data": {"targetId": jira.id}})
    world.runner.handle(TEST_INTEGRATION, {"id": "evt-b", "data": {"targetId": outlook.id}})
    world.runner.handle(TEST_INTEGRATION, {"id": "evt-c", "data": {"targetId": "int-gone"}})

    first, second = world.connectors.calls
    assert first["params"]["summary"] == "Test from the factory"
    assert second["params"]["to"] == "f@acme.test"
    assert world.integrations.items[jira.id].last_status == "ok: create_issue done"
    assert world.integrations.items[outlook.id].last_status == "failed: refused with HTTP 401"
    assert world.deliveries.items == []


def test_a_requested_workflow_test_runs_it_once_with_a_sample_event(world):
    created = world.workflow_service.create(ADMIN, notify(world, enabled=False))
    request = {"id": "evt-t", "data": {"targetId": created.id}}

    [delivery] = world.runner.handle(TEST_WORKFLOW, request)

    assert world.runner.handle(TEST_WORKFLOW, request) == []
    assert world.runner.handle(TEST_WORKFLOW, {"id": "evt-u", "data": {"targetId": "wf-x"}}) == []
    assert delivery.event_type == "approval.requested"
    assert world.connectors.calls[0]["params"]["text"] == (
        "Test from the factory waits at release: https://factory.test"
    )


def test_a_message_from_a_monitored_channel_becomes_a_ticket(world):
    jira = world.integration_service.create(ADMIN, JIRA)
    world.workflow_service.create(
        ADMIN,
        SaveWorkflow(
            "Tickets from chat",
            "message.received",
            {"channel": "slack"},
            [Step(jira.id, "create_issue", {})],
        ),
    )
    message = {
        "channel": "slack",
        "sender": "U1",
        "title": "Export fails",
        "text": "Export fails\nsince noon",
    }

    world.runner.handle("message.received", {"id": "evt-m", "data": message})
    world.runner.handle(
        "message.received", {"id": "evt-n", "data": {**message, "channel": "teams"}}
    )

    [call] = world.connectors.calls
    assert call["params"]["summary"] == "Export fails"
    assert call["params"]["description"].startswith("Export fails\nsince noon")


def test_a_call_transcript_becomes_a_ticket(world):
    jira = world.integration_service.create(ADMIN, JIRA)
    step = Step(
        jira.id, "create_issue", {"description": "{{participants}}: {{text}} {{recordingUrl}}"}
    )
    world.workflow_service.create(ADMIN, SaveWorkflow("Calls", "recording.received", {}, [step]))
    data = {
        "channel": "teams",
        "title": "Sync",
        "text": "Fix checkout",
        "participants": "ana, lead",
        "recordingUrl": "https://c.test/1",
    }

    [delivery] = world.runner.handle("recording.received", {"id": "evt-r", "data": data})

    assert delivery.ok
    assert world.connectors.calls[0]["params"] == {
        "summary": "Sync",
        "description": "ana, lead: Fix checkout https://c.test/1",
        "issue_type": "Task",
    }
