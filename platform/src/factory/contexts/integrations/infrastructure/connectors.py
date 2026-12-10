"""Outbound calls to the systems an integration connects to. One small function per action."""

import ipaddress
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from factory.contexts.integrations.domain.ports import ConnectorError
from factory.contexts.shared.infrastructure.aws import client

Values = dict[str, str]
Handler = Callable[["_Http", Values, Values, Values], str]
TIMEOUT = httpx.Timeout(15.0, connect=5.0)


def _public(url: str) -> bool:
    """True when every address the host resolves to is routable on the internet. Destinations
    are typed in by administrators; this keeps a typo or a hostile value from turning the
    worker into a way to reach cluster services or the instance metadata endpoint."""
    host = urlsplit(url).hostname or ""
    try:
        resolved = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(resolved) and all(ipaddress.ip_address(a[4][0]).is_global for a in resolved)


class _Http:
    def __init__(self, client: httpx.Client, allow_private: bool) -> None:
        self._client, self._allow_private = client, allow_private

    def send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if not self._allow_private and not _public(url):
            raise ConnectorError("the address is not a public one")
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.HTTPError as error:
            raise ConnectorError(f"could not reach the system: {type(error).__name__}") from error
        if response.status_code >= 400:
            # The body may echo what we sent, never the credentials; keep it short.
            raise ConnectorError(f"refused with HTTP {response.status_code}: {response.text[:200]}")
        return response


def _slack(http: _Http, s: Values, secret: Values, p: Values) -> str:
    http.send("POST", secret["webhook_url"], json={"text": p["text"]})
    return "message posted"


def _teams(http: _Http, s: Values, secret: Values, p: Values) -> str:
    card = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "body": [{"type": "TextBlock", "text": p["text"], "wrap": True}],
                },
            }
        ],
    }
    http.send("POST", secret["webhook_url"], json=card)
    return "message posted"


def _outlook(http: _Http, s: Values, secret: Values, p: Values) -> str:
    token = http.send(
        "POST",
        f"https://login.microsoftonline.com/{quote(s['tenant_id'])}/oauth2/v2.0/token",
        data={
            "grant_type": "client_credentials",
            "client_id": s["client_id"],
            "client_secret": secret["client_secret"],
            "scope": "https://graph.microsoft.com/.default",
        },
    ).json()["access_token"]
    message = {
        "subject": p["subject"],
        "body": {"contentType": "Text", "content": p["body"]},
        "toRecipients": [
            {"emailAddress": {"address": a.strip()}} for a in p["to"].split(",") if a.strip()
        ],
    }
    http.send(
        "POST",
        f"https://graph.microsoft.com/v1.0/users/{quote(s['sender'])}/sendMail",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": message},
    )
    return f"mail sent to {p['to']}"


def _jira_auth(s: Values, secret: Values) -> tuple[str, str]:
    return s["email"], secret["api_token"]


def _adf(text: str) -> dict[str, Any]:
    return {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text or " "}]}],
    }


def _jira_issue(http: _Http, s: Values, secret: Values, p: Values) -> str:
    fields = {
        "project": {"key": s["project_key"]},
        "summary": p["summary"],
        "description": _adf(p["description"]),
        "issuetype": {"name": p["issue_type"]},
    }
    created = http.send(
        "POST",
        f"{s['base_url'].rstrip('/')}/rest/api/3/issue",
        auth=_jira_auth(s, secret),
        json={"fields": fields},
    )
    return f"issue {created.json().get('key', '')} created"


def _jira_comment(http: _Http, s: Values, secret: Values, p: Values) -> str:
    url = f"{s['base_url'].rstrip('/')}/rest/api/3/issue/{quote(p['issue_key'])}/comment"
    http.send("POST", url, auth=_jira_auth(s, secret), json={"body": _adf(p["body"])})
    return f"comment added to {p['issue_key']}"


