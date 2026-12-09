"""In-memory stand-in for the channels context's input screen."""


class FakeScreen:
    """Redacts the configured terms and blocks text containing a blocked one."""

    def __init__(self, blocked: tuple[str, ...] = (), redact: dict[str, str] | None = None) -> None:
        self.blocked, self.redact = blocked, dict(redact or {})

    def screen(self, text: str) -> tuple[str, bool]:
        is_blocked = any(term in text for term in self.blocked)
        for term, replacement in self.redact.items():
            text = text.replace(term, replacement)
        return text, is_blocked
