"""Workflow vocabulary shared by the contexts that talk about stages."""

from enum import StrEnum


class Stage(StrEnum):
    INTAKE = "intake"
    SPEC = "spec"
    IMPLEMENT = "implement"
    VERIFY = "verify"
    REVIEW = "review"
    RELEASE = "release"


# The pseudo-environment the factory's own stages run in (release stages name a real one).
FACTORY_ENVIRONMENT = "factory"
