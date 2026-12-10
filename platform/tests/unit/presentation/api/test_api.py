import re
from datetime import timedelta

import pytest

from factory.contexts.agents.domain.model import DeploymentRecord, Finding
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.usecases.domain.model import RunStatus, Status
from tests.support.builders import DIGEST, OTHER_DIGEST, TENANT
from tests.support.shared import T0
from tests.unit.presentation.api.conftest import ADMIN, ANA, GUEST, ApiWorld

PROTECTED = [
    ("GET", "/api/v1/me"),
    ("GET", "/api/v1/usecases"),
    ("POST", "/api/v1/usecases"),
    ("GET", "/api/v1/usecases/uc-1"),
    ("POST", "/api/v1/usecases/uc-1/feedback"),
    ("GET", "/api/v1/approvals"),
    ("POST", "/api/v1/approvals/gate-1/decision"),
    ("GET", "/api/v1/environments"),
    ("GET", "/api/v1/findings"),
    ("GET", "/api/v1/autonomy"),
    ("GET", "/api/v1/policies"),
    ("PUT", "/api/v1/policies/release-prod"),
    ("PUT", "/api/v1/admin/kill-switch"),
    ("GET", "/api/v1/metrics/summary"),
    ("GET", "/api/v1/integrations/catalog"),
    ("GET", "/api/v1/integrations"),
    ("POST", "/api/v1/integrations"),
    ("PUT", "/api/v1/integrations/int-1"),
    ("DELETE", "/api/v1/integrations/int-1"),
    ("POST", "/api/v1/integrations/int-1/test"),
    ("GET", "/api/v1/workflows/triggers"),
    ("GET", "/api/v1/workflows"),
    ("POST", "/api/v1/workflows"),
    ("PUT", "/api/v1/workflows/wf-1"),
    ("DELETE", "/api/v1/workflows/wf-1"),
    ("POST", "/api/v1/workflows/wf-1/test"),
    ("GET", "/api/v1/workflows/deliveries"),
]
BODIES = {
    "/api/v1/usecases": {"title": "Add export"},
    "/api/v1/usecases/uc-1/feedback": {"kind": "comment", "text": "hi"},
    "/api/v1/approvals/gate-1/decision": {"decision": "approved"},
    "/api/v1/policies/release-prod": {"statement": "permit;"},
    "/api/v1/admin/kill-switch": {"on": True},
}


def error(response):
    body = response.json()
    return response.status_code, body["error"]


def observed_requests(client):
    pattern = r'factory_api_request_seconds_count\{route="[^"]*/usecases/\{use_case_id\}"\} (\S+)'
    found = re.search(pattern, client.get("/metrics").text)
    return float(found.group(1)) if found else 0.0


class TestAuthentication:
    @pytest.mark.parametrize(("method", "path"), PROTECTED)
    @pytest.mark.parametrize(
        "headers",
        [{}, {"Authorization": "Basic YW5hOnB3"}, {"Authorization": "Bearer forged"}],
        ids=["no header", "wrong scheme", "unknown token"],
    )
    def test_every_route_needs_a_valid_bearer_token(self, world, client, method, path, headers):
        world.start()

        response = client.request(method, path, json=BODIES.get(path), headers=headers)

        assert error(response) == (403, "ForbiddenError")
        assert world.events.events == []
        assert world.governance.kill_switch() is False

    def test_the_scheme_is_case_insensitive(self, client):
        response = client.get("/api/v1/me", headers={"Authorization": "bearer ana-token"})

        assert response.status_code == 200

    def test_me_describes_the_caller(self, client):
        assert client.get("/api/v1/me", headers=ANA).json() == {
            "id": "ana",
            "groups": ["approvers"],
            "admin": False,
            "environment": "test",
        }
        assert client.get("/api/v1/me", headers=ADMIN).json()["admin"] is True


class TestLogin:
    def test_returns_the_tokens_of_the_identity_provider(self, client):
        response = client.post(
            "/api/v1/auth/login", json={"email": "ana@x.test", "password": "correct"}
        )

        assert response.status_code == 200
        assert response.json() == {"accessToken": "ana-token", "idToken": None, "expiresIn": 3600}

    def test_wrong_credentials_are_forbidden(self, client):
        response = client.post("/api/v1/auth/login", json={"email": "ana@x.test", "password": "x"})

        assert error(response) == (403, "ForbiddenError")
        assert response.json()["message"] == "wrong e-mail or password"

    def test_an_incomplete_body_is_unprocessable(self, client):
        assert client.post("/api/v1/auth/login", json={"email": "ana@x.test"}).status_code == 422

    def test_other_domain_errors_are_bad_requests(self, client):
        response = client.post(
            "/api/v1/auth/login", json={"email": "down@x.test", "password": "correct"}
        )

        assert error(response) == (400, "RetryableError")


