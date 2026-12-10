"""Connections to the systems around the factory, and the workflows that use them.

An integration is one configured connection (a Slack webhook, a Jira project). A workflow says:
when this factory event happens, run these actions on these integrations.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    secret: bool = False
    required: bool = True
    hint: str = ""
    default: str = ""


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    fields: tuple[Field, ...]


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    description: str
    settings: tuple[Field, ...]
    actions: tuple[Action, ...]
    # Name of the channel adapter that receives from this system: its messages as new
    # requests, its messages to monitor, and the transcripts of its calls.
    inbound: str = ""


_TEXT = Field("text", "Message", default="{{title}} · {{type}}\n{{url}}")
_BODY = "{{summary}}\n\nRequest {{useCaseId}} · {{url}}"

CATALOG: dict[str, Kind] = {
    kind.key: kind
    for kind in (
        Kind(
            "slack",
            "Slack",
            "Post to a channel through an incoming webhook; receive requests from the Events API.",
            (Field("webhook_url", "Incoming webhook URL", secret=True),),
            (Action("post_message", "Post a message", (_TEXT,)),),
            inbound="slack",
        ),
        Kind(
            "msteams",
            "Microsoft Teams",
            "Post to a channel through a workflow webhook; receive requests from an outgoing webhook.",
            (Field("webhook_url", "Webhook URL", secret=True),),
            (Action("post_message", "Post a message", (_TEXT,)),),
            inbound="teams",
        ),
        Kind(
            "outlook",
            "Outlook",
            "Send mail as a mailbox through Microsoft Graph; receive requests by inbound mail.",
            (
                Field("tenant_id", "Directory (tenant) ID"),
                Field("client_id", "Application (client) ID"),
                Field("client_secret", "Client secret", secret=True),
                Field("sender", "Sender mailbox", hint="factory@example.com"),
            ),
            (
                Action(
                    "send_mail",
                    "Send an e-mail",
                    (
                        Field("to", "To"),
                        Field("subject", "Subject", default="{{title}} · {{type}}"),
                        Field("body", "Body", default=_BODY),
                    ),
                ),
            ),
            inbound="email",
        ),
        Kind(
            "jira",
            "Jira",
            "Create issues and comment on them in a Jira Cloud project.",
            (
                Field("base_url", "Site URL", hint="https://your-site.atlassian.net"),
                Field("email", "Account e-mail"),
                Field("api_token", "API token", secret=True),
                Field("project_key", "Project key", hint="OPS"),
            ),
            (
                Action(
                    "create_issue",
                    "Create an issue",
                    (
                        Field("summary", "Summary", default="{{title}}"),
                        Field("description", "Description", default=_BODY),
                        Field("issue_type", "Issue type", default="Task"),
                    ),
                ),
                Action(
                    "add_comment",
                    "Comment on an issue",
                    (
                        Field("issue_key", "Issue key", hint="OPS-12"),
                        Field("body", "Comment", default=_BODY),
                    ),
                ),
            ),
        ),
        Kind(
            "trello",
            "Trello",
            "Add cards to a list.",
            (
                Field("api_key", "API key"),
                Field("token", "Token", secret=True),
                Field("list_id", "List ID"),
            ),
            (
                Action(
                    "create_card",
                    "Create a card",
                    (
                        Field("name", "Name", default="{{title}}"),
                        Field("description", "Description", default=_BODY),
                    ),
                ),
            ),
        ),
        Kind(
            "github",
            "GitHub",
            "Open issues and comment on them in a repository.",
            (
                Field("api_url", "API URL", default="https://api.github.com"),
                Field("repository", "Repository", hint="owner/name"),
                Field("token", "Access token", secret=True),
            ),
            (
                Action(
                    "create_issue",
                    "Open an issue",
                    (
                        Field("title", "Title", default="{{title}}"),
                        Field("body", "Body", default=_BODY),
                    ),
                ),
                Action(
                    "add_comment",
                    "Comment on an issue",
                    (
                        Field("issue_number", "Issue number"),
                        Field("body", "Comment", default=_BODY),
                    ),
                ),
            ),
        ),
        Kind(
            "gitlab",
            "GitLab",
            "Open issues and comment on them in a project.",
            (
                Field("base_url", "Instance URL", default="https://gitlab.com"),
                Field("project", "Project", hint="group/name or numeric id"),
                Field("token", "Access token", secret=True),
            ),
            (
                Action(
                    "create_issue",
                    "Open an issue",
                    (
                        Field("title", "Title", default="{{title}}"),
                        Field("description", "Description", default=_BODY),
                    ),
                ),
                Action(
                    "add_comment",
                    "Comment on an issue",
                    (Field("issue_iid", "Issue number"), Field("body", "Comment", default=_BODY)),
                ),
            ),
        ),
        Kind(
            "aws",
            "AWS",
            "Publish to an SNS topic with the factory's own role. No credentials are stored.",
            (Field("topic_arn", "SNS topic ARN"),),
            (
                Action(
                    "publish",
                    "Publish a notification",
                    (
                        Field("subject", "Subject", default="{{title}} · {{type}}"),
                        Field("message", "Message", default=_BODY),
                    ),
                ),
            ),
        ),
        Kind(
            "webhook",
            "Webhook",
            "POST the event as JSON to any HTTPS endpoint; receive requests as JSON.",
            (
                Field("url", "URL"),
                Field(
                    "secret",
                    "Shared secret",
                    secret=True,
                    required=False,
                    hint="sent as X-Factory-Secret",
                ),
            ),
            (
                Action(
                    "post_event",
                    "Send the event",
                    (Field("note", "Note", required=False, default="{{title}}"),),
                ),
            ),
            inbound="webhook",
        ),
    )
}

# Factory events a workflow can start from.
TRIGGERS: dict[str, str] = {
    "usecase.requested": "A request is submitted",
    "approval.requested": "A decision is needed from a person",
    "approval.notified": "A gate passed with a notification",
    "stage.succeeded": "A stage finished",
    "stage.failed": "A stage failed",
    "stage.needs_human": "An agent asked for a person",
    "usecase.monitoring": "A request is live in every environment",
    "usecase.rejected": "A request was stopped",
    "usecase.failed": "A request failed",
    "finding.detected": "An alert or finding opened a request",
    "message.received": "A message arrives in a monitored channel",
    "recording.received": "A call recording is transcribed",
}
CONDITIONS = ("stage", "environment", "channel")


@dataclass
class Integration:
    id: str
    tenant_id: str
    kind: str
    name: str
    settings: dict[str, str]
    enabled: bool
    created_by: str
    created_at: datetime
    last_status: str = ""
    last_checked_at: datetime | None = None


@dataclass(frozen=True)
class Step:
    integration_id: str
    action: str
    params: dict[str, str]


@dataclass
class Workflow:
    id: str
    tenant_id: str
    name: str
    trigger: str
    conditions: dict[str, str]
    steps: list[Step]
    enabled: bool
    created_by: str
    created_at: datetime

    def matches(self, event_type: str, data: dict[str, Any]) -> bool:
        return (
            self.enabled
            and self.trigger == event_type
            and all(
                not want or str(data.get(key, "")) == want for key, want in self.conditions.items()
            )
        )


@dataclass(frozen=True)
class StepResult:
    integration: str
    action: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class Delivery:
    id: str
    tenant_id: str
    workflow_id: str
    workflow_name: str
    event_type: str
    use_case_id: str
    at: datetime
    steps: tuple[StepResult, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return all(step.ok for step in self.steps)


_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def render(template: str, context: dict[str, Any]) -> str:
    """Substitutes `{{name}}` with event values. Values are data: they are inserted as text,
    once, and never interpreted, so a value containing `{{...}}` stays literal."""
    return _PLACEHOLDER.sub(lambda match: str(context.get(match.group(1), "")), template)
