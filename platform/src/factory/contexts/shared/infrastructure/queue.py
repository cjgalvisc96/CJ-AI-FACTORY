import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from factory.contexts.shared.infrastructure.aws import client


@dataclass(frozen=True)
class Message:
    body: dict[str, Any]
    receipt: str


class SqsQueue:
    def __init__(self, url: str) -> None:
        self._url = url

    def receive(self, wait_seconds: int = 20) -> Iterator[Message]:
        response = client("sqs").receive_message(
            QueueUrl=self._url, MaxNumberOfMessages=1, WaitTimeSeconds=wait_seconds
        )
        for raw in response.get("Messages", []):
            yield Message(json.loads(raw["Body"]), raw["ReceiptHandle"])

    def ack(self, message: Message) -> None:
        client("sqs").delete_message(QueueUrl=self._url, ReceiptHandle=message.receipt)

    def depth(self) -> int:
        attributes = client("sqs").get_queue_attributes(
            QueueUrl=self._url, AttributeNames=["ApproximateNumberOfMessages"]
        )
        return int(attributes["Attributes"]["ApproximateNumberOfMessages"])