class TestSubmit:
    def test_accepts_the_request_and_announces_it(self, world, client):
        body = {
            "title": "Add export",
            "description": "as CSV",
            "project": "billing",
            "environments": ["staging"],
        }

        response = client.post("/api/v1/usecases", json=body, headers=ANA)

        assert response.status_code == 202
        use_case_id = response.json()["id"]
        (event,) = world.events.of_type("usecase.requested")
        assert (event.use_case_id, event.tenant_id) == (use_case_id, TENANT)
        assert event.data == {
            "title": "Add export",
            "description": "as CSV",
            "source": "gui",
            "requester": "ana",
            "project": "billing",
            "environments": ["staging"],
        }

    def test_defaults_to_the_first_project_and_all_its_environments(self, world, client):
        client.post("/api/v1/usecases", json={"title": "Add export"}, headers=ANA)

        data = world.events.events[0].data
        assert (data["project"], data["environments"], data["description"]) == (
            "shop",
            ["dev", "prod"],
            "",
        )

    def test_an_environment_the_project_does_not_have_is_refused(self, world, client):
        body = {"title": "Add export", "project": "shop", "environments": ["dev", "mars", "eu"]}

        response = client.post("/api/v1/usecases", json=body, headers=ANA)

        assert error(response) == (422, "ValidationError")
        assert response.json()["message"] == "unknown environment(s) for shop: eu, mars"
        assert world.events.events == []

    def test_an_unknown_project_is_not_found(self, world, client):
        response = client.post(
            "/api/v1/usecases", json={"title": "Add export", "project": "nope"}, headers=ANA
        )

        assert error(response) == (404, "NotFoundError")
        assert world.events.events == []

    @pytest.mark.parametrize("body", [{}, {"title": ""}, {"title": "x" * 201}])
    def test_an_invalid_title_is_unprocessable(self, world, client, body):
        assert client.post("/api/v1/usecases", json=body, headers=ANA).status_code == 422
        assert world.events.events == []


class TestReadUseCases:
    def test_lists_the_tenants_use_cases(self, world, client):
        world.start("uc-1")
        world.start("uc-2", title="Second")
        world.start("uc-x", tenant_id="globex")

        rows = client.get("/api/v1/usecases", headers=ANA).json()

        assert {r["id"] for r in rows} == {"uc-1", "uc-2"}
        first = next(r for r in rows if r["id"] == "uc-1")
        assert first == {
            "id": "uc-1",
            "title": "Add CSV export",
            "description": "Customers want to export orders as CSV.",
            "source": "gui",
            "requester": "ana",
            "project": "shop",
            "environments": ["dev", "prod"],
            "status": "RECEIVED",
            "stage": None,
            "environment": None,
            "waitingForApproval": False,
            "needsHuman": False,
            "infraTouching": False,
            "securityTouching": False,
            "guardrailTripped": False,
            "links": {},
            "facts": {},
            "tokensUsed": 0,
            "createdAt": T0.isoformat(),
            "updatedAt": T0.isoformat(),
        }

    def test_shows_one_use_case_with_runs_timeline_and_gates(self, world, client):
        world.start()
        gate_id = world.open_gate(stage="spec")
        world.clock.advance(60)
        world.use_cases.begin_stage("uc-1", Stage.IMPLEMENT, "factory", "t2")

        body = client.get("/api/v1/usecases/uc-1", headers=GUEST).json()

        assert (body["id"], body["status"], body["stage"]) == ("uc-1", "IMPLEMENTING", "implement")
        finished, running = body["runs"]
        assert finished == {
            "stage": "spec",
            "environment": "factory",
            "attempt": 1,
            "status": "SUCCEEDED",
            "summary": "spec done",
            "output": {},
            "startedAt": T0.isoformat(),
            "endedAt": T0.isoformat(),
        }
        assert (running["status"], running["endedAt"]) == ("RUNNING", None)
        assert [e["kind"] for e in body["timeline"]] == [
            "usecase.received",
            "stage.started",
            "stage.succeeded",
            "gate.pending",
            "stage.started",
        ]
        assert body["timeline"][0] == {
            "at": T0.isoformat(),
            "kind": "usecase.received",
            "actor": "ana",
            "message": "Received from gui",
            "data": {},
        }
        (gate,) = body["gates"]
        assert gate == {
            "id": gate_id,
            "useCaseId": "uc-1",
            "title": "Add CSV export",
            "stage": "spec",
            "environment": "factory",
            "mode": "APPROVAL",
            "status": "PENDING",
            "context": {
                "stage": "spec",
                "environment": "factory",
                "infra_touching": False,
                "security_touching": False,
                "needs_human": False,
                "guardrail_tripped": False,
                "kill_switch": False,
            },
            "summary": {"status": "ok"},
            "decidedBy": None,
            "decidedAt": None,
            "feedback": "",
            "targetStage": None,
            "createdAt": T0.isoformat(),
        }

    def test_an_unknown_use_case_is_not_found(self, client):
        response = client.get("/api/v1/usecases/uc-nope", headers=ANA)

        assert error(response) == (404, "NotFoundError")
        assert response.json()["message"] == "use case uc-nope not found"


