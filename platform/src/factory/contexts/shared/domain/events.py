"""The canonical event envelope every factory event travels in."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from factory.contexts.shared.domain.ids import new_id

SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class Event:
    type: str
    source: str
    tenant_id: str
    data: dict[str, Any]
    use_case_id: str | None = None
    correlation_id: str | None = None
    id: str = field(default_factory=lambda: new_id("evt"))
    time: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_detail(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "schemaVersion": SCHEMA_VERSION,
            "time": self.time.isoformat(),
            "tenantId": self.tenant_id,
            "useCaseId": self.use_case_id,
            "correlationId": self.correlation_id or self.use_case_id or self.id,
            "data": self.data,
        }
