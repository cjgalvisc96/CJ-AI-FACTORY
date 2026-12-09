"""Integration tier: runs only against a local AWS emulator named by AWS_ENDPOINT_URL."""

import os
import socket
import uuid
from collections.abc import Iterator
from urllib.parse import urlparse

import pytest


def _reachable(endpoint: str) -> bool:
    url = urlparse(endpoint)
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        with socket.create_connection((url.hostname or "", port), timeout=1):
            return True
    except OSError:
        return False


@pytest.fixture(scope="module")
def table() -> Iterator[str]:
    """A throwaway single-table design table: PK/SK plus GSI1(GSI1PK, GSI1SK)."""
    endpoint = os.environ.get("AWS_ENDPOINT_URL", "")
    if not endpoint:
        pytest.skip("AWS_ENDPOINT_URL is not set")
    if not _reachable(endpoint):
        pytest.skip(f"the AWS emulator at {endpoint} is not reachable")
    os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
    os.environ.setdefault("AWS_DEFAULT_REGION", os.environ.get("AWS_REGION", "us-east-1"))

    from factory.contexts.shared.infrastructure.aws import client

    name = f"factory-test-{uuid.uuid4().hex[:12]}"
    dynamodb = client("dynamodb")
    dynamodb.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": attribute, "AttributeType": "S"}
            for attribute in ("PK", "SK", "GSI1PK", "GSI1SK")
        ],
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "GSI1",
                "KeySchema": [
                    {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                    {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )
    dynamodb.get_waiter("table_exists").wait(TableName=name)
    try:
        yield name
    finally:
        dynamodb.delete_table(TableName=name)
