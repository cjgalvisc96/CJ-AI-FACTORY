import pytest

from factory.contexts.shared.domain import errors
from factory.contexts.shared.domain.stages import FACTORY_ENVIRONMENT, Stage


@pytest.mark.parametrize(
    "kind",
    [
        errors.NotFoundError,
        errors.ConflictError,
        errors.ForbiddenError,
        errors.ValidationError,
        errors.BudgetExceededError,
        errors.RetryableError,
    ],
)
def test_every_expected_failure_is_a_domain_error(kind):
    assert issubclass(kind, errors.DomainError)


def test_stages_run_in_delivery_order():
    assert [s.value for s in Stage] == [
        "intake",
        "spec",
        "implement",
        "verify",
        "review",
        "release",
    ]
    assert FACTORY_ENVIRONMENT == "factory"
