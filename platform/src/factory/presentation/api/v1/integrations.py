"""Integrations (connections to other systems) and the workflows that run over them."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends

from factory.contexts.governance.domain.model import Principal
from factory.contexts.integrations.application.service import (
    Actor,
    SaveIntegration,
    SaveWorkflow,
)
from factory.contexts.integrations.domain.model import (
    CONDITIONS,
    Delivery,
    Integration,
    Kind,
    Step,
    Workflow,
)
from factory.presentation.api import schemas
from factory.presentation.api.deps import ApiDeps


def _actor(user: Principal) -> Actor:
    return Actor(user.id, user.is_admin)


def _kind(kind: Kind, channels_url: str) -> dict[str, Any]:
    inbound = f"{channels_url}/channels/{kind.inbound}" if kind.inbound and channels_url else ""
    return {
        "key": kind.key,
        "label": kind.label,
        "description": kind.description,
        "settings": [asdict(f) for f in kind.settings],
        "actions": [
            {"key": a.key, "label": a.label, "fields": [asdict(f) for f in a.fields]}
            for a in kind.actions
        ],
        "inboundUrl": inbound,
        "monitorUrl": f"{inbound}/messages" if inbound else "",
        "recordingsUrl": f"{inbound}/recordings" if inbound else "",
    }


def _integration(i: Integration) -> dict[str, Any]:
    return {
        "id": i.id,
        "kind": i.kind,
        "name": i.name,
        "settings": i.settings,
        "enabled": i.enabled,
        "createdBy": i.created_by,
        "createdAt": i.created_at.isoformat(),
        "lastStatus": i.last_status,
        "lastCheckedAt": i.last_checked_at.isoformat() if i.last_checked_at else None,
    }


def _workflow(w: Workflow) -> dict[str, Any]:
    return {
        "id": w.id,
        "name": w.name,
        "trigger": w.trigger,
        "conditions": w.conditions,
        "steps": [
            {"integrationId": s.integration_id, "action": s.action, "params": s.params}
            for s in w.steps
        ],
        "enabled": w.enabled,
        "createdBy": w.created_by,
        "createdAt": w.created_at.isoformat(),
    }


def _delivery(d: Delivery) -> dict[str, Any]:
    return {
        "id": d.id,
        "workflowId": d.workflow_id,
        "workflowName": d.workflow_name,
        "eventType": d.event_type,
        "useCaseId": d.use_case_id,
        "at": d.at.isoformat(),
        "ok": d.ok,
        "steps": [asdict(s) for s in d.steps],
    }


def _save_workflow(body: schemas.WorkflowRequest) -> SaveWorkflow:
    return SaveWorkflow(
        name=body.name,
        trigger=body.trigger,
        conditions=body.conditions,
        steps=[Step(s.integrationId, s.action, s.params) for s in body.steps],
        enabled=body.enabled,
    )


def build_router(deps: ApiDeps, principal: Callable[..., Principal]) -> APIRouter:
    router = APIRouter()
    integrations, workflows = deps.integrations, deps.workflows

    @router.get("/integrations/catalog")
    def catalog(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [_kind(kind, deps.channels_url) for kind in integrations.catalog()]

    @router.get("/integrations")
    def list_integrations(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [_integration(i) for i in integrations.all()]

    @router.post("/integrations", status_code=201)
    def create_integration(
        body: schemas.IntegrationRequest, user: Principal = Depends(principal)
    ) -> dict[str, Any]:
        command = SaveIntegration(body.kind, body.name, body.settings, body.enabled)
        return _integration(integrations.create(_actor(user), command))

    @router.put("/integrations/{integration_id}")
    def update_integration(
        integration_id: str, body: schemas.IntegrationRequest, user: Principal = Depends(principal)
    ) -> dict[str, Any]:
        command = SaveIntegration(body.kind, body.name, body.settings, body.enabled)
        return _integration(integrations.update(_actor(user), integration_id, command))

    @router.delete("/integrations/{integration_id}", status_code=204)
    def delete_integration(integration_id: str, user: Principal = Depends(principal)) -> None:
        integrations.delete(_actor(user), integration_id)

    @router.post("/integrations/{integration_id}/test", status_code=202)
    def test_integration(
        integration_id: str, user: Principal = Depends(principal)
    ) -> dict[str, str]:
        integrations.test(_actor(user), integration_id)
        return {"status": "testing"}

    @router.get("/workflows/triggers")
    def triggers(user: Principal = Depends(principal)) -> dict[str, Any]:
        return {
            "triggers": [{"key": k, "label": v} for k, v in workflows.triggers().items()],
            "conditions": list(CONDITIONS),
        }

    @router.get("/workflows")
    def list_workflows(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [_workflow(w) for w in workflows.all()]

    @router.post("/workflows", status_code=201)
    def create_workflow(
        body: schemas.WorkflowRequest, user: Principal = Depends(principal)
    ) -> dict[str, Any]:
        return _workflow(workflows.create(_actor(user), _save_workflow(body)))

    @router.put("/workflows/{workflow_id}")
    def update_workflow(
        workflow_id: str, body: schemas.WorkflowRequest, user: Principal = Depends(principal)
    ) -> dict[str, Any]:
        return _workflow(workflows.update(_actor(user), workflow_id, _save_workflow(body)))

    @router.delete("/workflows/{workflow_id}", status_code=204)
    def delete_workflow(workflow_id: str, user: Principal = Depends(principal)) -> None:
        workflows.delete(_actor(user), workflow_id)

    @router.post("/workflows/{workflow_id}/test", status_code=202)
    def test_workflow(workflow_id: str, user: Principal = Depends(principal)) -> dict[str, str]:
        workflows.test(_actor(user), workflow_id)
        return {"status": "testing"}

    @router.get("/workflows/deliveries")
    def deliveries(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [_delivery(d) for d in workflows.deliveries()]

    return router
