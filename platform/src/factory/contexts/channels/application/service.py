"""Channel ingress: normalise, screen, publish. Channel adapters face the outside world, so
they hold publish-only access and never read factory state."""

from typing import Any

from factory.contexts.channels.domain.model import PARSERS, alerts_from_alertmanager
from factory.contexts.channels.domain.ports import InputScreen
from factory.contexts.shared.application.ports import EventPublisher
from factory.contexts.shared.domain.errors import NotFoundError, ValidationError
from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.domain.ids import new_id

SOURCE = "factory.channels"


class ChannelService:
    def __init__(
        self,
        events: EventPublisher,
        screen: InputScreen,
        tenant_id: str,
        default_project: str,
        environments: list[str],
    ) -> None:
        self._events, self._screen = events, screen
        self._tenant_id, self._default_project, self._environments = (
            tenant_id,
            default_project,
            environments,
        )

    def ingest(self, channel: str, payload: dict[str, Any]) -> str:
        parser = PARSERS.get(channel)
        if parser is None:
            raise NotFoundError(f"unknown channel '{channel}'")
        message = parser(payload)
        text, blocked = self._screen.screen(message.text)
        if blocked:
            raise ValidationError("the message was rejected by the input guardrail")
        use_case_id = new_id("uc")
        self._events.publish(
            Event(
                type="usecase.requested",
                source=SOURCE,
                tenant_id=self._tenant_id,
                use_case_id=use_case_id,
                data={
                    "title": message.title,
                    "description": text,
                    "source": message.channel,
                    "requester": message.sender,
                    "project": str(payload.get("project") or self._default_project),
                    "environments": self._environments,
                    "thread": message.thread,
                },
            )
        )
        return use_case_id

    def alerts(self, payload: dict[str, Any]) -> int:
        alerts = alerts_from_alertmanager(payload)
        for alert in alerts:
            self._events.publish(
                Event(
                    type="alert.fired",
                    source=SOURCE,
                    tenant_id=self._tenant_id,
                    data={
                        "source": "alertmanager",
                        "title": alert.name,
                        "description": alert.summary,
                        "severity": alert.severity,
                        "project": alert.project or self._default_project,
                        "environment": alert.environment,
                        "resource": alert.resource,
                    },
                )
            )
        return len(alerts)
