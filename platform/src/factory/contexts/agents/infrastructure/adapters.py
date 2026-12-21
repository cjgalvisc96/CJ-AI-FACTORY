import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from factory.contexts.agents.domain.harness import SETTINGS_PATH, AppSettings, parse_settings
from factory.contexts.agents.domain.model import (
    Deployment,
    DeploymentRecord,
    EnvironmentTarget,
    Finding,
    Project,
    Screened,
)
from factory.contexts.agents.domain.ports import CodeHost
from factory.contexts.shared.domain.errors import NotFoundError, RetryableError, ValidationError
from factory.contexts.shared.infrastructure.aws import DocumentTable


class ArgoCdObserver:
    """Read-only view of Argo CD applications. The release agent has no cluster credentials."""

    def __init__(self, url: str, token: str) -> None:
        self._http = httpx.Client(
            base_url=url.rstrip("/"), headers={"Authorization": f"Bearer {token}"}, timeout=20
        )

    def status(self, application: str) -> Deployment:
        try:
            response = self._http.get(f"/api/v1/applications/{application}")
        except httpx.TransportError as error:
            raise RetryableError(f"Argo CD is unreachable: {error}") from error
        if response.status_code in (403, 404):
            return Deployment(found=False)
        response.raise_for_status()
        status = response.json().get("status", {})
        health = status.get("health", {}).get("status", "")
        return Deployment(
            found=True,
            synced=status.get("sync", {}).get("status") == "Synced",
            healthy=health == "Healthy",
            degraded=health == "Degraded",
            images=tuple(status.get("summary", {}).get("images", [])),
            revision=status.get("sync", {}).get("revision", ""),
        )


class HttpSmokeTester:
    def healthy(self, url: str) -> bool:
        for _ in range(5):
            try:
                if httpx.get(url, timeout=10).status_code == 200:
                    return True
            except httpx.TransportError:
                pass
            time.sleep(3)
        return False


class RealSleeper:
    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class YamlProjectCatalog:
    """Projects the factory delivers to, mounted as configuration (a ConfigMap in the cluster)."""

    def __init__(self, path: str) -> None:
        self._path = Path(path)

    def get(self, name: str) -> Project:
        for item in yaml.safe_load(self._path.read_text())["projects"]:
            if item["name"] == name:
                return Project(
                    name=item["name"],
                    repository=item["repository"],
                    gitops_repository=item["gitopsRepository"],
                    infra_repository=item.get("infraRepository", "infra-live"),
                    default_branch=item.get("defaultBranch", "main"),
                    ci_context=item["ciContext"],
                    image_context=item.get("imageContext", "factory/image"),
                    environments={
                        e["name"]: EnvironmentTarget(
                            e["name"],
                            e["application"],
                            e["valuesPath"],
                            e["healthUrl"],
                            e.get("consoleUrl", ""),
                        )
                        for e in item["environments"]
                    },
                )
        raise NotFoundError(f"project '{name}' is not in the catalog")

    def names(self) -> list[str]:
        return [item["name"] for item in yaml.safe_load(self._path.read_text())["projects"]]


def _dump(value: Any) -> dict[str, Any]:
    return {k: v.isoformat() if isinstance(v, datetime) else v for k, v in asdict(value).items()}


class DynamoDeploymentLedger:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def record(self, record: DeploymentRecord) -> None:
        self._table.put(
            f"DEPLOY#{record.project}",
            f"{record.environment}#{record.at.isoformat()}",
            _dump(record),
        )

    def latest(self, project: str, environment: str) -> DeploymentRecord | None:
        found = self._table.query(
            f"DEPLOY#{project}", f"{environment}#", limit=1, newest_first=True
        )
        return _record(found[0]) if found else None

    def list(self, project: str) -> list[DeploymentRecord]:
        return [
            _record(d) for d in self._table.query(f"DEPLOY#{project}", newest_first=True, limit=200)
        ]


def _record(doc: dict[str, Any]) -> DeploymentRecord:
    return DeploymentRecord(**{**doc, "at": datetime.fromisoformat(doc["at"])})


class DynamoFindingStore:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def save(self, finding: Finding) -> None:
        self._table.put(
            f"TENANT#{finding.tenant_id}#FINDING",
            f"{finding.at.isoformat()}#{finding.id}",
            _dump(finding),
        )

    def list(self, tenant_id: str, limit: int = 100) -> list[Finding]:
        documents = self._table.query(f"TENANT#{tenant_id}#FINDING", limit=limit, newest_first=True)
        return [Finding(**{**d, "at": datetime.fromisoformat(d["at"])}) for d in documents]


class GuardrailAdapter:
    """Presents the shared guardrail in the agents' own vocabulary."""

    def __init__(self, guardrail: Any) -> None:
        self._guardrail = guardrail

    def screen(self, text: str, direction: str = "input") -> Screened:
        result = self._guardrail.screen(text, direction)
        return Screened(result.text, result.blocked, result.findings)


class RepositoryHarness:
    """Reads an app's factory settings from its repository's default branch, so a change to
    them takes effect when its pull request is merged and never before."""

    def __init__(self, code: CodeHost, known_models: frozenset[str]) -> None:
        self._code, self._known_models = code, known_models

    def settings(self, project: Project) -> AppSettings | None:
        text = self._code.read_file(project.repository, SETTINGS_PATH, project.default_branch)
        if text is None:
            return None
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise ValidationError(f"{SETTINGS_PATH} is not valid YAML: {error}") from error
        return parse_settings(data, project.name, self._known_models)
