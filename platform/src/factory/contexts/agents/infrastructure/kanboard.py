"""Kanboard as the ticket tracker: one board per app, one column per ticket status.

It stands where a hosted tracker would on a real installation; everything the factory needs
from a tracker goes through the `TicketTracker` port, so replacing it is one adapter."""

from typing import Any

import httpx

from factory.contexts.agents.domain.model import TICKET_STATUSES, Ticket
from factory.contexts.shared.domain.errors import RetryableError

# The application API user: its token comes from configuration, it has no password.
_API_USER = "jsonrpc"
_CLOSED = frozenset({"completed", "failed", "cancelled"})


class Kanboard:
    def __init__(self, url: str, token: str, public_url: str = "") -> None:
        self._public = (public_url or url).rstrip("/")
        self._http = httpx.Client(
            base_url=url.rstrip("/"), auth=(_API_USER, token), timeout=20, follow_redirects=False
        )
        self._boards: dict[str, tuple[int, dict[str, int]]] = {}

    def _call(self, method: str, **params: Any) -> Any:
        try:
            response = self._http.post(
                "/jsonrpc.php", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            )
        except httpx.TransportError as error:
            raise RetryableError(f"the ticket tracker is unreachable: {error}") from error
        if response.status_code >= 500:
            raise RetryableError(f"the ticket tracker answered {response.status_code}")
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(f"ticket tracker {method}: {body['error'].get('message')}")
        return body.get("result")

    def _board(self, repository: str) -> tuple[int, dict[str, int]]:
        """The app's board and its column per status, created on first use."""
        if repository in self._boards:
            return self._boards[repository]
        name = repository.rsplit("/", 1)[-1]
        project = self._call("getProjectByName", name=name)
        project_id = int(project["id"]) if project else int(self._call("createProject", name=name))
        columns = {
            c["title"]: int(c["id"]) for c in self._call("getColumns", project_id=project_id)
        }
        wanted = [status.capitalize() for status in TICKET_STATUSES]
        for title in wanted:
            if title not in columns:
                columns[title] = int(self._call("addColumn", project_id=project_id, title=title))
        # A new board comes with columns of its own; they would only hold nothing.
        for title in [t for t in columns if t not in wanted]:
            self._call("removeColumn", column_id=columns.pop(title))
        for position, title in enumerate(wanted, start=1):
            self._call(
                "changeColumnPosition",
                project_id=project_id,
                column_id=columns[title],
                position=position,
            )
        board = project_id, {title.lower(): column for title, column in columns.items()}
        self._boards[repository] = board
        return board

    def _ticket(self, number: int, title: str) -> Ticket:
        return Ticket(number, f"{self._public}/task/{number}", title)

    def find_open(self, repository: str, title: str) -> Ticket | None:
        project_id, _ = self._board(repository)
        for task in self._call("getAllTasks", project_id=project_id, status_id=1) or []:
            if task["title"].strip().lower() == title.strip().lower():
                return self._ticket(int(task["id"]), task["title"])
        return None

    def create(self, repository: str, title: str, body: str, labels: list[str]) -> Ticket:
        project_id, columns = self._board(repository)
        number = self._call(
            "createTask",
            project_id=project_id,
            title=title,
            description=body,
            tags=labels,
            column_id=columns[TICKET_STATUSES[0]],
        )
        if not number:
            raise RuntimeError(f"the ticket tracker did not create a ticket in {repository}")
        return self._ticket(int(number), title)

    def comment(self, repository: str, number: int, body: str) -> None:
        self._call("createComment", task_id=number, user_id=0, content=body)

    def move(self, repository: str, number: int, status: str) -> None:
        project_id, columns = self._board(repository)
        task = self._call("getTask", task_id=number)
        if not task:
            return
        if int(task["column_id"]) != columns[status]:
            self._call(
                "moveTaskPosition",
                project_id=project_id,
                task_id=number,
                column_id=columns[status],
                position=1,
                swimlane_id=int(task["swimlane_id"]),
            )
        closed, active = status in _CLOSED, bool(int(task["is_active"]))
        if closed and active:
            self._call("closeTask", task_id=number)
        elif not closed and not active:
            self._call("openTask", task_id=number)
