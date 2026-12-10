"""Use cases of the integrations context.

Two sides, held by two different processes: the API manages connections and workflows and can
only write credentials; the workflow worker reads them and is the only one that calls out.
"""

from dataclasses import dataclass, replace
from typing import Any

from factory.contexts.integrations.domain.model import (
    CATALOG,
    CONDITIONS,
    TRIGGERS,
    Delivery,
    Integration,
    Kind,
    Step,
    StepResult,
    Workflow,
    render,
)
from factory.contexts.integrations.domain.ports import (
    Claims,
    Clock,
    ConnectorError,
    Connectors,
    DeliveryLog,
    IntegrationRepository,
    Requests,
    SecretReader,
    SecretWriter,
    TestRequests,
    WorkflowRepository,
)
from factory.contexts.shared.domain.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from factory.contexts.shared.domain.ids import new_id

TEST_INTEGRATION = "integration.test_requested"
TEST_WORKFLOW = "workflow.test_requested"
SAMPLE = {
    "title": "Test from the factory",
    "summary": "This is a test run. No request is behind it.",
    "stage": "release",
    "environment": "dev",
}


@dataclass(frozen=True)
class Actor:
    id: str
    is_admin: bool


def _administer(actor: Actor) -> None:
    if not actor.is_admin:
        raise ForbiddenError("only administrators can change integrations and workflows")


@dataclass(frozen=True)
class SaveIntegration:
    kind: str
    name: str
    settings: dict[str, str]
    enabled: bool = True


class IntegrationService:
    def __init__(
        self,
        integrations: IntegrationRepository,
        workflows: WorkflowRepository,
        secrets: SecretWriter,
        tests: TestRequests,
        clock: Clock,
        tenant: str,
    ) -> None:
        self._integrations, self._workflows, self._secrets = integrations, workflows, secrets
        self._tests, self._clock, self._tenant = tests, clock, tenant

    def catalog(self) -> list[Kind]:
        return list(CATALOG.values())

    def all(self) -> list[Integration]:
        return sorted(self._integrations.all(self._tenant), key=lambda i: i.name.lower())

    def create(self, actor: Actor, command: SaveIntegration) -> Integration:
        _administer(actor)
        kind = self._kind(command.kind)
        plain, secret = self._split(kind, command, new=True)
        integration = Integration(
            id=new_id("int"),
            tenant_id=self._tenant,
            kind=kind.key,
            name=self._name(command.name),
            settings=plain,
            enabled=command.enabled,
            created_by=actor.id,
            created_at=self._clock.now(),
        )
        if secret:
            self._secrets.put(integration.id, secret)
        self._integrations.save(integration)
        return integration

    def update(self, actor: Actor, integration_id: str, command: SaveIntegration) -> Integration:
        _administer(actor)
        current = self._get(integration_id)
        if command.kind != current.kind:
            raise ValidationError("the kind of an integration cannot be changed")
        plain, secret = self._split(self._kind(current.kind), command, new=False)
        if secret:
            # Credentials are write-only: a new value replaces the stored one, an empty field
            # keeps it. No kind has more than one secret, so there is nothing to merge.
            self._secrets.put(current.id, secret)
        updated = replace(
            current, name=self._name(command.name), settings=plain, enabled=command.enabled
        )
        self._integrations.save(updated)
        return updated

    def delete(self, actor: Actor, integration_id: str) -> None:
        _administer(actor)
        current = self._get(integration_id)
        users = sorted(
            w.name
            for w in self._workflows.all(self._tenant)
            if any(s.integration_id == current.id for s in w.steps)
        )
        if users:
            raise ConflictError(f"used by workflow(s): {', '.join(users)}")
        self._secrets.delete(current.id)
        self._integrations.delete(self._tenant, current.id)

    def test(self, actor: Actor, integration_id: str) -> None:
        """Asks the worker to run the integration's first action with sample content. The
        outcome appears as the integration's last status."""
        _administer(actor)
        current = self._get(integration_id)
        self._integrations.save(
            replace(current, last_status="testing", last_checked_at=self._clock.now())
        )
        self._tests.request(self._tenant, TEST_INTEGRATION, current.id, actor.id)

    def _get(self, integration_id: str) -> Integration:
        found = self._integrations.get(self._tenant, integration_id)
        if not found:
            raise NotFoundError(f"integration {integration_id} does not exist")
        return found

    @staticmethod
    def _kind(key: str) -> Kind:
        if key not in CATALOG:
            raise ValidationError(f"unknown kind of integration '{key}'")
        return CATALOG[key]

    @staticmethod
    def _name(name: str) -> str:
        if not name.strip():
            raise ValidationError("an integration needs a name")
        return name.strip()

    @staticmethod
    def _split(
        kind: Kind, command: SaveIntegration, *, new: bool
    ) -> tuple[dict[str, str], dict[str, str]]:
        plain: dict[str, str] = {}
        secret: dict[str, str] = {}
        for f in kind.settings:
            value = (command.settings.get(f.key) or "").strip()
            if f.secret:
                if value:
                    secret[f.key] = value
                elif f.required and new:
                    raise ValidationError(f"'{f.label}' is required")
                continue
            value = value or f.default
            if f.required and not value:
                raise ValidationError(f"'{f.label}' is required")
            if f.key.endswith("url") and not value.startswith(("https://", "http://")):
                raise ValidationError(f"'{f.label}' must be an http(s) URL")
            plain[f.key] = value
        return plain, secret


