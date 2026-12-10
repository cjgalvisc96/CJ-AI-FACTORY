"""Python SDK for the factory API. The CLI is a thin shell around this client."""

import time
from collections.abc import Callable
from typing import Any

import httpx


class FactoryError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"{status}: {message}")
        self.status, self.message = status, message


def _reason(answer: dict[str, Any]) -> str:
    return str(answer.get("error_description") or answer.get("error") or "sign-in was refused")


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

    def _sign_in(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Where the API says to sign in, and the endpoints that issuer publishes."""
        config = self._call("GET", "/auth/config")
        discovery = self._http.get(f"{config['issuer']}/.well-known/openid-configuration")
        if discovery.status_code >= 400:
            raise FactoryError(discovery.status_code, "the single sign-on is not answering")
        return config, discovery.json()

    def _grant(self, endpoint: str, form: dict[str, str]) -> dict[str, Any]:
        response = self._http.post(endpoint, data=form)
        try:
            body = response.json()
        except ValueError:
            body = {"error": response.text}
        return {"status": response.status_code, **body}

    def login_as_client(self, client_id: str, client_secret: str) -> str:
        """Sign in as a program (client credentials); the token is used for later calls."""
        _, endpoints = self._sign_in()
        result = self._grant(
            endpoints["token_endpoint"],
            {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
        )
        return self._accept(result)

    def login_on_device(
        self,
        announce: Callable[[str, str], None],
        wait: Callable[[float], None] = time.sleep,
    ) -> str:
        """Sign in as a person from a terminal: `announce` gets the address to open and the
        code to confirm there; this returns once they have approved it in a browser."""
        config, endpoints = self._sign_in()
        client_id = config["cliClientId"]
        device = self._grant(endpoints["device_authorization_endpoint"], {"client_id": client_id})
        if device["status"] >= 400:
            raise FactoryError(device["status"], _reason(device))
        announce(
            device.get("verification_uri_complete") or device["verification_uri"],
            device["user_code"],
        )
        interval = float(device.get("interval", 5))
        while True:
            wait(interval)
            result = self._grant(
                endpoints["token_endpoint"],
                {
                    "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    "client_id": client_id,
                    "device_code": device["device_code"],
                },
            )
            if result.get("error") == "slow_down":
                interval += 5
            elif result.get("error") != "authorization_pending":
                return self._accept(result)

    def _accept(self, result: dict[str, Any]) -> str:
        if result["status"] >= 400 or "access_token" not in result:
            raise FactoryError(result["status"], _reason(result))
        self.token = str(result["access_token"])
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
