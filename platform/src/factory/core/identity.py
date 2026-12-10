"""Who a bearer token belongs to, as the single sign-on signed it (OpenID Connect)."""

from collections.abc import Callable
from typing import Any

import jwt

from factory.contexts.governance.domain.model import Principal
from factory.contexts.shared.domain.errors import ForbiddenError


class OidcIdentity:
    def __init__(self, issuer: str, audience: str, signing_key: Callable[[str], Any]) -> None:
        self._issuer, self._audience, self._signing_key = issuer, audience, signing_key

    def authenticate(self, token: str) -> Principal:
        try:
            # The audience is what keeps a token issued for another tool, or for another
            # environment's API, from being accepted here.
            claims = jwt.decode(
                token,
                self._signing_key(token),
                algorithms=["RS256"],
                issuer=self._issuer,
                audience=self._audience,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise ForbiddenError(f"invalid token: {error}") from error
        subject = claims.get("email") or claims.get("preferred_username") or claims["sub"]
        return Principal(str(subject), frozenset(claims.get("groups") or []))
