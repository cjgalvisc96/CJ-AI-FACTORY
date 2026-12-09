import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

from factory.contexts.governance.domain.model import (
    AutonomyMode,
    Gate,
    GateContext,
    GateStatus,
    Principal,
    resolve_mode,
)
from factory.contexts.governance.domain.ports import PolicyDocument
from factory.contexts.shared.infrastructure.aws import DocumentTable, client

NAMESPACE = "Factory"


def _dump(gate: Gate) -> dict[str, Any]:
    return json.loads(
        json.dumps(
            asdict(gate), default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v)
        )
    )


def _gate(doc: dict[str, Any]) -> Gate:
    return Gate(
        **{
            **doc,
            "context": GateContext(**doc["context"]),
            "mode": AutonomyMode(doc["mode"]),
            "status": GateStatus(doc["status"]),
            "created_at": datetime.fromisoformat(doc["created_at"]),
            "decided_at": datetime.fromisoformat(doc["decided_at"])
            if doc.get("decided_at")
            else None,
        }
    )


class DynamoGateRepository:
    def __init__(self, table: str) -> None:
        self._table = DocumentTable(table)

    def save(self, gate: Gate) -> None:
        doc = _dump(gate)
        index = (f"TENANT#{gate.tenant_id}#GATE#{gate.status.value}", gate.created_at.isoformat())
        self._table.put(f"GATE#{gate.id}", "META", doc, gsi=index)
        self._table.put(
            f"UC#{gate.use_case_id}", f"GATE#{gate.created_at.isoformat()}#{gate.id}", doc
        )

    def get(self, gate_id: str) -> Gate | None:
        doc = self._table.get(f"GATE#{gate_id}", "META")
        return _gate(doc) if doc else None

    def pending(self, tenant_id: str) -> list[Gate]:
        return [_gate(d) for d in self._table.query(f"TENANT#{tenant_id}#GATE#PENDING", index=True)]

    def for_use_case(self, use_case_id: str) -> list[Gate]:
        return [_gate(d) for d in self._table.query(f"UC#{use_case_id}", "GATE#")]

    def stash_interrupt(self, use_case_id: str, outcome: dict[str, Any]) -> None:
        self._table.put(f"UC#{use_case_id}", "INTERRUPT", outcome)

    def pop_interrupt(self, use_case_id: str) -> dict[str, Any] | None:
        outcome = self._table.get(f"UC#{use_case_id}", "INTERRUPT")
        if outcome is not None:
            self._table.delete(f"UC#{use_case_id}", "INTERRUPT")
        return outcome

    def kill_switch(self) -> bool:
        return bool((self._table.get("SETTINGS", "KILL_SWITCH") or {}).get("on"))

    def set_kill_switch(self, on: bool) -> None:
        self._table.put("SETTINGS", "KILL_SWITCH", {"on": on})


def _attribute(value: str | bool) -> dict[str, Any]:
    return {"boolean": value} if isinstance(value, bool) else {"string": value}


class VerifiedPermissionsPolicy:
    """The autonomy matrix and approver rights, evaluated by Amazon Verified Permissions (Cedar)."""

    def __init__(self, policy_store_id: str) -> None:
        self._store = policy_store_id

    def mode(self, context: GateContext) -> AutonomyMode:
        workflow = {"entityType": f"{NAMESPACE}::Agent", "entityId": "workflow"}
        allowed = {
            action: self._allowed(workflow, action, context, [])
            for action in ("run", "auto", "notify")
        }
        return resolve_mode(**allowed)

    def can_approve(self, principal: Principal, context: GateContext) -> bool:
        user = {"entityType": f"{NAMESPACE}::User", "entityId": principal.id}
        entities = [
            {
                "identifier": user,
                "parents": [
                    {"entityType": f"{NAMESPACE}::Group", "entityId": g}
                    for g in sorted(principal.groups)
                ],
            }
        ]
        return self._allowed(user, "approve", context, entities)

    def _allowed(
        self,
        principal: dict[str, str],
        action: str,
        context: GateContext,
        entities: list[dict[str, Any]],
    ) -> bool:
        response = client("verifiedpermissions").is_authorized(
            policyStoreId=self._store,
            principal=principal,
            action={"actionType": f"{NAMESPACE}::Action", "actionId": action},
            resource={"entityType": f"{NAMESPACE}::Stage", "entityId": context.stage or "none"},
            context={"contextMap": {k: _attribute(v) for k, v in context.as_attributes().items()}},
            entities={"entityList": entities},
        )
        return response["decision"] == "ALLOW"


class VerifiedPermissionsAdmin:
    def __init__(self, policy_store_id: str) -> None:
        self._store = policy_store_id

    def list(self) -> list[PolicyDocument]:
        documents = []
        api = client("verifiedpermissions")
        for page in api.get_paginator("list_policies").paginate(policyStoreId=self._store):
            for item in page["policies"]:
                static = api.get_policy(policyStoreId=self._store, policyId=item["policyId"])[
                    "definition"
                ]["static"]
                documents.append(
                    PolicyDocument(
                        item["policyId"], static.get("description", ""), static["statement"]
                    )
                )
        return sorted(documents, key=lambda d: d.description)

    def update(self, policy_id: str, statement: str) -> None:
        api = client("verifiedpermissions")
        current = api.get_policy(policyStoreId=self._store, policyId=policy_id)["definition"][
            "static"
        ]
        api.update_policy(
            policyStoreId=self._store,
            policyId=policy_id,
            definition={
                "static": {"description": current.get("description", ""), "statement": statement}
            },
        )
