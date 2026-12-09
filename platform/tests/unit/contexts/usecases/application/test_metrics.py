from datetime import timedelta

from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.application.metrics import compute_kpis
from factory.contexts.usecases.domain.model import RunStatus, StageRun, Status
from tests.support.builders import make_use_case
from tests.support.shared import T0


def run(use_case_id, stage, status, attempt=1, seconds=60, environment="factory"):
    stage_run = StageRun(use_case_id, stage, environment, attempt, T0, f"t-{stage}-{attempt}")
    if status is not RunStatus.RUNNING:
        stage_run.finish(status, "", {}, T0 + timedelta(seconds=seconds))
    return stage_run


def test_no_use_cases_gives_empty_kpis():
    kpis = compute_kpis([], {})

    assert kpis.total == 0
    assert kpis.by_status == {}
    assert kpis.stage_seconds_avg == {}
    assert kpis.waiting_for_approval == 0
    assert (
        kpis.lead_time_seconds_avg,
        kpis.first_pass_implement_rate,
        kpis.rework_rate,
        kpis.change_failure_rate,
        kpis.tokens_per_use_case_avg,
    ) == (None, None, None, None, None)


def test_counts_by_status_and_waiting():
    received, waiting, rejected = make_use_case("a"), make_use_case("b"), make_use_case("c")
    waiting.await_approval(T0)
    rejected.close(Status.REJECTED, T0)

    kpis = compute_kpis([received, waiting, rejected], {})

    assert kpis.total == 3
    assert kpis.by_status == {"RECEIVED": 2, "REJECTED": 1}
    assert kpis.waiting_for_approval == 1
    assert kpis.rework_rate == 0.0


def test_lead_time_averages_only_released_use_cases():
    fast, slow, failed = make_use_case("a"), make_use_case("b"), make_use_case("c")
    fast.close(Status.MONITORING, T0 + timedelta(seconds=100))
    slow.close(Status.MONITORING, T0 + timedelta(seconds=301))
    failed.close(Status.FAILED, T0 + timedelta(seconds=9999))

    assert compute_kpis([fast, slow, failed], {}).lead_time_seconds_avg == 200.5


def test_stage_durations_average_finished_runs_per_stage_sorted_by_name():
    use_case = make_use_case("a")
    runs = [
        run("a", Stage.SPEC, RunStatus.SUCCEEDED, seconds=30),
        run("a", Stage.SPEC, RunStatus.NEEDS_HUMAN, attempt=2, seconds=61),
        run("a", Stage.IMPLEMENT, RunStatus.SUCCEEDED, seconds=600),
        run("a", Stage.VERIFY, RunStatus.RUNNING),
    ]

    kpis = compute_kpis([use_case], {"a": runs})

    assert kpis.stage_seconds_avg == {"implement": 600.0, "spec": 45.5}
    assert list(kpis.stage_seconds_avg) == ["implement", "spec"]


def test_first_pass_rate_counts_single_successful_implement_runs():
    use_cases = [make_use_case(i) for i in "abcd"]
    runs = {
        "a": [run("a", Stage.IMPLEMENT, RunStatus.SUCCEEDED)],
        "b": [
            run("b", Stage.IMPLEMENT, RunStatus.NEEDS_HUMAN),
            run("b", Stage.IMPLEMENT, RunStatus.SUCCEEDED, attempt=2),
        ],
        "c": [run("c", Stage.IMPLEMENT, RunStatus.FAILED)],
        "d": [run("d", Stage.IMPLEMENT, RunStatus.RUNNING)],
    }

    kpis = compute_kpis(use_cases, runs)

    assert kpis.first_pass_implement_rate == 0.333
    assert kpis.rework_rate == 0.25


def test_change_failure_rate_counts_finished_release_runs():
    use_case = make_use_case("a")
    runs = [
        run("a", Stage.RELEASE, RunStatus.SUCCEEDED, environment="dev"),
        run("a", Stage.RELEASE, RunStatus.NEEDS_HUMAN, environment="prod"),
        run("a", Stage.RELEASE, RunStatus.FAILED, environment="prod", attempt=2),
        run("a", Stage.RELEASE, RunStatus.SUCCEEDED, environment="prod", attempt=3),
        run("a", Stage.RELEASE, RunStatus.RUNNING, environment="eu"),
    ]

    assert compute_kpis([use_case], {"a": runs}).change_failure_rate == 0.5


def test_tokens_average_per_use_case():
    cheap, costly = make_use_case("a"), make_use_case("b")
    cheap.spend(100)
    costly.spend(251)

    assert compute_kpis([cheap, costly], {}).tokens_per_use_case_avg == 175.5
