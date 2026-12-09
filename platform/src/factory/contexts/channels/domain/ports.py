from typing import Protocol


class InputScreen(Protocol):
    def screen(self, text: str) -> tuple[str, bool]:
        """Redact PII and report whether the text must be blocked outright."""
        ...