@dataclass(frozen=True)
class SaveWorkflow:
    name: str
    trigger: str
    conditions: dict[str, str]
    steps: list[Step]
    enabled: bool = True


class WorkflowService:
    def __init__(
        self,
        workflows: WorkflowRepository,
        integrations: IntegrationRepository,
        deliveries: DeliveryLog,
        tests: TestRequests,
        clock: Clock,
        tenant: str,
    ) -> None:
        self._workflows, self._integrations, self._deliveries = workflows, integrations, deliveries
        self._tests, self._clock, self._tenant = tests, clock, tenant

    def triggers(self) -> dict[str, str]:
        return dict(TRIGGERS)

    def all(self) -> list[Workflow]:
        return sorted(self._workflows.all(self._tenant), key=lambda w: w.name.lower())

    def deliveries(self, limit: int = 50) -> list[Delivery]:
        return self._deliveries.recent(self._tenant, limit)

    def create(self, actor: Actor, command: SaveWorkflow) -> Workflow:
        _administer(actor)
        workflow = Workflow(
            id=new_id("wf"),
            tenant_id=self._tenant,
            created_by=actor.id,
            created_at=self._clock.now(),
            **self._validated(command),
        )
        self._workflows.save(workflow)
        return workflow

    def update(self, actor: Actor, workflow_id: str, command: SaveWorkflow) -> Workflow:
        _administer(actor)
        updated = replace(self._get(workflow_id), **self._validated(command))
        self._workflows.save(updated)
        return updated

    def delete(self, actor: Actor, workflow_id: str) -> None:
        _administer(actor)
        self._workflows.delete(self._tenant, self._get(workflow_id).id)

    def test(self, actor: Actor, workflow_id: str) -> None:
        """Asks the worker to run the workflow once with a sample event. The outcome appears
        among the deliveries."""
        _administer(actor)
        self._tests.request(self._tenant, TEST_WORKFLOW, self._get(workflow_id).id, actor.id)

    def _get(self, workflow_id: str) -> Workflow:
        found = self._workflows.get(self._tenant, workflow_id)
        if not found:
            raise NotFoundError(f"workflow {workflow_id} does not exist")
        return found

    def _validated(self, command: SaveWorkflow) -> dict[str, Any]:
        if not command.name.strip():
            raise ValidationError("a workflow needs a name")
        if command.trigger not in TRIGGERS:
            raise ValidationError(f"unknown trigger '{command.trigger}'")
        unknown = set(command.conditions) - set(CONDITIONS)
        if unknown:
            raise ValidationError(f"unknown condition(s): {', '.join(sorted(unknown))}")
        if not command.steps:
            raise ValidationError("a workflow needs at least one step")
        steps: list[Step] = []
        for number, step in enumerate(command.steps, start=1):
            integration = self._integrations.get(self._tenant, step.integration_id)
            if not integration:
                raise ValidationError(f"step {number}: the integration does not exist")
            action = next(
                (a for a in CATALOG[integration.kind].actions if a.key == step.action), None
            )
            if not action:
                raise ValidationError(f"step {number}: {integration.name} cannot '{step.action}'")
            params = {
                f.key: (step.params.get(f.key) or "").strip() or f.default for f in action.fields
            }
            missing = [f.label for f in action.fields if f.required and not params[f.key]]
            if missing:
                raise ValidationError(f"step {number}: {', '.join(missing)} is required")
            steps.append(Step(integration.id, action.key, params))
        return {
            "name": command.name.strip(),
            "trigger": command.trigger,
            "conditions": {k: v.strip() for k, v in command.conditions.items() if v.strip()},
            "steps": steps,
            "enabled": command.enabled,
        }


