"""Business channels (chat, mail, webhooks) normalised into one message shape."""

from dataclasses import dataclass
from typing import Any

from factory.contexts.shared.domain.errors import ValidationError


@dataclass(frozen=True)
class ChannelMessage:
    channel: str
    sender: str
    text: str
    thread: str = ""

    @property
    def title(self) -> str:
        first = next((line.strip() for line in self.text.splitlines() if line.strip()), "")
        return first[:120]


def _require(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"the payload has no {what}")
    return value.strip()


def from_slack(payload: dict[str, Any]) -> ChannelMessage:
    event = payload.get("event") or {}
    return ChannelMessage(
        "slack",
        _require(event.get("user"), "user"),
        _require(event.get("text"), "text"),
        str(event.get("thread_ts") or event.get("ts") or ""),
    )


def from_teams(payload: dict[str, Any]) -> ChannelMessage:
    sender = (payload.get("from") or {}).get("name") or (payload.get("from") or {}).get("id")
    return ChannelMessage(
        "teams",
        _require(sender, "sender"),
        _require(payload.get("text"), "text"),
        str((payload.get("conversation") or {}).get("id") or ""),
    )


def from_email(payload: dict[str, Any]) -> ChannelMessage:
    """SES inbound (via SNS) or any `{from, subject, text}` JSON."""
    mail = payload.get("mail") or {}
    headers = mail.get("commonHeaders") or {}
    sender = payload.get("from") or (headers.get("from") or [None])[0]
    subject = payload.get("subject") or headers.get("subject") or ""
    body = payload.get("text") or payload.get("content") or ""
    return ChannelMessage(
        "email",
        _require(sender, "sender"),
        _require(f"{subject}\n\n{body}".strip(), "text"),
        str(mail.get("messageId") or ""),
    )


def from_whatsapp(payload: dict[str, Any]) -> ChannelMessage:
    try:
        message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    except (KeyError, IndexError, TypeError) as error:
        raise ValidationError("the payload has no message") from error
    return ChannelMessage(
        "whatsapp",
        _require(message.get("from"), "sender"),
        _require((message.get("text") or {}).get("body"), "text"),
        str(message.get("id") or ""),
    )


def from_webhook(payload: dict[str, Any]) -> ChannelMessage:
    return ChannelMessage(
        "webhook",
        _require(payload.get("sender") or payload.get("requester"), "sender"),
        _require(
            "\n\n".join(
                p
                for p in (payload.get("title"), payload.get("text") or payload.get("description"))
                if p
            ),
            "text",
        ),
    )


PARSERS = {
    "slack": from_slack,
    "teams": from_teams,
    "email": from_email,
    "whatsapp": from_whatsapp,
    "webhook": from_webhook,
}


TRANSCRIPT_LIMIT = 30_000


@dataclass(frozen=True)
class Recording:
    """A call or meeting, as its transcript. The audio itself never reaches the factory."""

    channel: str
    title: str
    transcript: str
    organizer: str = ""
    participants: tuple[str, ...] = ()
    url: str = ""
    truncated: bool = False


def recording_from(channel: str, payload: dict[str, Any]) -> Recording:
    """One shape for every source: what a Teams transcript subscription, a Slack huddle
    summary or any recorder posts once the call has been transcribed."""
    transcript = _require(payload.get("transcript") or payload.get("text"), "transcript")
    people = payload.get("participants")
    return Recording(
        channel=channel,
        title=str(payload.get("title") or payload.get("subject") or "Call recording")[:120],
        transcript=transcript[:TRANSCRIPT_LIMIT],
        organizer=str(payload.get("organizer") or payload.get("sender") or ""),
        participants=tuple(str(p) for p in people) if isinstance(people, list) else (),
        url=str(payload.get("recordingUrl") or payload.get("url") or ""),
        truncated=len(transcript) > TRANSCRIPT_LIMIT,
    )


@dataclass(frozen=True)
class Alert:
    """One firing alert from Alertmanager."""

    name: str
    severity: str
    summary: str
    environment: str
    project: str
    resource: str


def alerts_from_alertmanager(payload: dict[str, Any]) -> list[Alert]:
    alerts = []
    for item in payload.get("alerts") or []:
        if item.get("status") != "firing":
            continue
        labels, annotations = item.get("labels") or {}, item.get("annotations") or {}
        alerts.append(
            Alert(
                name=str(labels.get("alertname", "alert")),
                severity=str(labels.get("severity", "medium")),
                summary=str(
                    annotations.get("summary")
                    or annotations.get("description")
                    or labels.get("alertname", "")
                ),
                environment=str(labels.get("environment") or labels.get("namespace") or ""),
                project=str(labels.get("project") or ""),
                resource=str(
                    labels.get("pod") or labels.get("service") or labels.get("instance") or ""
                ),
            )
        )
    return alerts
