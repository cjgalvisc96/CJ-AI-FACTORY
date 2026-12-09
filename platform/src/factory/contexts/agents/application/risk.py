"""Deterministic risk signals. They only ever raise the level of scrutiny: a model saying
"not sensitive" never overrides a keyword or path that says otherwise."""

import re

_INFRA = re.compile(
    r"\b(terraform|terragrunt|opentofu|vpc|subnet|iam|role|policy|bucket|queue|sqs|sns|dynamodb|aurora|rds|"
    r"database migration|cluster|node ?pool|load ?balancer|dns|route ?53|kms|infrastructure)\b",
    re.IGNORECASE,
)
_SECURITY = re.compile(
    r"\b(auth|authn|authz|login|password|secret|token|credential|encrypt|decrypt|permission|rbac|cve|"
    r"vulnerab|injection|xss|csrf|tls|certificate|pii|gdpr)\w*",
    re.IGNORECASE,
)
_SENSITIVE_PATHS = re.compile(
    r"^\+\+\+ b/(\.gitea/|\.github/|Dockerfile|.*\.tf$|.*\.hcl$|.*secret.*|.*auth.*|charts/|infra)",
    re.MULTILINE,
)
_INFRA_PATHS = re.compile(r"^\+\+\+ b/(.*\.tf$|.*\.hcl$|infra)", re.MULTILINE)


def infra_touching(text: str) -> bool:
    return bool(_INFRA.search(text))


def security_touching(text: str) -> bool:
    return bool(_SECURITY.search(text))


def diff_touches_sensitive_paths(diff: str) -> bool:
    return bool(_SENSITIVE_PATHS.search(diff))


def diff_touches_infra(diff: str) -> bool:
    return bool(_INFRA_PATHS.search(diff))


def slug(text: str, limit: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:limit].strip("-") or "change"
