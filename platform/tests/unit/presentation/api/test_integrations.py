from factory.contexts.integrations.application.service import TEST_INTEGRATION, TEST_WORKFLOW
from tests.unit.presentation.api.conftest import ADMIN, ANA, GUEST

SLACK = {"kind": "slack", "name": "Team channel", "settings": {"webhook_url": "https://h.test/x"}}


def make_workflow(client, **overrides):
    slack = client.post("/api/v1/integrations", json=SLACK, headers=ADMIN).json()
    body = {
        "name": "Ask for a decision",
        "trigger": "approval.requested",
        "conditions": {"environment": "prod"},
        "steps": [{"integrationId": slack["id"], "action": "post_message", "params": {}}],
    }
    return slack, client.post("/api/v1/workflows", json={**body, **overrides}, headers=ADMIN)


def test_the_catalog_describes_each_kind_and_where_its_messages_come_in(client):
    catalog = {k["key"]: k for k in client.get("/api/v1/integrations/catalog", headers=ANA).json()}

    assert catalog["slack"]["inboundUrl"] == "https://channels.test/channels/slack"
    assert catalog["slack"]["monitorUrl"] == "https://channels.test/channels/slack/messages"
    assert catalog["slack"]["recordingsUrl"] == "https://channels.test/channels/slack/recordings"
    assert (catalog["jira"]["monitorUrl"], catalog["jira"]["recordingsUrl"]) == ("", "")
    assert catalog["jira"]["inboundUrl"] == ""
    assert catalog["jira"]["actions"][0]["key"] == "create_issue"
    secret = {f["key"]: f["secret"] for f in catalog["jira"]["settings"]}
    assert secret == {"base_url": False, "email": False, "api_token": True, "project_key": False}


def test_an_administrator_connects_a_system_and_its_credentials_are_never_returned(client, world):
    created = client.post("/api/v1/integrations", json=SLACK, headers=ADMIN)

    assert created.status_code == 201
    body = created.json()
    assert body["settings"] == {}
    assert body["createdBy"] == "root"
    assert body["lastCheckedAt"] is None
    [listed] = client.get("/api/v1/integrations", headers=GUEST).json()
    assert listed == body
    assert "h.test" not in created.text + str(listed)
    assert world.integrations.vault.secrets[body["id"]] == {"webhook_url": "https://h.test/x"}


def test_integrations_are_changed_tested_and_removed_by_administrators_only(client, world):
    slack = client.post("/api/v1/integrations", json=SLACK, headers=ADMIN).json()
    path = f"/api/v1/integrations/{slack['id']}"

    assert client.post("/api/v1/integrations", json=SLACK, headers=ANA).status_code == 403
    assert client.put(path, json=SLACK, headers=ANA).status_code == 403
    assert client.delete(path, headers=ANA).status_code == 403
    assert client.post(f"{path}/test", headers=ANA).status_code == 403

    renamed = client.put(path, json={**SLACK, "name": "Ops", "settings": {}}, headers=ADMIN)
    assert renamed.json()["name"] == "Ops"

    tested = client.post(f"{path}/test", headers=ADMIN)
    assert (tested.status_code, tested.json()) == (202, {"status": "testing"})
    assert world.integrations.tests.requested == [(TEST_INTEGRATION, slack["id"], "root")]
    assert client.get("/api/v1/integrations", headers=ANA).json()[0]["lastStatus"] == "testing"

    assert client.delete(path, headers=ADMIN).status_code == 204
    assert client.get("/api/v1/integrations", headers=ANA).json() == []
    assert client.delete(path, headers=ADMIN).status_code == 404


def test_a_bad_integration_is_explained(client):
    refused = client.post(
        "/api/v1/integrations", json={"kind": "slack", "name": "x"}, headers=ADMIN
    )

    assert refused.status_code == 422
    assert "Incoming webhook URL" in refused.json()["message"]


def test_a_workflow_is_built_over_an_integration(client):
    slack, created = make_workflow(client)

    assert created.status_code == 201
    workflow = created.json()
    assert workflow["steps"] == [
        {
            "integrationId": slack["id"],
            "action": "post_message",
            "params": {"text": "{{title}} · {{type}}\n{{url}}"},
        }
    ]
    assert workflow["conditions"] == {"environment": "prod"}
    assert client.get("/api/v1/workflows", headers=GUEST).json() == [workflow]
    in_use = client.delete(f"/api/v1/integrations/{slack['id']}", headers=ADMIN)
    assert in_use.status_code == 409


def test_workflows_are_changed_tested_and_removed_by_administrators_only(client, world):
    _, created = make_workflow(client)
    workflow = created.json()
    path = f"/api/v1/workflows/{workflow['id']}"
    change = {**workflow, "name": "Renamed", "enabled": False}

    assert client.put(path, json=change, headers=ANA).status_code == 403
    assert client.delete(path, headers=ANA).status_code == 403
    assert client.post(f"{path}/test", headers=ANA).status_code == 403

    updated = client.put(path, json=change, headers=ADMIN).json()
    assert (updated["name"], updated["enabled"]) == ("Renamed", False)
    assert client.post(f"{path}/test", headers=ADMIN).status_code == 202
    assert world.integrations.tests.requested == [(TEST_WORKFLOW, workflow["id"], "root")]
    assert client.delete(path, headers=ADMIN).status_code == 204
    assert client.get("/api/v1/workflows", headers=ANA).json() == []


def test_a_workflow_without_steps_or_with_an_unknown_trigger_is_refused(client):
    _, no_steps = make_workflow(client, steps=[])
    _, no_trigger = make_workflow(client, trigger="full.moon")

    assert (no_steps.status_code, no_trigger.status_code) == (422, 422)


def test_triggers_and_deliveries_are_listed(client, world):
    _, created = make_workflow(client, conditions={})
    world.integrations.runner.handle(
        "approval.requested", {"id": "evt-1", "useCaseId": "uc-1", "data": {"title": "Add export"}}
    )

    triggers = client.get("/api/v1/workflows/triggers", headers=ANA).json()
    [delivery] = client.get("/api/v1/workflows/deliveries", headers=ANA).json()

    assert {"key": "stage.failed", "label": "A stage failed"} in triggers["triggers"]
    assert triggers["conditions"] == ["stage", "environment", "channel"]
    assert delivery["workflowId"] == created.json()["id"]
    assert (delivery["ok"], delivery["eventType"], delivery["useCaseId"]) == (
        True,
        "approval.requested",
        "uc-1",
    )
    assert delivery["steps"] == [
        {
            "integration": "Team channel",
            "action": "post_message",
            "ok": True,
            "detail": "post_message done",
        }
    ]
