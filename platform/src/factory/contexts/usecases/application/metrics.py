"""Delivery KPIs derived from use cases and their stage runs (plan section 13)."""

from collections import Counter
from dataclasses import dataclass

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