class TestFeedback:
    def post(self, client, body, headers=ANA, use_case_id="uc-1"):
        return client.post(f"/api/v1/usecases/{use_case_id}/feedback", json=body, headers=headers)

    def test_a_comment_is_noted(self, world, client):
        world.start()

        response = self.post(client, {"kind": "comment", "text": "Nice"}, headers=GUEST)

        assert (response.status_code, response.json()) == (200, {"result": "noted"})
        entry = world.use_cases.view("uc-1").timeline[-1]
        assert (entry.kind, entry.actor, entry.message) == ("feedback.comment", "guest", "Nice")

    def test_rework_interrupts_a_running_stage(self, world, client):
        world.start()
        world.use_cases.begin_stage("uc-1", Stage.IMPLEMENT, "factory", "run-token")

        response = self.post(client, {"kind": "rework", "text": "Wrong", "targetStage": "spec"})

        assert response.json() == {"result": "interrupted"}
        assert world.callback.failed == [("run-token", "Factory.Interrupted", "Wrong")]
        assert world.use_cases.view("uc-1").runs[0].status is RunStatus.INTERRUPTED

    def test_feedback_decides_a_waiting_gate(self, world, client):
        world.start()
        gate_id = world.open_gate(stage="verify")

        response = self.post(client, {"kind": "rejected", "text": "Not needed any more"})

        assert response.json() == {"result": "gate-decided"}
        assert world.governance.history("uc-1")[0].status.value == "REJECTED"
        assert world.callback.succeeded[0][0] == "gate-uc-1-verify-factory"
        assert gate_id == world.governance.history("uc-1")[0].id

    def test_nothing_to_interrupt_is_a_conflict(self, world, client):
        world.start()

        response = self.post(client, {"kind": "rejected", "text": "Stop"})

        assert error(response) == (409, "ConflictError")

    def test_interrupting_without_permission_is_forbidden(self, world, client):
        world.start()
        world.use_cases.begin_stage("uc-1", Stage.IMPLEMENT, "factory", "run-token")

        response = self.post(client, {"kind": "rejected", "text": "Stop"}, headers=GUEST)

        assert error(response) == (403, "ForbiddenError")
        assert world.callback.failed == []

    def test_an_invalid_rework_target_is_unprocessable(self, world, client):
        world.start()
        world.use_cases.begin_stage("uc-1", Stage.IMPLEMENT, "factory", "run-token")

        response = self.post(client, {"kind": "rework", "text": "Back", "targetStage": "prod"})

        assert error(response) == (422, "ValidationError")
        assert world.callback.failed == []

    def test_an_unknown_use_case_is_not_found(self, client):
        response = self.post(client, {"kind": "comment", "text": "hi"}, use_case_id="uc-nope")

        assert error(response) == (404, "NotFoundError")

    @pytest.mark.parametrize(
        "body", [{"kind": "approved", "text": "ok"}, {"kind": "comment", "text": ""}, {"text": "x"}]
    )
    def test_invalid_bodies_are_unprocessable(self, world, client, body):
        world.start()

        assert self.post(client, body).status_code == 422


