import signal
from dataclasses import dataclass, field
from typing import Any

from prometheus_client import REGISTRY

from factory.presentation.workers.loop import Worker


@dataclass
class Message:
    body: dict[str, Any]


@dataclass
class FakeQueue:
    batches: list[list[Message]]
    acked: list[Message] = field(default_factory=list)
    waits: list[int] = field(default_factory=list)
    on_receive: Any = None

    def receive(self, wait_seconds: int = 20):
        self.waits.append(wait_seconds)
        if self.on_receive:
            self.on_receive()
        return iter(self.batches.pop(0) if self.batches else [])

    def ack(self, message: Message) -> None:
        self.acked.append(message)


def counted(role: str, result: str) -> float:
    labels = {"role": role, "result": result}
    return REGISTRY.get_sample_value("factory_worker_messages_total", labels) or 0.0


def test_handled_messages_are_acknowledged():
    first, second = Message({"n": 1}), Message({"n": 2})
    queue = FakeQueue([[first, second]])
    seen = []

    handled = Worker("role-ok", queue, seen.append).run_once(wait_seconds=3)

    assert handled == 2
    assert seen == [{"n": 1}, {"n": 2}]
    assert queue.acked == [first, second]
    assert queue.waits == [3]
    assert counted("role-ok", "ok") == 2
    assert counted("role-ok", "error") == 0


def test_a_message_whose_handler_raises_is_left_for_redelivery(caplog):
    poison, fine = Message({"poison": True}), Message({"poison": False})
    queue = FakeQueue([[poison, fine]])

    def handler(body):
        if body["poison"]:
            raise RuntimeError("cannot handle this")

    handled = Worker("role-mixed", queue, handler).run_once()

    assert handled == 1
    assert queue.acked == [fine]
    assert counted("role-mixed", "error") == 1
    assert counted("role-mixed", "ok") == 1
    (record,) = [r for r in caplog.records if r.levelname == "ERROR"]
    assert record.getMessage() == "message failed and will be redelivered"
    assert record.context == {"role": "role-mixed"}
    assert "cannot handle this" in caplog.text


def test_an_empty_poll_handles_nothing():
    queue = FakeQueue([])

    assert Worker("role-idle", queue, lambda body: None).run_once() == 0
    assert queue.acked == []
    assert queue.waits == [20]


def test_runs_until_stopped_by_a_termination_signal(monkeypatch):
    installed = {}
    monkeypatch.setattr(
        signal, "signal", lambda number, handler: installed.update({number: handler})
    )
    queue = FakeQueue([[Message({"n": 1})], [Message({"n": 2})], [Message({"n": 3})]])
    seen = []
    worker = Worker("role-loop", queue, seen.append)

    def terminate_during_second_poll():
        if len(queue.waits) == 2:
            installed[signal.SIGTERM](signal.SIGTERM, None)

    queue.on_receive = terminate_during_second_poll

    worker.run_forever()

    assert set(installed) == {signal.SIGTERM, signal.SIGINT}
    assert seen == [{"n": 1}, {"n": 2}]
    assert len(queue.acked) == 2
