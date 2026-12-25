from factory.contexts.agents.application.tickets import TicketSync
from factory.contexts.agents.domain.model import TicketState
from tests.support.agents import FakeJournal, FakeProjects, FakeTickets
from tests.support.builders import make_project


class World:
    def __init__(self):
        self.tickets = FakeTickets()
        self.journal = FakeJournal()
        self.sync = TicketSync(self.tickets, FakeProjects(make_project()), self.journal)


def test_the_ticket_is_moved_to_where_the_work_is():
    world = World()
    world.journal.ticket_states["uc-1"] = TicketState("shop", 7, "awaiting review")

    assert world.sync.sync("uc-1") == "awaiting review"
    assert world.tickets.moves == [("factory/shop", 7, "awaiting review")]


def test_a_use_case_without_a_ticket_moves_nothing():
    world = World()

    assert world.sync.sync("uc-1") is None
    assert world.tickets.moves == []


def test_the_announced_end_of_a_use_case_wins_over_a_record_not_yet_closed():
    world = World()
    world.journal.ticket_states["uc-1"] = TicketState("shop", 7, "in progress")

    assert world.sync.sync("uc-1", "usecase.monitoring") == "completed"
    assert world.sync.sync("uc-1", "usecase.failed") == "failed"
    assert world.sync.sync("uc-1", "usecase.rejected") == "cancelled"
    assert world.sync.sync("uc-1", "stage.succeeded") == "in progress"
    assert [status for _, _, status in world.tickets.moves] == [
        "completed",
        "failed",
        "cancelled",
        "in progress",
    ]
