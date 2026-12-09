from factory.contexts.shared.domain.events import SCHEMA_VERSION, Event
from tests.support.shared import T0


def test_detail_carries_the_envelope_fields():
    event = Event(
        "usecase.requested", "factory.test", "acme", {"k": "v"}, "uc-1", "corr-1", time=T0
    )

    assert event.to_detail() == {
        "id": event.id,
        "schemaVersion": SCHEMA_VERSION,
        "time": T0.isoformat(),
        "tenantId": "acme",
        "useCaseId": "uc-1",
        "correlationId": "corr-1",
        "data": {"k": "v"},
    }


def test_correlation_defaults_to_the_use_case():
    event = Event("stage.succeeded", "factory.test", "acme", {}, use_case_id="uc-7")

    assert event.to_detail()["correlationId"] == "uc-7"


def test_correlation_falls_back_to_the_event_id_without_a_use_case():
    event = Event("alert.fired", "factory.test", "acme", {})

    assert event.id.startswith("evt-")
    assert event.to_detail()["correlationId"] == event.id
    assert event.to_detail()["useCaseId"] is None


def test_each_event_gets_its_own_id():
    assert Event("a", "s", "t", {}).id != Event("a", "s", "t", {}).id