class TestApprovals:
    def test_inbox_lists_pending_gates_and_whether_the_caller_may_decide(self, world, client):
        world.start("uc-1")
        world.start("uc-2")
        gate_id = world.open_gate("uc-1", "spec")
        world.open_gate("uc-2", "intake")

        for_ana = client.get("/api/v1/approvals", headers=ANA).json()
        for_guest = client.get("/api/v1/approvals", headers=GUEST).json()

        assert [(g["id"], g["useCaseId"], g["canDecide"]) for g in for_ana] == [
            (gate_id, "uc-1", True)
        ]
        assert [g["canDecide"] for g in for_guest] == [False]

    def test_approving_releases_the_workflow(self, world, client):
        world.start()
        gate_id = world.open_gate()
        world.clock.advance(30)

        response = client.post(
            f"/api/v1/approvals/{gate_id}/decision",
            json={"decision": "approved", "feedback": "Ship it"},
            headers=ANA,
        )

        assert response.status_code == 200
        body = response.json()
        assert (body["status"], body["decidedBy"], body["feedback"]) == (
            "APPROVED",
            "ana",
            "Ship it",
        )
        assert body["decidedAt"] == (T0 + timedelta(seconds=30)).isoformat()
        assert world.callback.succeeded == [
            (
                "gate-uc-1-spec-factory",
                {"decision": "approved", "actor": "ana", "mode": "APPROVAL", "feedback": "Ship it"},
            )
        ]
        assert client.get("/api/v1/approvals", headers=ANA).json() == []
        assert not world.use_cases.get("uc-1").waiting_for_approval

    def test_rework_names_the_stage_to_go_back_to(self, world, client):
        world.start()
        gate_id = world.open_gate(stage="verify")

        response = client.post(
            f"/api/v1/approvals/{gate_id}/decision",
            json={"decision": "rework", "feedback": "Redo", "targetStage": "spec"},
            headers=ANA,
        )

        assert (response.json()["status"], response.json()["targetStage"]) == ("REWORK", "spec")
        assert world.callback.succeeded[0][1]["targetStage"] == "spec"

    def test_deciding_without_permission_is_forbidden(self, world, client):
        world.start()
        gate_id = world.open_gate()

        response = client.post(
            f"/api/v1/approvals/{gate_id}/decision", json={"decision": "approved"}, headers=GUEST
        )

        assert error(response) == (403, "ForbiddenError")
        assert world.callback.succeeded == []

    def test_an_unknown_gate_is_not_found(self, client):
        response = client.post(
            "/api/v1/approvals/gate-nope/decision", json={"decision": "approved"}, headers=ANA
        )

        assert error(response) == (404, "NotFoundError")

    def test_deciding_twice_is_a_conflict(self, world, client):
        world.start()
        gate_id = world.open_gate()
        url = f"/api/v1/approvals/{gate_id}/decision"
        client.post(url, json={"decision": "approved"}, headers=ANA)

        response = client.post(url, json={"decision": "rejected"}, headers=ANA)

        assert error(response) == (409, "ConflictError")
        assert len(world.callback.succeeded) == 1

    def test_an_invalid_rework_target_is_unprocessable(self, world, client):
        world.start()
        gate_id = world.open_gate()

        response = client.post(
            f"/api/v1/approvals/{gate_id}/decision",
            json={"decision": "rework", "targetStage": "production"},
            headers=ANA,
        )

        assert error(response) == (422, "ValidationError")
        assert world.governance.history("uc-1")[0].status.value == "PENDING"

    def test_an_unknown_decision_is_unprocessable(self, world, client):
        world.start()
        gate_id = world.open_gate()

        response = client.post(
            f"/api/v1/approvals/{gate_id}/decision", json={"decision": "maybe"}, headers=ANA
        )

        assert response.status_code == 422


class TestEnvironments:
    def test_every_environment_of_every_project_is_listed(self, client):
        rows = client.get("/api/v1/environments", headers=ANA).json()

        assert [(r["project"], r["environment"]) for r in rows] == [
            ("shop", "dev"),
            ("shop", "prod"),
            ("billing", "staging"),
        ]
        assert rows[0] == {
            "project": "shop",
            "environment": "dev",
            "application": "shop-dev",
            "healthUrl": "https://dev.shop.test/healthz",
            "consoleUrl": "https://argo.test/applications/shop-dev",
            "current": None,
            "history": [],
        }

    def test_deployments_show_the_current_one_and_recent_history(self, world, client):
        for n in range(12):
            world.ledger.record(
                DeploymentRecord(
                    "shop", "dev", DIGEST, f"uc-{n}", f"commit-{n}", T0 + timedelta(hours=n)
                )
            )
        world.ledger.record(DeploymentRecord("shop", "prod", OTHER_DIGEST, "uc-0", "commit-0", T0))

        dev, prod, staging = client.get("/api/v1/environments", headers=ANA).json()

        assert dev["current"] == {
            "digest": DIGEST,
            "useCaseId": "uc-11",
            "commit": "commit-11",
            "at": (T0 + timedelta(hours=11)).isoformat(),
        }
        assert [d["useCaseId"] for d in dev["history"]] == [f"uc-{n}" for n in range(11, 1, -1)]
        assert prod["current"]["digest"] == OTHER_DIGEST
        assert len(prod["history"]) == 1
        assert staging["current"] is None


