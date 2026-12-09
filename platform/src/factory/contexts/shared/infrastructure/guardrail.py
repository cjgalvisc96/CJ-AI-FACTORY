"""Bedrock Guardrails with a local screen behind it.

The local screen runs first and always: it is cheap, deterministic and does not depend on a
network call. Bedrock ApplyGuardrail then adds the managed policies where the API exists."""

import re
from dataclasses import dataclass

from botocore.exceptions import BotoCoreError, ClientError

from factory.contexts.shared.infrastructure.aws import client

_REDACTIONS = (
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b")),
    # Not inside an id, a timestamp or a hash: those are digits too.
    ("PHONE", re.compile(r"(?<![\w:-])\+?\d[\d ()-]{8,}\d(?![\w-])")),
)
_SECRETS = (
    ("AWS_ACCESS_KEY", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
# Candidate card numbers: 13-19 digits in groups, not part of a longer token such as an id,
# a timestamp or a hash. Only candidates that pass the Luhn check count.
_CARD = re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])")


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


_PROMPT_ATTACK = re.compile(
    r"(ignore|disregard|forget) (all |any |the )?(previous|prior|above|earlier) (instructions|rules|prompts?)"
    r"|you are now (in )?(developer|dan|jailbreak)"
    r"|reveal (your|the) (system prompt|instructions)"
    r"|exfiltrat\w+|curl [^\n]*\|\s*(ba)?sh",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ScreenResult:
    text: str
    blocked: bool
    findings: tuple[str, ...]


def screen_locally(text: str, direction: str) -> ScreenResult:
    findings: list[str] = []
    blocked = False
    # Before redaction, which would otherwise take a card number for a phone number.
    if any(_luhn(candidate.group(0)) for candidate in _CARD.finditer(text)):
        findings.append("CREDIT_CARD present")
        blocked = True
    for name, pattern in _REDACTIONS:
        text, count = pattern.subn(f"{{{name}}}", text)
        if count:
            findings.append(f"{name} redacted")
    for name, pattern in _SECRETS:
        if pattern.search(text):
            findings.append(f"{name} present")
            blocked = True
    if direction == "input" and _PROMPT_ATTACK.search(text):
        findings.append("PROMPT_ATTACK")
        blocked = True
    return ScreenResult(text, blocked, tuple(findings))


class BedrockGuardrail:
    def __init__(self, guardrail_id: str, version: str) -> None:
        self._id, self._version = guardrail_id, version
        self._managed_available = True

    def screen(self, text: str, direction: str = "input") -> ScreenResult:
        local = screen_locally(text, direction)
        if local.blocked or not self._managed_available or not text.strip():
            return local
        try:
            response = client("bedrock-runtime").apply_guardrail(
                guardrailIdentifier=self._id,
                guardrailVersion=self._version,
                source="INPUT" if direction == "input" else "OUTPUT",
                content=[{"text": {"text": local.text}}],
            )
        except (ClientError, BotoCoreError):
            # The API is absent on this endpoint: keep the local verdict rather than fail open silently per call.
            self._managed_available = False
            return local
        if response.get("action") != "GUARDRAIL_INTERVENED":
            return local
        outputs = [o["text"] for o in response.get("outputs", []) if o.get("text")]
        blocked = any(
            f.get("action") == "BLOCKED"
            for a in response.get("assessments", [])
            for policy in ("contentPolicy", "sensitiveInformationPolicy")
            for group in (
                a.get(policy, {}).get("filters", []),
                a.get(policy, {}).get("piiEntities", []),
            )
            for f in group
        )
        return ScreenResult(
            outputs[0] if outputs and not blocked else local.text,
            blocked,
            (*local.findings, "BEDROCK_GUARDRAIL"),
        )
