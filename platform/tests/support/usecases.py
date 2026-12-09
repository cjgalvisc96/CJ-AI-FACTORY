"""In-memory stand-ins for the usecases context's ports."""

from copy import deepcopy

from factory.contexts.usecases.domain.model import StageRun, TimelineEntry, UseCase


class InMemoryUseCaseRepository:
    """Stores copies, like a real database: a change that is not saved is not seen again."""

    def __init__(self) -> None:
        self._use_cases: dict[str, UseCase] = {}
        self._runs: dict[str, dict[str, StageRun]] = {}
        self._timeline: dict[str, list[TimelineEntry]] = {}

    def save(self, use_case: UseCase) -> None:
        self._use_cases[use_case.id] = deepcopy(use_case)

    def get(self, use_case_id: str) -> UseCase | None:
        return deepcopy(self._use_cases.get(use_case_id))

    def save_run(self, run: StageRun) -> None:
        self._runs.setdefault(run.use_case_id, {})[run.key] = deepcopy(run)

    def runs(self, use_case_id: str) -> list[StageRun]:
        return deepcopy(list(self._runs.get(use_case_id, {}).values()))

    def append(self, use_case_id: str, entry: TimelineEntry) -> None:
        self._timeline.setdefault(use_case_id, []).append(entry)

    def timeline(self, use_case_id: str) -> list[TimelineEntry]:
        return list(self._timeline.get(use_case_id, []))

    def list(self, tenant_id: str, limit: int = 100) -> list[UseCase]:
        return deepcopy([u for u in self._use_cases.values() if u.tenant_id == tenant_id][:limit])


class FakeWorkflow:
    def __init__(self) -> None:
        self.started: list[str] = []

    def start(self, use_case: UseCase) -> str:
        self.started.append(use_case.id)
        return f"arn:execution:{use_case.id}"
