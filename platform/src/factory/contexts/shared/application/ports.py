from datetime import datetime
from typing import Any, Protocol

from factory.contexts.shared.domain.events import Event


class Clock(Protocol):
    def now(self) -> datetime: ...


class EventPublisher(Protocol):
    def publish(self, event: Event) -> None: ...


class Idempotency(Protocol):
    def claim(self, key: str, ttl_seconds: int = 86400) -> bool:
        """True exactly once per key; False when the key was already claimed."""
        ...

    def release(self, key: str) -> None: ...


class ArtifactStore(Protocol):
    def put_text(self, key: str, text: str, content_type: str = "text/markdown") -> str: ...

    def get_text(self, key: str) -> str: ...


class AuditLog(Protocol):
    def record(self, actor: str, use_case_id: str, kind: str, payload: dict[str, Any]) -> None:
        """Append-only record of prompts, tool calls and decisions, tied to the use case."""
        ...


class Metrics(Protocol):
    def record_tokens(
        self, use_case_id: str, stage: str, model: str, tokens_in: int, tokens_out: int
    ) -> None: ...

    def record_stage(self, use_case_id: str, stage: str, outcome: str, seconds: float) -> None: ...

    def spend(self, use_case_id: str) -> list[tuple[str, int, int]]:
        """Model, input tokens and output tokens of every model call made for one use case."""
        ...

    def tokens_used(self, use_case_id: str | None = None) -> int:
        """Tokens spent on one use case, or today across the tenant when no id is given."""
        ...
