from factory.contexts.shared.infrastructure.guardrail import BedrockGuardrail


class GuardrailScreen:
    def __init__(self, guardrail: BedrockGuardrail) -> None:
        self._guardrail = guardrail

    def screen(self, text: str) -> tuple[str, bool]:
        result = self._guardrail.screen(text, "input")
        return result.text, result.blocked
