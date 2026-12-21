"""AWS plumbing shared by the adapters. Endpoint and credentials come from the environment
(EKS Pod Identity in the clusters), so nothing here knows whether it talks to AWS or an emulator."""

import json
from datetime import UTC, datetime
from functools import cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from factory.contexts.shared.domain.events import Event
from factory.contexts.shared.infrastructure import meters

_CONFIG = Config(
    retries={"max_attempts": 5, "mode": "adaptive"}, connect_timeout=5, read_timeout=65
)


@cache
def client(service: str) -> Any:
    return boto3.client(service, config=_CONFIG)


def load_parameters(environment: str) -> dict[str, Any]:
    """Everything Terragrunt published for this environment under /factory/<env>/."""
    merged: dict[str, Any] = {}
    paginator = client("ssm").get_paginator("get_parameters_by_path")
    for page in paginator.paginate(Path=f"/factory/{environment}/", Recursive=True):
        for parameter in page["Parameters"]:
            merged[parameter["Name"].rsplit("/", 1)[-1]] = json.loads(parameter["Value"])
    return merged


def secret(secret_id: str) -> dict[str, Any]:
    return json.loads(client("secretsmanager").get_secret_value(SecretId=secret_id)["SecretString"])


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class EventBridgePublisher:
    def __init__(self, bus_name: str) -> None:
        self._bus = bus_name

    def publish(self, event: Event) -> None:
        response = client("events").put_events(
            Entries=[
                {
                    "EventBusName": self._bus,
                    "Source": event.source,
                    "DetailType": event.type,
                    "Detail": json.dumps(event.to_detail()),
                }
            ]
        )
        if response.get("FailedEntryCount"):
            raise RuntimeError(f"EventBridge rejected {event.type}: {response['Entries']}")
        meters.event(event.type)


class DynamoIdempotency:
    def __init__(self, table: str) -> None:
        self._table = table

    def claim(self, key: str, ttl_seconds: int = 86400) -> bool:
        try:
            client("dynamodb").put_item(
                TableName=self._table,
                Item={
                    "PK": {"S": f"IDEMP#{key}"},
                    "SK": {"S": "META"},
                    "expiresAt": {"N": str(int(datetime.now(UTC).timestamp()) + ttl_seconds)},
                },
                ConditionExpression="attribute_not_exists(PK) OR expiresAt < :now",
                ExpressionAttributeValues={":now": {"N": str(int(datetime.now(UTC).timestamp()))}},
            )
            return True
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def release(self, key: str) -> None:
        client("dynamodb").delete_item(
            TableName=self._table, Key={"PK": {"S": f"IDEMP#{key}"}, "SK": {"S": "META"}}
        )


class S3Artifacts:
    def __init__(self, bucket: str) -> None:
        self._bucket = bucket

    def put_text(self, key: str, text: str, content_type: str = "text/markdown") -> str:
        client("s3").put_object(
            Bucket=self._bucket, Key=key, Body=text.encode(), ContentType=content_type
        )
        return key

    def get_text(self, key: str) -> str:
        return client("s3").get_object(Bucket=self._bucket, Key=key)["Body"].read().decode()


class S3AuditLog:
    """Write-only from the workload's point of view; the bucket has object lock."""

    def __init__(self, bucket: str, prefix: str) -> None:
        self._bucket, self._prefix = bucket, prefix

    def record(self, actor: str, use_case_id: str, kind: str, payload: dict[str, Any]) -> None:
        at = datetime.now(UTC)
        body = {
            "at": at.isoformat(),
            "actor": actor,
            "useCaseId": use_case_id,
            "kind": kind,
            **payload,
        }
        key = f"{self._prefix}/{use_case_id}/{at:%Y%m%dT%H%M%S%f}-{kind}.json"
        client("s3").put_object(
            Bucket=self._bucket,
            Key=key,
            Body=json.dumps(body).encode(),
            ContentType="application/json",
        )


class DocumentTable:
    """Single-table access: every item is a JSON document plus its keys."""

    def __init__(self, table: str) -> None:
        self._table = table

    def put(
        self, pk: str, sk: str, doc: dict[str, Any], gsi: tuple[str, str] | None = None
    ) -> None:
        item = {"PK": {"S": pk}, "SK": {"S": sk}, "doc": {"S": json.dumps(doc)}}
        if gsi:
            item |= {"GSI1PK": {"S": gsi[0]}, "GSI1SK": {"S": gsi[1]}}
        client("dynamodb").put_item(TableName=self._table, Item=item)

    def get(self, pk: str, sk: str) -> dict[str, Any] | None:
        item = (
            client("dynamodb")
            .get_item(
                TableName=self._table, Key={"PK": {"S": pk}, "SK": {"S": sk}}, ConsistentRead=True
            )
            .get("Item")
        )
        return json.loads(item["doc"]["S"]) if item else None

    def delete(self, pk: str, sk: str) -> None:
        client("dynamodb").delete_item(
            TableName=self._table, Key={"PK": {"S": pk}, "SK": {"S": sk}}
        )

    def query(
        self,
        pk: str,
        prefix: str = "",
        *,
        index: bool = False,
        limit: int | None = None,
        newest_first: bool = False,
    ) -> list[dict[str, Any]]:
        key, sort = ("GSI1PK", "GSI1SK") if index else ("PK", "SK")
        arguments: dict[str, Any] = {
            "TableName": self._table,
            "KeyConditionExpression": f"{key} = :pk"
            + (f" AND begins_with({sort}, :sk)" if prefix else ""),
            "ExpressionAttributeValues": {":pk": {"S": pk}}
            | ({":sk": {"S": prefix}} if prefix else {}),
            "ScanIndexForward": not newest_first,
        }
        if index:
            arguments["IndexName"] = "GSI1"
        else:
            arguments["ConsistentRead"] = True
        documents: list[dict[str, Any]] = []
        for page in client("dynamodb").get_paginator("query").paginate(**arguments):
            documents += [json.loads(item["doc"]["S"]) for item in page["Items"]]
            if limit and len(documents) >= limit:
                return documents[:limit]
        return documents


class StepFunctionsCallback:
    """Answers workflow task tokens. A token that already timed out or was answered is not an error."""

    _GONE = ("TaskTimedOut", "TaskDoesNotExist", "InvalidToken")

    def succeed(self, task_token: str, output: dict[str, Any]) -> None:
        self._call("send_task_success", taskToken=task_token, output=json.dumps(output))

    def fail(self, task_token: str, error: str, cause: str) -> None:
        self._call("send_task_failure", taskToken=task_token, error=error, cause=cause)

    def heartbeat(self, task_token: str) -> None:
        self._call("send_task_heartbeat", taskToken=task_token)

    def _call(self, operation: str, **arguments: Any) -> None:
        try:
            getattr(client("stepfunctions"), operation)(**arguments)
        except ClientError as error:
            if error.response["Error"]["Code"] not in self._GONE:
                raise
