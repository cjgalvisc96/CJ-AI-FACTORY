from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header

from factory.contexts.governance.domain.model import Decision, GateContext, Principal
from factory.contexts.shared.domain.errors import ForbiddenError, ValidationError
from factory.contexts.shared.domain.stages import FACTORY_ENVIRONMENT, Stage
from factory.contexts.usecases.application.metrics import compute_kpis, request_costs
from factory.contexts.usecases.application.service import SubmitUseCase
from factory.presentation.api import schemas
from factory.presentation.api.deps import ApiDeps
from factory.presentation.api.v1 import integrations


def build_router(deps: ApiDeps) -> APIRouter:
    router = APIRouter()

    def principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise ForbiddenError("a bearer token is required")
        return deps.authenticate(authorization[7:])

    # --- session ----------------------------------------------------------------------------

    @router.post("/auth/login")
    def login(body: schemas.LoginRequest) -> dict[str, Any]:
        return deps.login(body.email, body.password)

    @router.get("/me")
    def me(user: Principal = Depends(principal)) -> dict[str, Any]:
        return {
            "id": user.id,
            "groups": sorted(user.groups),
            "admin": user.is_admin,
            "environment": deps.environment,
        }

    # --- use cases --------------------------------------------------------------------------

    @router.get("/usecases")
    def list_use_cases(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [schemas.use_case(u) for u in deps.use_cases.list(deps.tenant)]

    @router.post("/usecases", status_code=202)
    def submit(body: schemas.SubmitRequest, user: Principal = Depends(principal)) -> dict[str, str]:
        project = deps.projects.get(body.project or deps.projects.names()[0])
        unknown = set(body.environments or []) - set(project.environments)
        if unknown:
            raise ValidationError(
                f"unknown environment(s) for {project.name}: {', '.join(sorted(unknown))}"
            )
        use_case_id = deps.use_cases.request(
            SubmitUseCase(
                tenant_id=deps.tenant,
                title=body.title,
                description=body.description,
                source="gui",
                requester=user.id,
                project=project.name,
                environments=body.environments or list(project.environments),
            )
        )
        return {"id": use_case_id}

    @router.get("/usecases/{use_case_id}")
    def get_use_case(use_case_id: str, user: Principal = Depends(principal)) -> dict[str, Any]:
        view = deps.use_cases.view(use_case_id)
        return {
            **schemas.use_case(view.use_case),
            "runs": [schemas.run(r) for r in view.runs],
            "timeline": [schemas.entry(e) for e in view.timeline],
            "gates": [schemas.gate(g) for g in deps.governance.history(use_case_id)],
        }

    @router.post("/usecases/{use_case_id}/feedback")
    def feedback(
        use_case_id: str, body: schemas.FeedbackRequest, user: Principal = Depends(principal)
    ) -> dict[str, str]:
        return {
            "result": deps.governance.feedback(
                use_case_id, user, body.kind, body.text, body.targetStage
            )
        }

    # --- approvals --------------------------------------------------------------------------

    @router.get("/approvals")
    def approvals(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [
            {**schemas.gate(g), "canDecide": deps.policy.can_approve(user, g.context)}
            for g in deps.governance.pending(deps.tenant)
        ]

    @router.post("/approvals/{gate_id}/decision")
    def decide(
        gate_id: str, body: schemas.DecisionRequest, user: Principal = Depends(principal)
    ) -> dict[str, Any]:
        return schemas.gate(
            deps.governance.decide(
                gate_id, user, Decision(body.decision), body.feedback, body.targetStage
            )
        )

    # --- environments and findings ----------------------------------------------------------

    @router.get("/environments")
    def environments(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        rows = []
        for name in deps.projects.names():
            project = deps.projects.get(name)
            history = deps.ledger.list(name)
            for target in project.environments.values():
                deployed = [d for d in history if d.environment == target.name]
                rows.append(
                    {
                        "project": name,
                        "environment": target.name,
                        "application": target.application,
                        "healthUrl": target.health_url,
                        "consoleUrl": target.console_url,
                        "current": _deployment(deployed[0]) if deployed else None,
                        "history": [_deployment(d) for d in deployed[:10]],
                    }
                )
        return rows

    @router.get("/findings")
    def findings(user: Principal = Depends(principal)) -> list[dict[str, Any]]:
        return [
            {
                "id": f.id,
                "source": f.source,
                "severity": f.severity,
                "category": f.category,
                "title": f.title,
                "summary": f.summary,
                "project": f.project,
                "environment": f.environment,
                "at": f.at.isoformat(),
                "actionable": f.actionable,
                "correlatedUseCase": f.correlated_use_case,
                "correlatedDigest": f.correlated_digest,
                "useCaseId": f.use_case_id,
            }
            for f in deps.findings.list(deps.tenant)
        ]

    # --- autonomy, policies, kill switch ----------------------------------------------------

    @router.get("/autonomy")
    def autonomy(user: Principal = Depends(principal)) -> dict[str, Any]:
        kill_switch = deps.governance.kill_switch()
        cells = [
            (stage.value, FACTORY_ENVIRONMENT) for stage in Stage if stage is not Stage.RELEASE
        ]
        names = {e for name in deps.projects.names() for e in deps.projects.get(name).environments}
        cells += [(Stage.RELEASE.value, e) for e in sorted(names)]
        return {
            "killSwitch": kill_switch,
            "matrix": [
                {
                    "stage": s,
                    "environment": e,
                    "mode": deps.policy.mode(GateContext(s, e, kill_switch=kill_switch)).value,
                }
                for s, e in cells
            ],
        }

    @router.get("/policies")
    def policies(user: Principal = Depends(principal)) -> list[dict[str, str]]:
        return [
            {"id": p.id, "description": p.description, "statement": p.statement}
            for p in deps.governance.list_policies()
        ]

    @router.put("/policies/{policy_id}")
    def update_policy(
        policy_id: str, body: schemas.PolicyRequest, user: Principal = Depends(principal)
    ) -> dict[str, str]:
        deps.governance.update_policy(user, policy_id, body.statement)
        return {"id": policy_id}

    @router.put("/admin/kill-switch")
    def kill_switch(
        body: schemas.KillSwitchRequest, user: Principal = Depends(principal)
    ) -> dict[str, bool]:
        deps.governance.set_kill_switch(user, body.on)
        return {"on": body.on}

    # --- metrics ----------------------------------------------------------------------------

    @router.get("/metrics/summary")
    def summary(user: Principal = Depends(principal)) -> dict[str, Any]:
        use_cases = deps.use_cases.list(deps.tenant, 500)
        runs = {u.id: deps.use_cases.view(u.id).runs for u in use_cases}
        kpis = compute_kpis(use_cases, runs)
        return {
            "kpis": {
                "total": kpis.total,
                "byStatus": kpis.by_status,
                "leadTimeSecondsAvg": kpis.lead_time_seconds_avg,
                "stageSecondsAvg": kpis.stage_seconds_avg,
                "firstPassImplementRate": kpis.first_pass_implement_rate,
                "reworkRate": kpis.rework_rate,
                "changeFailureRate": kpis.change_failure_rate,
                "tokensPerUseCaseAvg": kpis.tokens_per_use_case_avg,
                "waitingForApproval": kpis.waiting_for_approval,
            },
            "tokens": deps.token_totals(),
            "currency": deps.currency,
            "requests": [
                {
                    "useCaseId": r.use_case_id,
                    "title": r.title,
                    "status": r.status,
                    "cost": r.cost,
                    "models": [
                        {
                            "model": m.model,
                            "tokensIn": m.tokens_in,
                            "tokensOut": m.tokens_out,
                            "calls": m.calls,
                            "cost": m.cost,
                        }
                        for m in r.models
                    ],
                }
                for r in request_costs(use_cases, deps.usage_by_request(), deps.model_prices or {})
            ],
            "queues": deps.queue_depths(),
        }

    router.include_router(integrations.build_router(deps, principal))
    return router


def _deployment(d: Any) -> dict[str, Any]:
    return {
        "digest": d.digest,
        "useCaseId": d.use_case_id,
        "commit": d.commit,
        "at": d.at.isoformat(),
    }
