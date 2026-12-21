"""In-memory stand-ins for the ports every context shares."""

from datetime import UTC, datetime, timedelta
from typing import Any

from factory.contexts.shared.domain.events import Event

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, start: datetime = T0) -> None:
        self.current = start

    def now(self) -> datetime:
        return self.current

    def set(self, at: datetime) -> None:
        self.current = at

    def advance(self, seconds: float) -> datetime:
        self.current += timedelta(seconds=seconds)
        return self.current


class RecordingEvents:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def publish(self, event: Event) -> None:
        self.events.append(event)

    @property
    def types(self) -> list[str]:
        return [e.type for e in self.events]

    def of_type(self, event_type: str) -> list[Event]:
        return [e for e in self.events if e.type == event_type]


class InMemoryIdempotency:
    def __init__(self) -> None:
        self.claims: dict[str, int] = {}

    def claim(self, key: str, ttl_seconds: int = 86400) -> bool:
        if key in self.claims:
            return False
        self.claims[key] = ttl_seconds
        return True

    def release(self, key: str) -> None:
        self.claims.pop(key, None)


class InMemoryArtifacts:
    def __init__(self, **objects: str) -> None:
        self.objects: dict[str, str] = dict(objects)
        self.content_types: dict[str, str] = {}

    def put_text(self, key: str, text: str, content_type: str = "text/markdown") -> str:
        self.objects[key] = text
        self.content_types[key] = content_type
        return key

    def get_text(self, key: str) -> str:
        return self.objects[key]


class RecordingAudit:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def record(self, actor: str, use_case_id: str, kind: str, payload: dict[str, Any]) -> None:
        self.records.append(
            {"actor": actor, "use_case_id": use_case_id, "kind": kind, "payload": payload}
        )


class FakeMetrics:
    def __init__(self, spent: dict[str, int] | None = None) -> None:
        self.spent: dict[str, int] = dict(spent or {})
        self.token_records: list[tuple[str, str, str, int, int]] = []
        self.stage_records: list[tuple[str, str, str, float]] = []

    def record_tokens(
        self, use_case_id: str, stage: str, model: str, tokens_in: int, tokens_out: int
    ) -> None:
        self.token_records.append((use_case_id, stage, model, tokens_in, tokens_out))
        self.spent[use_case_id] = self.spent.get(use_case_id, 0) + tokens_in + tokens_out

    def record_stage(self, use_case_id: str, stage: str, outcome: str, seconds: float) -> None:
        self.stage_records.append((use_case_id, stage, outcome, seconds))

    def spend(self, use_case_id: str) -> list[tuple[str, int, int]]:
        return [(m, i, o) for u, _, m, i, o in self.token_records if u == use_case_id]

    def tokens_used(self, use_case_id: str | None = None) -> int:
        if use_case_id is None:
            return sum(self.spent.values())
        return self.spent.get(use_case_id, 0)
