"""An app's own settings for the factory: `.ai-factory/factory.yml` in its repository.

The app's team owns this file and changes it by pull request. Agents read it at the default
branch and can never write it."""

from dataclasses import dataclass
from typing import Any

from factory.contexts.shared.domain.errors import ValidationError

HARNESS_DIR = ".ai-factory"
SETTINGS_PATH = f"{HARNESS_DIR}/factory.yml"
RULES_PATH = f"{HARNESS_DIR}/AGENTS.md"
LEVELS = ("low", "medium", "high")
VERSION = 1


@dataclass(frozen=True)
class TaskLevel:
    """What a task of one complexity may use."""

    models: tuple[str, ...]
    budget: float
    retries: int
    sandbox_ttl_hours: int

    def model(self, attempt: int = 1) -> str:
        """The model for an attempt: later attempts move on to the next, stronger, model."""
        return self.models[min(attempt, len(self.models)) - 1]


@dataclass(frozen=True)
class AppSettings:
    app: str
    enabled: bool
    owner: str
    business_reviewers: str
    tech_reviewers: str
    open_tasks: int
    monthly_budget: float
    levels: dict[str, TaskLevel]

    def level(self, complexity: str) -> TaskLevel:
        return self.levels[complexity if complexity in self.levels else "medium"]


def parse_settings(data: Any, app: str, known_models: frozenset[str]) -> AppSettings:
    """Validate a parsed `factory.yml`. Every problem is reported at once, by field, so one
    failing check tells the app's team everything they have to fix."""
    problems: list[str] = []
    if not isinstance(data, dict):
        raise ValidationError(f"{SETTINGS_PATH}: expected a mapping at the top level")

    def take(
        source: Any, key: str, kind: type | tuple[type, ...], where: str, default: Any = None
    ) -> Any:
        value = source.get(key, default) if isinstance(source, dict) else default
        # bool is an int in Python; a number field must not accept true/false.
        wrong = not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool)
        if value is None or wrong:
            problems.append(f"{where}{key}: missing or not the expected type")
            return None
        return value

    if data.get("version") != VERSION:
        problems.append(f"version: must be {VERSION}")
    if data.get("app") != app:
        problems.append(f"app: must be '{app}', the name this repository is registered under")
    enabled = take(data, "enabled", bool, "", True)
    owner = take(data, "owner", str, "")
    reviewers = data.get("reviewers")
    business = take(reviewers, "business", str, "reviewers.")
    tech = take(reviewers, "tech", str, "reviewers.")
    limits = data.get("limits")
    open_tasks = take(limits, "open_tasks", int, "limits.")
    monthly = take(limits, "monthly_budget", (int, float), "limits.")
    for name, value in (("limits.open_tasks", open_tasks), ("limits.monthly_budget", monthly)):
        if value is not None and value <= 0:
            problems.append(f"{name}: must be greater than zero")

    tasks = data.get("tasks")
    levels: dict[str, TaskLevel] = {}
    if not isinstance(tasks, dict) or set(tasks) != set(LEVELS):
        problems.append(f"tasks: must define exactly {', '.join(LEVELS)}")
        tasks = {}
    for name in LEVELS:
        if name not in tasks:
            continue
        level, where = tasks[name], f"tasks.{name}."
        models = take(level, "models", list, where)
        budget = take(level, "budget", (int, float), where)
        retries = take(level, "number_of_retries", int, where)
        sandbox = level.get("sandbox") if isinstance(level, dict) else None
        ttl = take(sandbox, "ttl_hours", int, f"{where}sandbox.")
        if models is not None:
            unknown = [m for m in models if m not in known_models]
            if not models or unknown:
                problems.append(
                    f"{where}models: needs at least one of {', '.join(sorted(known_models))}"
                    + (f"; unknown: {', '.join(map(str, unknown))}" if unknown else "")
                )
        if budget is not None and budget <= 0:
            problems.append(f"{where}budget: must be greater than zero")
        if retries is not None and not 0 <= retries <= 10:
            problems.append(f"{where}number_of_retries: must be between 0 and 10")
        if ttl is not None and ttl <= 0:
            problems.append(f"{where}sandbox.ttl_hours: must be greater than zero")
        if not problems:
            levels[name] = TaskLevel(tuple(models), float(budget), retries, ttl)  # type: ignore[arg-type]

    if problems:
        raise ValidationError(f"{SETTINGS_PATH} is not valid: " + "; ".join(problems))
    return AppSettings(app, enabled, owner, business, tech, open_tasks, float(monthly), levels)  # type: ignore[arg-type]


def touches_harness(diff: str) -> bool:
    """Whether a unified diff changes anything under the harness directory."""
    return any(
        line.startswith(("+++ ", "--- "))
        and line[4:].removeprefix("a/").removeprefix("b/").startswith(f"{HARNESS_DIR}/")
        for line in diff.splitlines()
    )
