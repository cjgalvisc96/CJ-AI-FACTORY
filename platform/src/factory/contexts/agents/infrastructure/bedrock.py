from botocore.exceptions import ClientError

from factory.contexts.agents.domain.model import LlmReply
from factory.contexts.shared.domain.errors import RetryableError
from factory.contexts.shared.infrastructure.aws import client

_THROTTLED = ("ThrottlingException", "ServiceUnavailableException", "ModelTimeoutException")


class BedrockLlm:
    """Bedrock Converse. Model choice is configuration: a tier name maps to a model id."""

    def __init__(self, models: dict[str, str]) -> None:
        self._models = models

    def complete(
        self, system: str, prompt: str, *, tier: str = "default", max_tokens: int = 2000
    ) -> LlmReply:
        model = self._models.get(tier) or self._models["default"]
        try:
            response = client("bedrock-runtime").converse(
                modelId=model,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2},
            )
        except ClientError as error:
            if error.response["Error"]["Code"] in _THROTTLED:
                raise RetryableError(f"model {model} is throttled") from error
            raise
        text = "".join(block.get("text", "") for block in response["output"]["message"]["content"])
        usage = response.get("usage", {})
        return LlmReply(
            text, int(usage.get("inputTokens", 0)), int(usage.get("outputTokens", 0)), model
        )
