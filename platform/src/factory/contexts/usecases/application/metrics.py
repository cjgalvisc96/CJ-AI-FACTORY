"""Delivery KPIs derived from use cases and their stage runs (plan section 13)."""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.domain.model import RunStatus, StageRun, Status, UseCase


@dataclass(frozen=True)
class Kpis:
    total: int
    by_status: dict[str, int]
    lead_time_seconds_avg: float | None
    stage_seconds_avg: dict[str, float]
    first_pass_implement_rate: float | None
    rework_rate: float | None
    change_failure_rate: float | None
    tokens_per_use_case_avg: float | None
    waiting_for_approval: int


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 3) if denominator else None


def compute_kpis(use_cases: list[UseCase], runs_by_use_case: dict[str, list[StageRun]]) -> Kpis:
    done = [u for u in use_cases if u.status is Status.MONITORING]
    lead = [(u.updated_at - u.created_at).total_seconds() for u in done]

    durations: dict[str, list[float]] = {}
    implemented = first_pass = reworked = released = failed_releases = 0
    for use_case in use_cases:
        runs = runs_by_use_case.get(use_case.id, [])
        for run in runs:
            if run.ended_at:
                durations.setdefault(run.stage, []).append(
                    (run.ended_at - run.started_at).total_seconds()
                )
        implement = [
            r for r in runs if r.stage is Stage.IMPLEMENT and r.status is not RunStatus.RUNNING
        ]
        if implement:
            implemented += 1
            first_pass += len(implement) == 1 and implement[0].status is RunStatus.SUCCEEDED
        if any(r.attempt > 1 for r in runs):
            reworked += 1
        for run in (
            r for r in runs if r.stage is Stage.RELEASE and r.status is not RunStatus.RUNNING
        ):
            released += 1
            failed_releases += run.status is not RunStatus.SUCCEEDED

    return Kpis(
        total=len(use_cases),
        by_status=dict(Counter(u.status.value for u in use_cases)),
        lead_time_seconds_avg=round(sum(lead) / len(lead), 1) if lead else None,
        stage_seconds_avg={s: round(sum(v) / len(v), 1) for s, v in sorted(durations.items())},
        first_pass_implement_rate=_rate(first_pass, implemented),
        rework_rate=_rate(reworked, len(use_cases)),
        change_failure_rate=_rate(failed_releases, released),
        tokens_per_use_case_avg=round(sum(u.tokens_used for u in use_cases) / len(use_cases), 1)
        if use_cases
        else None,
        waiting_for_approval=sum(u.waiting_for_approval for u in use_cases),
    )


@dataclass(frozen=True)
class ModelUsage:
    model: str
    tokens_in: int
    tokens_out: int
    calls: int
    cost: float | None


@dataclass(frozen=True)
class RequestCost:
    use_case_id: str
    title: str
    status: str
    models: list[ModelUsage]

    @property
    def cost(self) -> float | None:
        """Total in the price list's currency; None when any model used has no price, because
        a partial sum would read as the whole bill."""
        costs = [m.cost for m in self.models]
        return None if None in costs else round(sum(c for c in costs if c is not None), 6)


def request_costs(
    use_cases: list[UseCase],
    usage: list[dict[str, Any]],
    prices: dict[str, dict[str, float]],
) -> list[RequestCost]:
    """What each request spent on models. `usage` is tokens per (request, model); `prices` is
    per million input and output tokens, keyed by model id."""
    by_request: dict[str, list[ModelUsage]] = {}
    for row in usage:
        price = prices.get(row["model"])
        cost = (
            round((row["tokensIn"] * price["input"] + row["tokensOut"] * price["output"]) / 1e6, 6)
            if price
            else None
        )
        by_request.setdefault(row["useCaseId"], []).append(
            ModelUsage(row["model"], row["tokensIn"], row["tokensOut"], row["calls"], cost)
        )
    return [
        RequestCost(u.id, u.title, u.status.value, sorted(models, key=lambda m: m.model))
        for u in use_cases
        if (models := by_request.get(u.id))
    ]