def test_findings_are_listed_for_the_tenant(world, client):
    finding = Finding(
        id="fnd-1",
        tenant_id=TENANT,
        source="guardduty",
        severity="high",
        category="security",
        title="Unusual API call",
        summary="From a new region",
        project="shop",
        environment="prod",
        at=T0,
        actionable=True,
        correlated_use_case="uc-41",
        correlated_digest=DIGEST,
        use_case_id="uc-50",
    )
    world.findings.save(finding)
    world.findings.save(Finding(**(finding.__dict__ | {"id": "fnd-x", "tenant_id": "globex"})))

    assert client.get("/api/v1/findings", headers=ANA).json() == [
        {
            "id": "fnd-1",
            "source": "guardduty",
            "severity": "high",
            "category": "security",
            "title": "Unusual API call",
            "summary": "From a new region",
            "project": "shop",
            "environment": "prod",
            "at": T0.isoformat(),
            "actionable": True,
            "correlatedUseCase": "uc-41",
            "correlatedDigest": DIGEST,
            "useCaseId": "uc-50",
        }
    ]


class TestAutonomyAndAdministration:
    def test_the_matrix_covers_factory_stages_and_release_per_environment(self, client):
        body = client.get("/api/v1/autonomy", headers=GUEST).json()

        assert body["killSwitch"] is False
        assert [(c["stage"], c["environment"], c["mode"]) for c in body["matrix"]] == [
            ("intake", "factory", "AUTO"),
            ("spec", "factory", "APPROVAL"),
            ("implement", "factory", "APPROVAL"),
            ("verify", "factory", "APPROVAL"),
            ("release", "dev", "APPROVAL"),
            ("release", "prod", "APPROVAL"),
            ("release", "staging", "APPROVAL"),
        ]

    def test_admins_flip_the_kill_switch_which_disables_everything(self, client):
        response = client.put("/api/v1/admin/kill-switch", json={"on": True}, headers=ADMIN)

        assert (response.status_code, response.json()) == (200, {"on": True})
        body = client.get("/api/v1/autonomy", headers=ANA).json()
        assert body["killSwitch"] is True
        assert {c["mode"] for c in body["matrix"]} == {"DISABLED"}

        client.put("/api/v1/admin/kill-switch", json={"on": False}, headers=ADMIN)
        assert client.get("/api/v1/autonomy", headers=ANA).json()["killSwitch"] is False

    def test_the_kill_switch_is_for_admins_only(self, world, client):
        response = client.put("/api/v1/admin/kill-switch", json={"on": True}, headers=ANA)

        assert error(response) == (403, "ForbiddenError")
        assert world.governance.kill_switch() is False

    def test_the_kill_switch_needs_a_boolean(self, client):
        response = client.put("/api/v1/admin/kill-switch", json={"on": "maybe"}, headers=ADMIN)

        assert response.status_code == 422

    def test_policies_are_readable_by_everyone_signed_in(self, client):
        assert client.get("/api/v1/policies", headers=GUEST).json() == [
            {"id": "release-prod", "description": "Who may release to prod", "statement": "permit;"}
        ]

    def test_admins_edit_policies(self, client):
        response = client.put(
            "/api/v1/policies/release-prod", json={"statement": "forbid;"}, headers=ADMIN
        )

        assert (response.status_code, response.json()) == (200, {"id": "release-prod"})
        assert client.get("/api/v1/policies", headers=ANA).json()[0]["statement"] == "forbid;"

    def test_others_cannot_edit_policies(self, client):
        response = client.put(
            "/api/v1/policies/release-prod", json={"statement": "forbid;"}, headers=ANA
        )

        assert error(response) == (403, "ForbiddenError")
        assert client.get("/api/v1/policies", headers=ANA).json()[0]["statement"] == "permit;"

    def test_an_unknown_policy_is_not_found(self, client):
        response = client.put("/api/v1/policies/nope", json={"statement": "x"}, headers=ADMIN)

        assert error(response) == (404, "NotFoundError")

    def test_an_empty_statement_is_unprocessable(self, client):
        response = client.put(
            "/api/v1/policies/release-prod", json={"statement": ""}, headers=ADMIN
        )

        assert response.status_code == 422


