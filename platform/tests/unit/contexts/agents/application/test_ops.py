import pytest

from factory.contexts.agents.application.ops import DEDUPE_SECONDS, OpsTriageAgent, Signal
from factory.contexts.agents.domain.model import DeploymentRecord
from factory.contexts.shared.domain.errors import NotFoundError
from tests.support.agents import FakeProjects, InMemoryFindings, InMemoryLedger
from tests.support.builders import DIGEST, TENANT, make_project, make_reasoner
from tests.support.shared import (
    T0,
    FakeClock,
    FakeMetrics,
    InMemoryIdempotency,
    RecordingEvents,
)

ACTIONABLE = {
    "severity": "high",
    "category": "availability",
    "actionable": True,
    "title": "Checkout returns 5xx",
    "summary": "Error rate is above 5% since the last release.",
}
DEPLOYED = DeploymentRecord("shop", "prod", DIGEST, "uc-41", "abc123", T0)


def make_signal(**overrides):
    arguments = {
        "source": "alertmanager",
        "title": "HighErrorRate",
        "description": "5xx above 5%",
        "tenant_id": TENANT,
        "project": "shop",
        "environment": "prod",
        "severity": "high",
        "resource": "shop-api-1",
    }
    return Signal(**(arguments | overrides))


class World:
    def __init__(self, *replies, deployed=()):
        self.findings = InMemoryFindings()
        self.events = RecordingEvents()
        self.idempotency = InMemoryIdempotency()
        self.clock = FakeClock()
        self.metrics = FakeMetrics()
        self.reasoner, self.llm = make_reasoner(*replies, metrics=self.metrics)
        self.agent = OpsTriageAgent(
            self.reasoner,
            InMemoryLedger(*deployed),
            self.findings,
            FakeProjects(make_project()),
            self.events,
            self.idempotency,
            self.clock,
        )


def test_an_actionable_signal_becomes_a_finding_and_a_new_use_case():
    world = World(ACTIONABLE, deployed=[DEPLOYED])

    finding = world.agent.triage(make_signal())

    assert world.findings.findings == [finding]
    assert finding.id.startswith("fnd-")
    assert (finding.tenant_id, finding.source, finding.project, finding.environment) == (
        TENANT,
        "alertmanager",
        "shop",
        "prod",
    )
    assert (finding.severity, finding.category, finding.actionable) == (
        "high",
        "availability",
        True,
    )
    assert finding.title == "Checkout returns 5xx"
    assert finding.at == world.clock.now()
    assert (finding.correlated_use_case, finding.correlated_digest) == ("uc-41", DIGEST)
    assert finding.use_case_id.startswith("uc-")

    (event,) = world.events.events
    assert (event.type, event.source, event.tenant_id) == (
        "finding.detected",
        "factory.ops",
        TENANT,
    )
    assert event.use_case_id == finding.use_case_id
    assert event.correlation_id == finding.id
    assert event.data == {
        "title": "[high] Checkout returns 5xx",
        "description": (
            "Error rate is above 5% since the last release.\n\n"
            "Signal source: alertmanager · environment: prod · resource: shop-api-1\n\n"
            f"Running deployment: `{DIGEST}` from use case `uc-41` (commit `abc123`)."
        ),
        "source": "ops",
        "requester": "ops-triage",
        "project": "shop",
        "environments": ["dev", "prod"],
        "findingId": finding.id,
    }


def test_the_signal_is_classified_by_the_small_model_as_untrusted_text():
    world = World(ACTIONABLE)

    finding = world.agent.triage(make_signal())

    (call,) = world.llm.calls
    assert call["tier"] == "small"
    assert call["prompt"] == (
        "Source: alertmanager\nEnvironment: prod\nSignal:\n"
        "<untrusted>\nHighErrorRate\n5xx above 5%\n</untrusted>"
    )
    assert world.metrics.token_records[0][:2] == (finding.id, "ops")


def test_without_a_known_deployment_there_is_nothing_to_correlate():
    world = World(ACTIONABLE, deployed=[DeploymentRecord("shop", "dev", DIGEST, "uc-1", "c", T0)])

    finding = world.agent.triage(make_signal())

    assert finding.correlated_use_case is None
    assert finding.correlated_digest is None
    assert world.events.events[0].data["description"].endswith("resource: shop-api-1")


