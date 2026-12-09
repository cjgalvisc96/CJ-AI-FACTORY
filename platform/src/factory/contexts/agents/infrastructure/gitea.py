"""Gitea as ticket tracker, code host and CI status source. Every call uses the factory bot's
identity; sandboxes get their own short-lived, repository-scoped tokens."""

import base64
from typing import Any
from urllib.parse import quote

import httpx

from factory.contexts.agents.domain.model import CommitStatus, PullRequest, ScopedToken, Ticket
from factory.contexts.shared.domain.errors import RetryableError


class Gitea:
    def __init__(self, url: str, org: str, username: str, password: str) -> None:
        self._url, self._org, self._username = url.rstrip("/"), org, username
        self._http = httpx.Client(
            base_url=f"{self._url}/api/v1", auth=(username, password), timeout=30
        )

    # --- plumbing -------------------------------------------------------------------------

    def _call(
        self, method: str, path: str, *, ok: tuple[int, ...] = (200, 201, 204), **kwargs: Any
    ) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.TransportError as error:
            raise RetryableError(f"Gitea is unreachable: {error}") from error
        if response.status_code >= 500:
            raise RetryableError(f"Gitea answered {response.status_code} for {method} {path}")
        if response.status_code not in ok:
            raise RuntimeError(
                f"Gitea {method} {path} -> {response.status_code}: {response.text[:300]}"
            )
        return response

    def _repo(self, repository: str) -> str:
        return f"/repos/{self._org}/{repository}"

    # --- tickets --------------------------------------------------------------------------

    def find_open(self, repository: str, title: str) -> Ticket | None:
        issues = self._call(
            "GET",
            f"{self._repo(repository)}/issues",
            params={"state": "open", "type": "issues", "q": title},
        ).json()
        for issue in issues:
            if issue["title"].strip().lower() == title.strip().lower():
                return Ticket(issue["number"], issue["html_url"], issue["title"])
        return None

    def create(self, repository: str, title: str, body: str, labels: list[str]) -> Ticket:
        issue = self._call(
            "POST",
            f"{self._repo(repository)}/issues",
            json={"title": title, "body": body, "labels": self._label_ids(repository, labels)},
        ).json()
        return Ticket(issue["number"], issue["html_url"], issue["title"])

    def comment(self, repository: str, number: int, body: str) -> None:
        self._call(
            "POST", f"{self._repo(repository)}/issues/{number}/comments", json={"body": body}
        )

    def _label_ids(self, repository: str, names: list[str]) -> list[int]:
        existing = {
            label["name"]: label["id"]
            for label in self._call(
                "GET", f"{self._repo(repository)}/labels", params={"limit": 100}
            ).json()
        }
        for name in names:
            if name not in existing:
                created = self._call(
                    "POST",
                    f"{self._repo(repository)}/labels",
                    json={"name": name, "color": "#5b6ee1"},
                ).json()
                existing[name] = created["id"]
        return [existing[name] for name in names]

    # --- code host ------------------------------------------------------------------------

    def mint_token(self, name: str) -> ScopedToken:
        token = self._call(
            "POST",
            f"/users/{self._username}/tokens",
            json={"name": name, "scopes": ["write:repository"]},
        ).json()
        return ScopedToken(str(token["id"]), token["sha1"])

    def revoke_token(self, token: ScopedToken) -> None:
        self._call("DELETE", f"/users/{self._username}/tokens/{token.id}", ok=(204, 404))

    def clone_url(self, repository: str) -> str:
        return f"{self._url}/{self._org}/{repository}.git"

    def find_pull_request(self, repository: str, branch: str) -> PullRequest | None:
        pulls = self._call(
            "GET",
            f"{self._repo(repository)}/pulls",
            params={"state": "all", "sort": "recentupdate", "limit": 50},
        ).json()
        matching = [p for p in pulls if p["head"]["ref"] == branch]
        open_first = sorted(matching, key=lambda p: p["state"] != "open")
        return _pull(open_first[0]) if open_first else None

    def open_pull_request(
        self, repository: str, branch: str, base: str, title: str, body: str
    ) -> PullRequest:
        return _pull(
            self._call(
                "POST",
                f"{self._repo(repository)}/pulls",
                json={"head": branch, "base": base, "title": title, "body": body},
            ).json()
        )

    def pull_request(self, repository: str, number: int) -> PullRequest:
        return _pull(self._call("GET", f"{self._repo(repository)}/pulls/{number}").json())

    def merge(self, repository: str, number: int) -> None:
        response = self._call(
            "POST",
            f"{self._repo(repository)}/pulls/{number}/merge",
            json={"Do": "squash", "delete_branch_after_merge": True},
            ok=(200, 204, 405, 409),
        )
        if response.status_code in (405, 409):
            # Not mergeable yet: required checks still running or a required review is missing.
            raise RetryableError(f"PR #{number} cannot be merged yet: {response.text[:200]}")

    def diff(self, repository: str, number: int) -> str:
        return self._call("GET", f"{self._repo(repository)}/pulls/{number}.diff").text

    def statuses(self, repository: str, sha: str) -> dict[str, CommitStatus]:
        latest: dict[str, CommitStatus] = {}
        for status in self._call(
            "GET",
            f"{self._repo(repository)}/commits/{sha}/statuses",
            params={"sort": "recentupdate", "limit": 50},
        ).json():
            # Newest first: the first status seen for a context is the current one.
            latest.setdefault(
                status["context"],
                CommitStatus(
                    status["status"],
                    status.get("description") or "",
                    status.get("target_url") or "",
                ),
            )
        return latest

    def read_file(self, repository: str, path: str, ref: str) -> str | None:
        response = self._call(
            "GET",
            f"{self._repo(repository)}/contents/{quote(path)}",
            params={"ref": ref},
            ok=(200, 404),
        )
        if response.status_code == 404:
            return None
        return base64.b64decode(response.json()["content"]).decode()

    def write_file(
        self, repository: str, path: str, content: str, message: str, branch: str, base: str
    ) -> str:
        url = f"{self._repo(repository)}/contents/{quote(path)}"
        branch_exists = (
            self._call(
                "GET", f"{self._repo(repository)}/branches/{quote(branch, safe='')}", ok=(200, 404)
            ).status_code
            == 200
        )
        source = branch if branch_exists else base
        current = self._call("GET", url, params={"ref": source}, ok=(200, 404))
        payload: dict[str, Any] = {
            "content": base64.b64encode(content.encode()).decode(),
            "message": message,
            "branch": source,
        }
        if not branch_exists:
            payload["new_branch"] = branch
        if current.status_code == 200:
            payload["sha"] = current.json()["sha"]
        response = self._call(
            "PUT" if current.status_code == 200 else "POST",
            url,
            json=payload,
            ok=(200, 201, 409, 422),
        )
        if response.status_code in (409, 422):
            raise RetryableError(f"concurrent write to {repository}/{path}: {response.text[:200]}")
        return response.json()["commit"]["sha"]


def _pull(data: dict[str, Any]) -> PullRequest:
    return PullRequest(
        number=data["number"],
        url=data["html_url"],
        head_sha=data["head"]["sha"],
        merged=bool(data.get("merged")),
        open=data["state"] == "open",
        merge_commit_sha=data.get("merge_commit_sha") if data.get("merged") else None,
    )