def test_the_summary_combines_kpis_token_totals_and_queue_depths(world, client):
    world.start("uc-1")
    world.start("uc-2")
    run = world.use_cases.begin_stage("uc-1", Stage.IMPLEMENT, "factory", "t1")
    world.clock.advance(90)
    world.use_cases.finish_stage(run, RunStatus.SUCCEEDED, "PR green", {}, tokens=400)
    world.clock.advance(10)
    world.use_cases.close("uc-1", Status.MONITORING, "released")
    world.open_gate("uc-2", "spec")
    world.usage = [
        {"useCaseId": "uc-1", "model": "big", "tokensIn": 1000, "tokensOut": 200, "calls": 2},
        {"useCaseId": "uc-gone", "model": "big", "tokensIn": 9, "tokensOut": 9, "calls": 1},
    ]

    body = client.get("/api/v1/metrics/summary", headers=ANA).json()
    title = world.use_cases.get("uc-1").title

    assert body == {
        "kpis": {
            "total": 2,
            "byStatus": {"MONITORING": 1, "SPECIFYING": 1},
            "leadTimeSecondsAvg": 100.0,
            "stageSecondsAvg": {"implement": 90.0, "spec": 0.0},
            "firstPassImplementRate": 1.0,
            "reworkRate": 0.0,
            "changeFailureRate": None,
            "tokensPerUseCaseAvg": 200.0,
            "waitingForApproval": 1,
        },
        "tokens": [{"model": "fake-model", "tokens": 1200}],
        "currency": "USD",
        "requests": [
            {
                "useCaseId": "uc-1",
                "title": title,
                "status": "MONITORING",
                "cost": 0.006,
                "models": [
                    {"model": "big", "tokensIn": 1000, "tokensOut": 200, "calls": 2, "cost": 0.006}
                ],
            }
        ],
        "queues": {"intake": 2, "approvals": 0},
    }


class TestOperationalEndpoints:
    def test_health_needs_no_token(self, client):
        response = client.get("/healthz")

        assert (response.status_code, response.json()) == (200, {"status": "ok"})

    def test_metrics_count_requests_by_route_template_and_status(self, world, client):
        world.start("uc-metrics")
        client.get("/api/v1/usecases/uc-metrics", headers=ANA)
        client.get("/api/v1/usecases/uc-metrics")
        client.get("/no/such/path")

        response = client.get("/metrics")

        assert response.headers["content-type"].startswith("text/plain")
        text = response.text
        template = (
            r'factory_api_requests_total\{method="GET",route="[^"]*/usecases/\{use_case_id\}"'
        )
        assert re.search(template + r',status="200"\} ', text)
        assert re.search(template + r',status="403"\} ', text)
        assert 'factory_api_requests_total{method="GET",route="unmatched",status="404"}' in text
        assert "uc-metrics" not in text

    def test_metrics_time_requests_per_route_template(self, world, client):
        world.start("uc-timed")
        before = observed_requests(client)

        client.get("/api/v1/usecases/uc-timed", headers=ANA)
        client.get("/api/v1/usecases/uc-timed", headers=ANA)

        assert observed_requests(client) == before + 2

    def test_the_api_documents_itself_under_the_api_prefix(self, client):
        paths = client.get("/api/openapi.json").json()["paths"]

        assert "/api/v1/usecases" in paths
        assert "/healthz" not in paths
        assert "/metrics" not in paths

    def test_cors_is_off_unless_origins_are_configured(self, client):
        response = client.get("/healthz", headers={"Origin": "https://gui.test"})

        assert "access-control-allow-origin" not in response.headers

    def test_configured_origins_are_allowed(self):
        client = ApiWorld(cors_origins=("https://gui.test",)).client

        allowed = client.get("/healthz", headers={"Origin": "https://gui.test"})
        other = client.get("/healthz", headers={"Origin": "https://evil.test"})

        assert allowed.headers["access-control-allow-origin"] == "https://gui.test"
        assert "access-control-allow-origin" not in other.headers
