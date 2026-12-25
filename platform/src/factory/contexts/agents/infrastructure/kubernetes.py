"""Sandboxes as Kubernetes Jobs: one ephemeral, non-root pod per attempt, in its own namespace,
with its own service account (model access only), a short-lived Git token and a deadline."""

import json
from pathlib import Path
from typing import Any

import httpx

from factory.contexts.agents.domain.model import SandboxSpec, SandboxState
from factory.contexts.shared.domain.errors import RetryableError

_SERVICE_ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")


class KubernetesSandboxes:
    def __init__(
        self,
        namespace: str,
        image: str,
        service_account: str,
        deadline_seconds: int,
        environment: dict[str, str],
        models: dict[str, str],
        api: str = "https://kubernetes.default.svc",
    ) -> None:
        self._namespace, self._image, self._service_account = namespace, image, service_account
        self._deadline, self._environment, self._models = deadline_seconds, environment, models
        self._http = httpx.Client(base_url=api, verify=str(_SERVICE_ACCOUNT / "ca.crt"), timeout=30)

    def _call(
        self, method: str, path: str, *, ok: tuple[int, ...] = (200, 201), **kwargs: Any
    ) -> httpx.Response:
        # Projected service account tokens rotate, so the file is read on every call.
        headers = {"Authorization": f"Bearer {(_SERVICE_ACCOUNT / 'token').read_text()}"}
        try:
            response = self._http.request(method, path, headers=headers, **kwargs)
        except httpx.TransportError as error:
            raise RetryableError(f"the Kubernetes API is unreachable: {error}") from error
        if response.status_code not in ok:
            raise RuntimeError(
                f"Kubernetes {method} {path} -> {response.status_code}: {response.text[:300]}"
            )
        return response

    def launch(self, spec: SandboxSpec) -> str:
        name = f"sbx-{spec.use_case_id}-{spec.attempt}".lower()[:63]
        labels = {"app.kubernetes.io/name": "sandbox", "factory.cj/use-case": spec.use_case_id}
        core, batch = (
            f"/api/v1/namespaces/{self._namespace}",
            f"/apis/batch/v1/namespaces/{self._namespace}",
        )
        self.cleanup(name)
        job = self._call(
            "POST",
            f"{batch}/jobs",
            json={
                "apiVersion": "batch/v1",
                "kind": "Job",
                "metadata": {"name": name, "labels": labels},
                "spec": {
                    "backoffLimit": 0,
                    "activeDeadlineSeconds": self._deadline,
                    "ttlSecondsAfterFinished": 3600,
                    "template": {
                        "metadata": {"labels": labels},
                        "spec": {
                            "restartPolicy": "Never",
                            "serviceAccountName": self._service_account,
                            "automountServiceAccountToken": False,
                            "securityContext": {
                                "runAsNonRoot": True,
                                "runAsUser": 10001,
                                "fsGroup": 10001,
                                "seccompProfile": {"type": "RuntimeDefault"},
                            },
                            "containers": [
                                {
                                    "name": "sandbox",
                                    "image": self._image,
                                    "command": ["factory-sandbox"],
                                    "envFrom": [{"secretRef": {"name": name}}],
                                    "env": [
                                        {"name": k, "value": v}
                                        for k, v in self._environment.items()
                                    ],
                                    "securityContext": {
                                        "allowPrivilegeEscalation": False,
                                        "readOnlyRootFilesystem": True,
                                        "capabilities": {"drop": ["ALL"]},
                                    },
                                    "resources": {
                                        "requests": {"cpu": "100m", "memory": "256Mi"},
                                        "limits": {"cpu": "1", "memory": "1Gi"},
                                    },
                                    "volumeMounts": [
                                        {"name": "work", "mountPath": "/work"},
                                        {"name": "tmp", "mountPath": "/tmp"},
                                    ],
                                    "terminationMessagePolicy": "File",
                                }
                            ],
                            "volumes": [
                                {"name": "work", "emptyDir": {"sizeLimit": "1Gi"}},
                                {"name": "tmp", "emptyDir": {"sizeLimit": "256Mi"}},
                            ],
                        },
                    },
                },
            },
        ).json()
        # The Secret is owned by the Job, so it is garbage-collected with it.
        self._call(
            "POST",
            f"{core}/secrets",
            json={
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {
                    "name": name,
                    "labels": labels,
                    "ownerReferences": [
                        {
                            "apiVersion": "batch/v1",
                            "kind": "Job",
                            "name": name,
                            "uid": job["metadata"]["uid"],
                        }
                    ],
                },
                "stringData": {
                    "SANDBOX_REPOSITORY": spec.repository,
                    "SANDBOX_BRANCH": spec.branch,
                    "SANDBOX_BASE_BRANCH": spec.base_branch,
                    "SANDBOX_INSTRUCTIONS": spec.instructions,
                    "SANDBOX_USE_CASE": spec.use_case_id,
                    "SANDBOX_GIT_TOKEN": spec.git_token.value,
                    "SANDBOX_MODEL_ID": self._models.get(spec.model) or self._models["default"],
                },
            },
        )
        return name

    def state(self, job: str) -> SandboxState:
        status = (
            self._call("GET", f"/apis/batch/v1/namespaces/{self._namespace}/jobs/{job}")
            .json()
            .get("status", {})
        )
        if not status.get("succeeded") and not status.get("failed"):
            return SandboxState("running")
        pods = self._call(
            "GET",
            f"/api/v1/namespaces/{self._namespace}/pods",
            params={"labelSelector": f"job-name={job}"},
        ).json()["items"]
        result: dict[str, Any] = {}
        log_tail = ""
        if pods:
            pod = pods[-1]
            for container in pod.get("status", {}).get("containerStatuses", []):
                message = container.get("state", {}).get("terminated", {}).get("message")
                if message:
                    try:
                        result = json.loads(message)
                    except json.JSONDecodeError:
                        log_tail = message
            logs = self._call(
                "GET",
                f"/api/v1/namespaces/{self._namespace}/pods/{pod['metadata']['name']}/log",
                params={"tailLines": 80},
                ok=(200, 400, 404),
            )
            if logs.status_code == 200:
                log_tail = logs.text
        succeeded = bool(status.get("succeeded")) and bool(result.get("pushed"))
        return SandboxState(
            "succeeded" if succeeded else "failed", result, log_tail or str(result.get("error", ""))
        )

    def cleanup(self, job: str) -> None:
        self._call(
            "DELETE",
            f"/apis/batch/v1/namespaces/{self._namespace}/jobs/{job}",
            params={"propagationPolicy": "Background"},
            ok=(200, 202, 404),
        )
