"""Python SDK for the factory API. The CLI is a thin shell around this client."""

from typing import Any

import httpx


class FactoryError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status, self.message = status, message


class FactoryClient:
    def __init__(
        self, base_url: str, token: str | None = None, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._http = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/api/v1", timeout=30, transport=transport
        )
        self.token = token

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        response = self._http.request(method, path, json=body, headers=headers)
        if response.status_code >= 400:
            try:
                message = response.json().get("message", response.text)
            except ValueError:
                message = response.text
            raise FactoryError(response.status_code, message)
        return response.json()

    def login(self, email: str, password: str) -> str:
        result = self._call("POST", "/auth/login", {"email": email, "password": password})
        self.token = result.get("idToken") or result["accessToken"]
        return self.token

    def me(self) -> dict[str, Any]:
        return self._call("GET", "/me")

    def submit(
        self,
        title: str,
        description: str = "",
        project: str | None = None,
        environments: list[str] | None = None,
    ) -> str:
        body = {
            "title": title,
            "description": description,
            "project": project,
            "environments": environments,
        }
        return self._call("POST", "/usecases", body)["id"]

    def use_cases(self) -> list[dict[str, Any]]:
        return self._call("GET", "/usecases")

    def use_case(self, use_case_id: str) -> dict[str, Any]:
        return self._call("GET", f"/usecases/{use_case_id}")

    def feedback(
        self, use_case_id: str, kind: str, text: str, target_stage: str | None = None
    ) -> str:
        body = {"kind": kind, "text": text, "targetStage": target_stage}
        return self._call("POST", f"/usecases/{use_case_id}/feedback", body)["result"]

    def approvals(self) -> list[dict[str, Any]]:
        return self._call("GET", "/approvals")

    def decide(
        self, gate_id: str, decision: str, feedback: str = "", target_stage: str | None = None
    ) -> dict[str, Any]:
        body = {"decision": decision, "feedback": feedback, "targetStage": target_stage}
        return self._call("POST", f"/approvals/{gate_id}/decision", body)

    def environments(self) -> list[dict[str, Any]]:
        return self._call("GET", "/environments")

    def findings(self) -> list[dict[str, Any]]:
        return self._call("GET", "/findings")

    def autonomy(self) -> dict[str, Any]:
        return self._call("GET", "/autonomy")

    def policies(self) -> list[dict[str, str]]:
        return self._call("GET", "/policies")

    def update_policy(self, policy_id: str, statement: str) -> None:
        self._call("PUT", f"/policies/{policy_id}", {"statement": statement})

    def kill_switch(self, on: bool) -> None:
        self._call("PUT", "/admin/kill-switch", {"on": on})

    def summary(self) -> dict[str, Any]:
        return self._call("GET", "/metrics/summary")
