from dataclasses import dataclass
from typing import Any

from factory.contexts.agents.application.reasoning import Reasoner, untrusted
from factory.contexts.agents.domain.model import Finding
from factory.contexts.agents.domain.ports import DeploymentLedger, FindingStore, ProjectCatalog
from factory.contexts.shared.application.ports import Clock, EventPublisher, Idempotency
from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.domain.ids import fingerprint, new_id

ROLE = (
    "You are the ops triage agent of a software factory. Classify one operational or security signal. "
    'Reply with JSON: {"severity": "critical"|"high"|"medium"|"low", "category": "availability"|"performance"|'
    '"security"|"cost"|"other", "actionable": bool, "title": str, "summary": str}.'
)
DEDUPE_SECONDS = 6 * 3600
SEVERITIES = ("critical", "high", "medium", "low")


@dataclass(frozen=True)
class Signal:
    """A normalised alert or finding from AMP/Alertmanager, CloudWatch, GuardDuty, Inspector,
    Security Hub, Config or Argo CD health."""

    source: str
    title: str
    description: str
    tenant_id: str
    project: str
    environment: str
    severity: str = ""
    resource: str = ""


class OpsTriageAgent:
    """Closes the loop: dedupes signals, ties them to the deployment that is running, and turns
    the actionable ones into `finding.detected`, which re-enters intake as a new use case."""

    def __init__(
        self,
        reasoner: Reasoner,
        ledger: DeploymentLedger,
        findings: FindingStore,
        projects: ProjectCatalog,
        events: EventPublisher,
        idempotency: Idempotency,
        clock: Clock,
    ) -> None:
        self._reasoner, self._ledger, self._findings, self._projects = (
            reasoner,
            ledger,
            findings,
            projects,
        )
        self._events, self._idempotency, self._clock = events, idempotency, clock

    def triage(self, signal: Signal) -> Finding | None:
        key = fingerprint(
            signal.source, signal.project, signal.environment, signal.title, signal.resource
        )
        if not self._idempotency.claim(f"finding#{key}", DEDUPE_SECONDS):
            return None
        try:
            return self._triage(signal)
        except Exception:
            # Not triaged: do not let the dedupe window swallow the signal.
            self._idempotency.release(f"finding#{key}")
            raise

    def _triage(self, signal: Signal) -> Finding:
        project = self._projects.get(signal.project)
        deployed = self._ledger.latest(signal.project, signal.environment)
        finding_id = new_id("fnd")
        answer = self._reasoner.ask(
            actor="ops-triage",
            use_case_id=finding_id,
            stage="ops",
            role=ROLE,
            prompt=f"Source: {signal.source}\nEnvironment: {signal.environment}\nSignal:\n{untrusted(signal.title + chr(10) + signal.description)}",
            required=("severity", "actionable"),
            fallback=lambda: self._heuristic(signal),
            tier="small",
        )
        data = answer.data
        severity = str(data["severity"]) if data["severity"] in SEVERITIES else "medium"
        finding = Finding(
            id=finding_id,
            tenant_id=signal.tenant_id,
            source=signal.source,
            severity=severity,
            category=str(data.get("category", "other")),
            title=str(data.get("title") or signal.title)[:160],
            summary=str(data.get("summary") or signal.description),
            project=signal.project,
            environment=signal.environment,
            at=self._clock.now(),
            actionable=bool(data["actionable"]),
            correlated_use_case=deployed.use_case_id if deployed else None,
            correlated_digest=deployed.digest if deployed else None,
            use_case_id=new_id("uc") if data["actionable"] else None,
        )
        self._findings.save(finding)
        if finding.actionable:
            context = (
                f"\n\nRunning deployment: `{deployed.digest}` from use case `{deployed.use_case_id}` (commit `{deployed.commit}`)."
                if deployed
                else ""
            )
            self._events.publish(
                Event(
                    type="finding.detected",
                    source="factory.ops",
                    tenant_id=signal.tenant_id,
                    use_case_id=finding.use_case_id,
                    correlation_id=finding.id,
                    data={
                        "title": f"[{severity}] {finding.title}",
                        "description": f"{finding.summary}\n\nSignal source: {signal.source} · environment: {signal.environment} · resource: {signal.resource}{context}",
                        "source": "ops",
                        "requester": "ops-triage",
                        "project": project.name,
                        "environments": list(project.environments),
                        "findingId": finding.id,
                    },
                )
            )
        return finding

    @staticmethod
    def _heuristic(signal: Signal) -> dict[str, Any]:
        severity = signal.severity.lower() if signal.severity.lower() in SEVERITIES else "medium"
        security = signal.source in ("guardduty", "inspector", "securityhub", "config")
        return {
            "severity": severity,
            "category": "security" if security else "availability",
            "actionable": severity in ("critical", "high") or (security and severity == "medium"),
            "title": signal.title,
            "summary": signal.description or signal.title,
        }
