"""Error kernel shared by every context. Presentation maps these to HTTP status by type."""


class DomainError(Exception):
    """Base class for every expected, explainable failure."""


class NotFoundError(DomainError):
    pass


class ConflictError(DomainError):
    pass


class ForbiddenError(DomainError):
    pass


class ValidationError(DomainError):
    pass


class BudgetExceededError(DomainError):
    pass


class RetryableError(DomainError):
    """The work may succeed if attempted again (throttling, a dependency not ready yet)."""