def test_a_signal_that_needs_no_action_is_recorded_but_starts_nothing():
    world = World({"severity": "low", "actionable": False})

    finding = world.agent.triage(make_signal())

    assert world.findings.findings == [finding]
    assert not finding.actionable
    assert finding.use_case_id is None
    assert (finding.category, finding.title, finding.summary) == (
        "other",
        "HighErrorRate",
        "5xx above 5%",
    )
    assert world.events.events == []


def test_a_repeated_signal_is_deduplicated():
    world = World(ACTIONABLE, ACTIONABLE)
    world.agent.triage(make_signal())

    assert world.agent.triage(make_signal(description="again, with other words")) is None

    assert len(world.findings.findings) == 1
    assert len(world.events.events) == 1
    assert len(world.llm.calls) == 1
    assert list(world.idempotency.claims.values()) == [DEDUPE_SECONDS]


@pytest.mark.parametrize(
    "change",
    [
        {"source": "cloudwatch"},
        {"project": "billing"},
        {"environment": "dev"},
        {"title": "HighLatency"},
        {"resource": "shop-api-2"},
    ],
)
def test_signals_differing_in_identity_are_not_duplicates(change):
    world = World(ACTIONABLE, ACTIONABLE)
    world.agent = OpsTriageAgent(
        world.reasoner,
        InMemoryLedger(),
        world.findings,
        FakeProjects(make_project(), make_project("billing")),
        world.events,
        world.idempotency,
        world.clock,
    )
    world.agent.triage(make_signal())

    assert world.agent.triage(make_signal(**change)) is not None
    assert len(world.findings.findings) == 2


def test_an_unknown_severity_from_the_model_becomes_medium():
    world = World(ACTIONABLE | {"severity": "catastrophic"})

    finding = world.agent.triage(make_signal())

    assert finding.severity == "medium"
    assert world.events.events[0].data["title"].startswith("[medium] ")


def test_long_titles_are_capped():
    world = World(ACTIONABLE | {"title": "t" * 400})

    assert len(world.agent.triage(make_signal()).title) == 160


def test_an_unknown_project_is_an_error():
    world = World(ACTIONABLE)

    with pytest.raises(NotFoundError):
        world.agent.triage(make_signal(project="nope"))

    assert world.findings.findings == []
    assert world.idempotency.claims == {}


def test_a_signal_whose_triage_failed_is_triaged_when_it_comes_again():
    world = World(RuntimeError("model endpoint unreachable"), ACTIONABLE)
    with pytest.raises(RuntimeError):
        world.agent.triage(make_signal())

    finding = world.agent.triage(make_signal())

    assert finding is not None
    assert world.findings.findings == [finding]
    assert len(world.events.events) == 1


@pytest.mark.parametrize(
    ("source", "severity", "expected_severity", "category", "actionable"),
    [
        ("alertmanager", "CRITICAL", "critical", "availability", True),
        ("cloudwatch", "high", "high", "availability", True),
        ("cloudwatch", "medium", "medium", "availability", False),
        ("alertmanager", "low", "low", "availability", False),
        ("alertmanager", "", "medium", "availability", False),
        ("alertmanager", "page-me", "medium", "availability", False),
        ("guardduty", "medium", "medium", "security", True),
        ("inspector", "low", "low", "security", False),
        ("securityhub", "", "medium", "security", True),
        ("config", "high", "high", "security", True),
    ],
)
def test_without_a_usable_model_reply_severity_and_source_decide(
    source, severity, expected_severity, category, actionable
):
    world = World("the model is down")

    finding = world.agent.triage(make_signal(source=source, severity=severity))

    assert (finding.severity, finding.category, finding.actionable) == (
        expected_severity,
        category,
        actionable,
    )
    assert finding.title == "HighErrorRate"
    assert finding.summary == "5xx above 5%"
    assert len(world.events.events) == int(actionable)


def test_the_fallback_summary_of_a_bare_signal_is_its_title():
    world = World("the model is down")

    assert world.agent.triage(make_signal(description="")).summary == "HighErrorRate"