class WorkflowRunner:
    """Runs on the workflow worker: turns factory events into calls on other systems."""

    def __init__(
        self,
        workflows: WorkflowRepository,
        integrations: IntegrationRepository,
        secrets: SecretReader,
        connectors: Connectors,
        deliveries: DeliveryLog,
        requests: Requests,
        claims: Claims,
        clock: Clock,
        tenant: str,
        gui_url: str = "",
    ) -> None:
        self._workflows, self._integrations, self._secrets = workflows, integrations, secrets
        self._connectors, self._deliveries, self._requests = connectors, deliveries, requests
        self._claims, self._clock = claims, clock
        self._tenant, self._gui_url = tenant, gui_url.rstrip("/")

    def handle(self, event_type: str, detail: dict[str, Any]) -> list[Delivery]:
        """Runs every enabled workflow the event matches, at most once per event.

        A step that fails is recorded and ends that workflow. It is not retried: the steps
        before it have already posted to other systems, and a redelivery would post twice."""
        data = detail.get("data") or {}
        event_id = str(detail.get("id") or "")
        if event_type == TEST_INTEGRATION:
            if self._claims.claim(f"integration-test:{event_id}"):
                self._test_integration(str(data.get("targetId", "")))
            return []
        if event_type == TEST_WORKFLOW:
            workflow = self._workflows.get(self._tenant, str(data.get("targetId", "")))
            if workflow and self._claims.claim(f"workflow-test:{event_id}"):
                return [self._run(workflow, workflow.trigger, {"data": dict(SAMPLE)})]
            return []
        return [
            self._run(workflow, event_type, detail)
            for workflow in self._workflows.all(self._tenant)
            if workflow.matches(event_type, data)
            and self._claims.claim(f"workflow:{workflow.id}:{event_id}")
        ]

    def _test_integration(self, integration_id: str) -> None:
        integration = self._integrations.get(self._tenant, integration_id)
        if not integration:
            return
        action = CATALOG[integration.kind].actions[0]
        sample = {**SAMPLE, "type": "test", "useCaseId": "", "url": self._gui_url}
        # A mail test goes to the mailbox it is sent from.
        fallback = {"to": integration.settings.get("sender", "")}
        params = {
            f.key: render(f.default, sample) or fallback.get(f.key) or SAMPLE["title"]
            for f in action.fields
        }
        result = self._step(integration, action.key, params)
        status = ("ok: " if result.ok else "failed: ") + result.detail
        self._integrations.save(
            replace(integration, last_status=status, last_checked_at=self._clock.now())
        )

    def _run(self, workflow: Workflow, event_type: str, detail: dict[str, Any]) -> Delivery:
        use_case_id = str(detail.get("useCaseId") or "")
        scalars = {
            key: value
            for key, value in (detail.get("data") or {}).items()
            if isinstance(value, str | int | float | bool)
        }
        context = {
            "title": self._requests.title(use_case_id) if use_case_id else "",
            # Monitored messages and transcripts carry their content as `text`.
            "summary": str((detail.get("data") or {}).get("text", "")),
            **scalars,
            "type": event_type,
            "useCaseId": use_case_id,
            "url": f"{self._gui_url}/#/usecases/{use_case_id}" if use_case_id else self._gui_url,
        }
        results: list[StepResult] = []
        for step in workflow.steps:
            integration = self._integrations.get(self._tenant, step.integration_id)
            if not integration or not integration.enabled:
                results.append(
                    StepResult(
                        step.integration_id,
                        step.action,
                        False,
                        "the integration is missing or disabled",
                    )
                )
                break
            params = {key: render(value, context) for key, value in step.params.items()}
            if integration.kind == "webhook":
                params |= {"event": event_type, "useCaseId": use_case_id, "url": context["url"]}
            results.append(self._step(integration, step.action, params))
            if not results[-1].ok:
                break
        delivery = Delivery(
            id=new_id("dlv"),
            tenant_id=self._tenant,
            workflow_id=workflow.id,
            workflow_name=workflow.name,
            event_type=event_type,
            use_case_id=use_case_id,
            at=self._clock.now(),
            steps=tuple(results),
        )
        self._deliveries.record(delivery)
        return delivery

    def _step(self, integration: Integration, action: str, params: dict[str, str]) -> StepResult:
        try:
            detail = self._connectors.run(
                integration.kind,
                action,
                integration.settings,
                self._secrets.get(integration.id),
                params,
            )
        except ConnectorError as error:
            return StepResult(integration.name, action, False, str(error))
        return StepResult(integration.name, action, True, detail)
