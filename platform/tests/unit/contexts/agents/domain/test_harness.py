import copy

import pytest

from factory.contexts.agents.domain.harness import (
    AppSettings,
    TaskLevel,
    parse_settings,
    touches_harness,
)
from factory.contexts.shared.domain.errors import ValidationError

MODELS = frozenset({"small", "default"})
VALID = {
    "version": 1,
    "app": "shop",
    "enabled": True,
    "owner": "shop-owners",
    "reviewers": {"business": "shop-business", "tech": "shop-developers"},
    "limits": {"open_tasks": 3, "monthly_budget": 200},
    "tasks": {
        "low": {
            "models": ["small"],
            "budget": 5,
            "number_of_retries": 1,
            "sandbox": {"ttl_hours": 24},
        },
        "medium": {
            "models": ["small", "default"],
            "budget": 30,
            "number_of_retries": 2,
            "sandbox": {"ttl_hours": 72},
        },
        "high": {
            "models": ["default"],
            "budget": 100.5,
            "number_of_retries": 3,
            "sandbox": {"ttl_hours": 168},
        },
    },
}


def changed(path: str, value: object) -> dict:
    """VALID with one dotted path replaced; `...` removes the key."""
    data = copy.deepcopy(VALID)
    *parents, last = path.split(".")
    node = data
    for key in parents:
        node = node[key]
    if value is ...:
        del node[last]
    else:
        node[last] = value
    return data


class TestParseSettings:
    def test_reads_a_complete_file(self):
        assert parse_settings(VALID, "shop", MODELS) == AppSettings(
            app="shop",
            enabled=True,
            owner="shop-owners",
            business_reviewers="shop-business",
            tech_reviewers="shop-developers",
            open_tasks=3,
            monthly_budget=200.0,
            levels={
                "low": TaskLevel(("small",), 5.0, 1, 24),
                "medium": TaskLevel(("small", "default"), 30.0, 2, 72),
                "high": TaskLevel(("default",), 100.5, 3, 168),
            },
        )

    def test_an_app_is_enabled_unless_it_says_otherwise(self):
        assert parse_settings(changed("enabled", ...), "shop", MODELS).enabled is True
        assert parse_settings(changed("enabled", False), "shop", MODELS).enabled is False

    @pytest.mark.parametrize(
        ("path", "value", "problem"),
        [
            ("version", 2, "version: must be 1"),
            ("app", "other", "app: must be 'shop', the name this repository is registered"),
            ("enabled", "yes", "enabled: missing or not the expected type"),
            ("owner", ..., "owner: missing or not the expected type"),
            ("reviewers", ..., "reviewers.business: missing or not the expected type"),
            ("reviewers.tech", 7, "reviewers.tech: missing or not the expected type"),
            ("limits", "many", "limits.open_tasks: missing or not the expected type"),
            ("limits.open_tasks", True, "limits.open_tasks: missing or not the expected type"),
            ("limits.open_tasks", 0, "limits.open_tasks: must be greater than zero"),
            ("limits.monthly_budget", -1, "limits.monthly_budget: must be greater than zero"),
            ("tasks", ..., "tasks: must define exactly low, medium, high"),
            ("tasks.high", ..., "tasks: must define exactly low, medium, high"),
            ("tasks.low", "cheap", "tasks.low.models: missing or not the expected type"),
            ("tasks.low.models", [], "tasks.low.models: needs at least one of default, small"),
            ("tasks.low.models", ["huge"], "one of default, small; unknown: huge"),
            ("tasks.medium.budget", 0, "tasks.medium.budget: must be greater than zero"),
            ("tasks.medium.number_of_retries", 11, "number_of_retries: must be between 0 and 10"),
            ("tasks.high.sandbox", ..., "tasks.high.sandbox.ttl_hours: missing or not"),
            ("tasks.high.sandbox.ttl_hours", 0, "sandbox.ttl_hours: must be greater than zero"),
        ],
    )
    def test_names_the_field_that_is_wrong(self, path, value, problem):
        with pytest.raises(ValidationError, match=problem) as error:
            parse_settings(changed(path, value), "shop", MODELS)

        assert str(error.value).startswith(".ai-factory/factory.yml is not valid: ")

    def test_reports_every_problem_at_once(self):
        data = changed("owner", ...) | {"version": 3}

        with pytest.raises(ValidationError, match="version: must be 1; owner: missing"):
            parse_settings(data, "shop", MODELS)

    @pytest.mark.parametrize("data", [None, [], "enabled: true"])
    def test_anything_but_a_mapping_is_refused(self, data):
        with pytest.raises(ValidationError, match="expected a mapping at the top level"):
            parse_settings(data, "shop", MODELS)


class TestTaskLevel:
    def test_later_attempts_move_on_to_the_next_model_and_stay_on_the_last(self):
        level = TaskLevel(("small", "default"), 30.0, 2, 72)

        assert [level.model(n) for n in (1, 2, 3)] == ["small", "default", "default"]
        assert level.model() == "small"

    def test_an_unknown_complexity_is_treated_as_medium(self):
        settings = parse_settings(VALID, "shop", MODELS)

        assert settings.level("high").budget == 100.5
        assert settings.level("enormous") == settings.level("medium")


class TestTouchesHarness:
    @pytest.mark.parametrize(
        "diff",
        [
            "--- a/.ai-factory/factory.yml\n+++ b/.ai-factory/factory.yml\n@@\n-a\n+b",
            "--- /dev/null\n+++ b/.ai-factory/skills/new.md\n@@\n+x",
            "--- a/.ai-factory/AGENTS.md\n+++ /dev/null\n@@\n-x",
        ],
    )
    def test_any_change_under_the_directory_counts(self, diff):
        assert touches_harness(diff)

    @pytest.mark.parametrize(
        "diff",
        [
            "",
            "--- a/app/main.py\n+++ b/app/main.py\n@@\n+# see .ai-factory/factory.yml",
            "--- a/docs/.ai-factory/x\n+++ b/docs/.ai-factory/x\n@@\n+x",
            "--- a/.ai-factory.md\n+++ b/.ai-factory.md\n@@\n+x",
        ],
    )
    def test_other_changes_do_not(self, diff):
        assert not touches_harness(diff)