def _trello(http: _Http, s: Values, secret: Values, p: Values) -> str:
    card = http.send(
        "POST",
        "https://api.trello.com/1/cards",
        params={"key": s["api_key"], "token": secret["token"]},
        json={"idList": s["list_id"], "name": p["name"], "desc": p["description"]},
    )
    return f"card {card.json().get('shortUrl', '')} created"


def _github_headers(secret: Values) -> Values:
    return {"Authorization": f"token {secret['token']}", "Accept": "application/vnd.github+json"}


def _github_issue(http: _Http, s: Values, secret: Values, p: Values) -> str:
    url = f"{s['api_url'].rstrip('/')}/repos/{s['repository']}/issues"
    issue = http.send(
        "POST",
        url,
        headers=_github_headers(secret),
        json={"title": p["title"], "body": p["body"]},
    )
    return f"issue #{issue.json().get('number', '')} opened"


def _github_comment(http: _Http, s: Values, secret: Values, p: Values) -> str:
    url = f"{s['api_url'].rstrip('/')}/repos/{s['repository']}/issues/{quote(p['issue_number'])}/comments"
    http.send("POST", url, headers=_github_headers(secret), json={"body": p["body"]})
    return f"comment added to #{p['issue_number']}"


def _gitlab_url(s: Values, path: str) -> str:
    return f"{s['base_url'].rstrip('/')}/api/v4/projects/{quote(s['project'], safe='')}{path}"


def _gitlab_issue(http: _Http, s: Values, secret: Values, p: Values) -> str:
    issue = http.send(
        "POST",
        _gitlab_url(s, "/issues"),
        headers={"PRIVATE-TOKEN": secret["token"]},
        json={"title": p["title"], "description": p["description"]},
    )
    return f"issue #{issue.json().get('iid', '')} opened"


def _gitlab_comment(http: _Http, s: Values, secret: Values, p: Values) -> str:
    url = _gitlab_url(s, f"/issues/{quote(p['issue_iid'])}/notes")
    http.send("POST", url, headers={"PRIVATE-TOKEN": secret["token"]}, json={"body": p["body"]})
    return f"comment added to #{p['issue_iid']}"


def _webhook(http: _Http, s: Values, secret: Values, p: Values) -> str:
    headers = {"X-Factory-Secret": secret["secret"]} if secret.get("secret") else {}
    response = http.send("POST", s["url"], headers=headers, json=p)
    return f"delivered (HTTP {response.status_code})"


def _sns(http: _Http, s: Values, secret: Values, p: Values) -> str:
    try:
        sent = client("sns").publish(
            TopicArn=s["topic_arn"], Subject=p["subject"][:100], Message=p["message"]
        )
    except Exception as error:
        raise ConnectorError(f"SNS refused: {type(error).__name__}") from error
    return f"published {sent.get('MessageId', '')}"


HANDLERS: dict[tuple[str, str], Handler] = {
    ("slack", "post_message"): _slack,
    ("msteams", "post_message"): _teams,
    ("outlook", "send_mail"): _outlook,
    ("jira", "create_issue"): _jira_issue,
    ("jira", "add_comment"): _jira_comment,
    ("trello", "create_card"): _trello,
    ("github", "create_issue"): _github_issue,
    ("github", "add_comment"): _github_comment,
    ("gitlab", "create_issue"): _gitlab_issue,
    ("gitlab", "add_comment"): _gitlab_comment,
    ("aws", "publish"): _sns,
    ("webhook", "post_event"): _webhook,
}


class HttpConnectors:
    def __init__(self, allow_private_addresses: bool = False) -> None:
        self._allow_private = allow_private_addresses

    def run(self, kind: str, action: str, settings: Values, secrets: Values, params: Values) -> str:
        handler = HANDLERS.get((kind, action))
        if not handler:
            raise ConnectorError(f"{kind} cannot '{action}'")
        try:
            with httpx.Client(timeout=TIMEOUT, follow_redirects=False) as client:
                return handler(_Http(client, self._allow_private), settings, secrets, params)
        except KeyError as error:
            raise ConnectorError(f"the integration is missing {error.args[0]}") from error
