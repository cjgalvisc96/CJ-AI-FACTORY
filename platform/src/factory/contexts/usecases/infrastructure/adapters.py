import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from botocore.exceptions import ClientError

from factory.contexts.shared.domain.ids import new_id
from factory.contexts.shared.domain.stages import Stage
from factory.contexts.shared.infrastructure.aws import DocumentTable, client
from factory.contexts.usecases.domain.model import (
    RunStatus,
    StageRun,
    Status,
    TimelineEntry,
    UseCase,
)


def _dump(value: Any) -> dict[str, Any]:
    return json.loads(
        json.dumps(
            asdict(value), default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v)
        )
    )


def _use_case(doc: dict[str, Any]) -> UseCase:
    return UseCase(
        **{
            **doc,
            "status": Status(doc["status"]),
            "stage": Stage(doc["stage"]) if doc.get("stage") else None,
            "created_at": datetime.fromisoformat(doc["created_at"]),
            "updated_at": datetime.fromisoformat(doc["updated_at"]),
        }
    )


def _run(doc: dict[str, Any]) -> StageRun:
    return StageRun(
        **{
            **doc,
            "stage": Stage(doc["stage"]),
            "status": RunStatus(doc["status"]),
            "started_at": datetime.fromisoformat(doc["started_at"]),
            "ended_at": datetime.fromisoformat(doc["ended_at"]) if doc.get("ended_at") else None,
        }
    )


class DynamoUseCaseRepository:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def save(self, use_case: UseCase) -> None:
        self._table.put(
            f"UC#{use_case.id}",
            "META",
            _dump(use_case),
            gsi=(f"TENANT#{use_case.tenant_id}#UC", use_case.created_at.isoformat()),
        )

    def get(self, use_case_id: str) -> UseCase | None:
        doc = self._table.get(f"UC#{use_case_id}", "META")
        return _use_case(doc) if doc else None

    def save_run(self, run: StageRun) -> None:
        self._table.put(
            f"UC#{run.use_case_id}", f"RUN#{run.started_at.isoformat()}#{run.key}", _dump(run)
        )

    def runs(self, use_case_id: str) -> list[StageRun]:
        return [_run(d) for d in self._table.query(f"UC#{use_case_id}", "RUN#")]

    def append(self, use_case_id: str, entry: TimelineEntry) -> None:
        self._table.put(
            f"UC#{use_case_id}", f"TL#{entry.at.isoformat()}#{new_id('e')}", _dump(entry)
        )

    def timeline(self, use_case_id: str) -> list[TimelineEntry]:
        return [
            TimelineEntry(**{**d, "at": datetime.fromisoformat(d["at"])})
            for d in self._table.query(f"UC#{use_case_id}", "TL#")
        ]

    def list(self, tenant_id: str, limit: int = 100) -> list[UseCase]:
        return [
            _use_case(d)
            for d in self._table.query(
                f"TENANT#{tenant_id}#UC", index=True, limit=limit, newest_first=True
            )
        ]


class StepFunctionsWorkflow:
    def __init__(self, state_machine_arn: str) -> None:
        self._arn = state_machine_arn

    def start(self, use_case: UseCase) -> str:
        payload = {
            "useCaseId": use_case.id,
            "tenantId": use_case.tenant_id,
            "environments": use_case.environments,
            "results": {},
            "gate": {"decision": "none", "feedback": ""},
        }
        try:
            # The execution name is the use case id, so a re-delivered intake event cannot start a second workflow.
            return client("stepfunctions").start_execution(
                stateMachineArn=self._arn, name=use_case.id, input=json.dumps(payload)
            )["executionArn"]
        except ClientError as error:
            if error.response["Error"]["Code"] == "ExecutionAlreadyExists":
                return self._arn.replace(":stateMachine:", ":execution:") + f":{use_case.id}"
            raise
