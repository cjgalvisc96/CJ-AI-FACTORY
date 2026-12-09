import logging
import signal
from collections.abc import Callable, Iterator
from typing import Any, Protocol

from prometheus_client import Counter

log = logging.getLogger(__name__)
MESSAGES = Counter("factory_worker_messages_total", "Queue messages handled", ["role", "result"])


class Queue(Protocol):
    def receive(self, wait_seconds: int = 20) -> Iterator[Any]: ...

    def ack(self, message: Any) -> None: ...


class Worker:
    """Long-polls one queue. A handler that raises leaves the message for redelivery; after
    the queue's redrive limit it lands in the dead-letter queue, which is alarmed on."""

    def __init__(self, role: str, queue: Queue, handler: Callable[[dict[str, Any]], None]) -> None:
        self._role, self._queue, self._handler = role, queue, handler
        self._running = True

    def stop(self, *_: Any) -> None:
        self._running = False

    def run_once(self, wait_seconds: int = 20) -> int:
        handled = 0
        for message in self._queue.receive(wait_seconds):
            try:
                self._handler(message.body)
            except Exception:
                log.exception(
                    "message failed and will be redelivered",
                    extra={"context": {"role": self._role}},
                )
                MESSAGES.labels(self._role, "error").inc()
                continue
            self._queue.ack(message)
            MESSAGES.labels(self._role, "ok").inc()
            handled += 1
        return handled

    def run_forever(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        log.info("worker started", extra={"context": {"role": self._role}})
        while self._running:
            self.run_once()
        log.info("worker stopped", extra={"context": {"role": self._role}})
