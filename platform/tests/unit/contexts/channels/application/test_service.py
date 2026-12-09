import pytest

from factory.contexts.channels.application.service import ChannelService
from factory.contexts.shared.domain.errors import NotFoundError, ValidationError
from tests.support.channels import FakeScreen
from tests.support.shared import RecordingEvents


@pytest.fixture
def events():
    return RecordingEvents()


def make_service(events, blocked=()):
    screen = FakeScreen(blocked, redact={"ana@x.test": "[EMAIL]"})
    return ChannelService(events, screen, "acme", "shop", ["dev", "prod"])


class TestIngest:
    def test_publishes_a_screened_request(self, events):
        payload = {
            "event": {"user": "U1", "text": "Fix export\nReported by ana@x.test", "ts": "9.1"}
        }

        use_case_id = make_service(events).ingest("slack", payload)

        (event,) = events.events
        assert use_case_id.startswith("uc-")
        assert (event.type, event.source, event.tenant_id, event.use_case_id) == (
            "usecase.requested",
            "factory.channels",
            "acme",
            use_case_id,
        )
        assert event.data == {
            "title": "Fix export",
            "description": "Fix export\nReported by [EMAIL]",
            "source": "slack",
            "requester": "U1",
            "project": "shop",
            "environments": ["dev", "prod"],
            "thread": "9.1",
        }

    def test_a_payload_can_name_its_project(self, events):
        make_service(events).ingest("webhook", {"sender": "crm", "text": "x", "project": "billing"})

        assert events.events[0].data["project"] == "billing"

    def test_unknown_channel(self, events):
        with pytest.raises(NotFoundError, match="unknown channel 'fax'"):
            make_service(events).ingest("fax", {})

        assert events.events == []

    def test_blocked_text_is_rejected_and_not_published(self, events):
        with pytest.raises(ValidationError, match="input guardrail"):
            make_service(events, blocked=("bad",)).ingest(
                "webhook", {"sender": "crm", "text": "bad"}
            )

        assert events.events == []

    def test_a_malformed_payload_is_rejected(self, events):
        with pytest.raises(ValidationError):
            make_service(events).ingest("slack", {"event": {}})

        assert events.events == []


class TestAlerts:
    def test_publishes_one_event_per_firing_alert(self, events):
        payload = {
            "alerts": [
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "HighErrorRate",
                        "severity": "high",
                        "environment": "prod",
                        "project": "billing",
                        "pod": "api-1",
                    },
                    "annotations": {"summary": "5xx above 5%"},
                },
                {"status": "firing", "labels": {"alertname": "DiskFull"}},
                {"status": "resolved", "labels": {"alertname": "Gone"}},
            ]
        }

        assert make_service(events).alerts(payload) == 2

        first, second = events.events
        assert (first.type, first.source, first.tenant_id, first.use_case_id) == (
            "alert.fired",
            "factory.channels",
            "acme",
            None,
        )
        assert first.data == {
            "source": "alertmanager",
            "title": "HighErrorRate",
            "description": "5xx above 5%",
            "severity": "high",
            "project": "billing",
            "environment": "prod",
            "resource": "api-1",
        }
        assert second.data["project"] == "shop"

    def test_nothing_firing_publishes_nothing(self, events):
        assert make_service(events).alerts({"alerts": []}) == 0
        assert events.events == []
