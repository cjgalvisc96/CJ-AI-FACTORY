from factory.contexts.agents.domain.ports import ProjectCatalog, TicketTracker, UseCaseJournal

# The workflow announces how a use case ended before the use case record says so; the
# announcement itself is then the status.
ENDINGS = {
    "usecase.monitoring": "completed",
    "usecase.failed": "failed",
    "usecase.rejected": "cancelled",
}


class TicketSync:
    """Keeps a use case's ticket in the column that says where the work is. It runs on the
    factory's own events, so the board follows the workflow without any agent thinking of it."""

    def __init__(
        self, tickets: TicketTracker, projects: ProjectCatalog, journal: UseCaseJournal
    ) -> None:
        self._tickets, self._projects, self._journal = tickets, projects, journal

    def sync(self, use_case_id: str, event_type: str = "") -> str | None:
        """Returns the status the ticket was put under, or None when there is no ticket."""
        state = self._journal.ticket_state(use_case_id)
        if state is None:
            return None
        status = ENDINGS.get(event_type, state.status)
        repository = self._projects.get(state.project).repository
        self._tickets.move(repository, state.number, status)
        return status
