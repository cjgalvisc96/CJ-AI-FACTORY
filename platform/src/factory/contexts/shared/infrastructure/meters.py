"""The factory's own measurements, as OpenTelemetry instruments.

Recording is a no-op until a process configures a meter provider (`core.telemetry`), and
when the OpenTelemetry API is not installed at all. No instrument carries a use case id:
those are unbounded, and per-request figures are served from the metrics database."""

from typing import Any

try:
    from opentelemetry import metrics
except ImportError:  # the observability extras are optional
    metrics = None

_meter = metrics.get_meter("factory") if metrics else None


def _instrument(kind: str, name: str, unit: str, description: str) -> Any:
    return getattr(_meter, kind)(name, unit=unit, description=description) if _meter else None


_TOKENS = _instrument("create_counter", "factory.llm.tokens", "{token}", "Model tokens used")
_COST = _instrument(
    "create_counter", "factory.llm.cost", "{currency}", "Model spend, in the price list's currency"
)
_CALLS = _instrument("create_counter", "factory.llm.calls", "{call}", "Model calls made")
_STAGE = _instrument("create_histogram", "factory.stage.duration", "s", "How long a stage run took")
_EVENTS = _instrument("create_counter", "factory.events", "{event}", "Factory events published")


def tokens(stage: str, model: str, tokens_in: int, tokens_out: int, cost: float | None) -> None:
    if _meter is None:
        return
    labels = {"stage": stage, "model": model}
    _TOKENS.add(tokens_in, labels | {"direction": "input"})
    _TOKENS.add(tokens_out, labels | {"direction": "output"})
    _CALLS.add(1, labels)
    if cost is not None:
        _COST.add(cost, labels)


def stage(stage: str, outcome: str, seconds: float) -> None:
    if _meter is not None:
        _STAGE.record(seconds, {"stage": stage, "outcome": outcome})


def event(event_type: str) -> None:
    if _meter is not None:
        _EVENTS.add(1, {"type": event_type})
