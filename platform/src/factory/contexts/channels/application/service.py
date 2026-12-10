"""Channel ingress: normalise, screen, publish. Channel adapters face the outside world, so
they hold publish-only access and never read factory state."""

from typing import Any

from factory.contexts.channels.domain.model import (
    PARSERS,
    ChannelMessage,
    alerts_from_alertmanager,
    recording_from,
)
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

    def _screened(self, text: str) -> str:
        text, blocked = self._screen.screen(text)
        if blocked:
            raise ValidationError("the message was rejected by the input guardrail")
        return text

    @staticmethod
    def _parse(channel: str, payload: dict[str, Any]) -> ChannelMessage:
        parser = PARSERS.get(channel)
        if parser is None:
            raise NotFoundError(f"unknown channel '{channel}'")
        return parser(payload)

    def observe(self, channel: str, payload: dict[str, Any]) -> str:
        """A message the factory only watches: it starts no work by itself. Workflows decide
        what happens to it, for example a ticket in another system."""
        message = self._parse(channel, payload)
        event = Event(
            type="message.received",
            source=SOURCE,
            tenant_id=self._tenant_id,
            data={
                "channel": message.channel,
                "sender": message.sender,
                "title": message.title,
                "text": self._screened(message.text),
                "thread": message.thread,
            },
        )
        self._events.publish(event)
        return event.id

    def recording(self, channel: str, payload: dict[str, Any]) -> str:
        """The transcript of a call or meeting, watched the same way as a message."""
        if channel not in PARSERS:
            raise NotFoundError(f"unknown channel '{channel}'")
        recording = recording_from(channel, payload)
        event = Event(
            type="recording.received",
            source=SOURCE,
            tenant_id=self._tenant_id,
            data={
                "channel": recording.channel,
                "sender": recording.organizer,
                "title": recording.title,
                "text": self._screened(recording.transcript),
                "participants": ", ".join(recording.participants),
                "recordingUrl": recording.url,
                "truncated": recording.truncated,
            },
        )
        self._events.publish(event)
        return event.id

    def ingest(self, channel: str, payload: dict[str, Any]) -> str:
        message = self._parse(channel, payload)
        text = self._screened(message.text)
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
