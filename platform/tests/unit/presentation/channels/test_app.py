import pytest
from fastapi.testclient import TestClient

from factory.contexts.channels.application.service import ChannelService
from factory.presentation.channels.app import create_app
from tests.support.channels import FakeScreen
from tests.support.shared import RecordingEvents

SECRET = {"X-Factory-Secret": "s3cret"}
SLACK = {"event": {"user": "U1", "text": "Fix the export", "ts": "1.5"}}
ALERTS = {
    "alerts": [
        {"status": "firing", "labels": {"alertname": "HighErrorRate", "severity": "high"}},
        {"status": "resolved", "labels": {"alertname": "Gone"}},
    ]
}


@pytest.fixture
def events():
    return RecordingEvents()


def make_client(events, shared_secret="s3cret"):
    service = ChannelService(
        events, FakeScreen(blocked=("forbidden words",)), "acme", "shop", ["dev"]
    )
    return TestClient(create_app(service, shared_secret))


@pytest.fixture
def client(events):
    return make_client(events)


def test_health_needs_no_secret(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_the_ingress_does_not_publish_api_docs(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


class TestSharedSecret:
    @pytest.mark.parametrize("path", ["/channels/slack", "/channels/alertmanager"])
    @pytest.mark.parametrize(
        "headers", [{}, {"X-Factory-Secret": "guess"}, {"X-Factory-Secret": ""}]
    )
    def test_requests_without_the_right_secret_are_forbidden(self, client, events, path, headers):
        response = client.post(path, json=SLACK | ALERTS, headers=headers)

        assert response.status_code == 403
        assert response.json() == {
            "error": "ForbiddenError",
            "message": "missing or wrong channel secret",
        }
        assert events.events == []

    @pytest.mark.parametrize("headers", [{}, {"X-Factory-Secret": ""}, SECRET])
    def test_an_unconfigured_secret_locks_the_ingress_instead_of_opening_it(self, events, headers):
        client = make_client(events, shared_secret="")

        assert client.post("/channels/slack", json=SLACK, headers=headers).status_code == 403
        assert events.events == []


class TestIngest:
    def test_a_message_is_accepted_and_published(self, client, events):
        response = client.post("/channels/slack", json=SLACK, headers=SECRET)

        assert response.status_code == 202
        (event,) = events.events
        assert response.json() == {"id": event.use_case_id}
        assert event.type == "usecase.requested"
        assert (event.data["source"], event.data["requester"], event.data["title"]) == (
            "slack",
            "U1",
            "Fix the export",
        )

    def test_slack_url_verification_echoes_the_challenge_without_publishing(self, client, events):
        payload = {"type": "url_verification", "challenge": "abc123"}

        response = client.post("/channels/slack", json=payload, headers=SECRET)

        assert (response.status_code, response.json()) == (202, {"challenge": "abc123"})
        assert events.events == []

    def test_url_verification_is_a_slack_thing_only(self, client):
        payload = {"type": "url_verification", "challenge": "abc123"}

        assert client.post("/channels/teams", json=payload, headers=SECRET).status_code == 422

    def test_an_unknown_channel_is_not_found(self, client):
        response = client.post("/channels/fax", json={}, headers=SECRET)

        assert response.status_code == 404
        assert response.json()["error"] == "NotFoundError"

    def test_a_malformed_payload_is_unprocessable(self, client, events):
        response = client.post("/channels/slack", json={"event": {}}, headers=SECRET)

        assert response.status_code == 422
        assert response.json() == {"error": "ValidationError", "message": "the payload has no user"}
        assert events.events == []

    def test_a_message_blocked_by_the_guardrail_is_unprocessable(self, client, events):
        payload = {"sender": "crm", "text": "some forbidden words"}

        response = client.post("/channels/webhook", json=payload, headers=SECRET)

        assert response.status_code == 422
        assert "guardrail" in response.json()["message"]
        assert events.events == []


class TestAlertmanager:
    def test_firing_alerts_are_published(self, client, events):
        response = client.post("/channels/alertmanager", json=ALERTS, headers=SECRET)

        assert (response.status_code, response.json()) == (200, {"accepted": 1})
        (event,) = events.events
        assert (event.type, event.data["title"], event.data["severity"]) == (
            "alert.fired",
            "HighErrorRate",
            "high",
        )

    def test_a_payload_without_alerts_is_accepted_as_empty(self, client, events):
        response = client.post("/channels/alertmanager", json={}, headers=SECRET)

        assert response.json() == {"accepted": 0}
        assert events.events == []

    def test_the_secret_is_accepted_as_a_bearer_token(self, client, events):
        headers = {"Authorization": "Bearer s3cret"}

        response = client.post("/channels/alertmanager", json=ALERTS, headers=headers)

        assert (response.status_code, response.json()) == (200, {"accepted": 1})

    @pytest.mark.parametrize("value", ["Bearer wrong", "Basic s3cret", "s3cret"])
    def test_a_wrong_or_malformed_authorization_header_is_refused(self, client, events, value):
        response = client.post(
            "/channels/alertmanager", json=ALERTS, headers={"Authorization": value}
        )

        assert response.status_code == 403
        assert events.events == []


class TestMonitoring:
    def test_a_watched_message_is_accepted_and_published(self, client, events):
        response = client.post("/channels/slack/messages", json=SLACK, headers=SECRET)

        (event,) = events.events
        assert (response.status_code, response.json()) == (202, {"id": event.id})
        assert (event.type, event.data["text"]) == ("message.received", "Fix the export")

    def test_a_call_recording_is_accepted_and_published(self, client, events):
        body = {"title": "Sync", "transcript": "Ship the fix on Friday"}

        response = client.post("/channels/teams/recordings", json=body, headers=SECRET)

        (event,) = events.events
        assert (response.status_code, response.json()) == (202, {"id": event.id})
        assert (event.type, event.data["title"]) == ("recording.received", "Sync")

    def test_the_slack_handshake_works_on_the_monitoring_address(self, client, events):
        body = {"type": "url_verification", "challenge": "abc"}

        response = client.post("/channels/slack/messages", json=body, headers=SECRET)

        assert response.json() == {"challenge": "abc"}
        assert events.events == []

    @pytest.mark.parametrize("path", ["/channels/slack/messages", "/channels/teams/recordings"])
    def test_monitoring_needs_the_secret_and_passes_the_guardrail(self, client, events, path):
        blocked = {
            "event": {"user": "U", "text": "forbidden words"},
            "transcript": "forbidden words",
        }

        assert client.post(path, json=SLACK).status_code == 403
        assert client.post(path, json=blocked, headers=SECRET).status_code == 422
        assert events.events == []
