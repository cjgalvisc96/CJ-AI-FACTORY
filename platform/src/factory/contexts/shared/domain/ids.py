import hashlib
import secrets
from datetime import UTC, datetime


def new_id(prefix: str) -> str:
    """Sortable, URL-safe identifier: `<prefix>-<utc timestamp>-<random>`."""
    return f"{prefix}-{datetime.now(UTC):%Y%m%d%H%M%S}-{secrets.token_hex(3)}"


def fingerprint(*parts: str) -> str:
    """Stable short hash used for idempotency keys and finding dedupe."""
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:24]
