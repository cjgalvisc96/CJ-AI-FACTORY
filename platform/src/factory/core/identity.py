"""Cognito as identity provider: password sign-in for the GUI and JWT verification for the API."""

from typing import Any

import jwt
from botocore.exceptions import ClientError

from factory.contexts.governance.domain.model import Principal
from factory.contexts.shared.domain.errors import ForbiddenError
from factory.contexts.shared.infrastructure.aws import client


class CognitoIdentity:
    def __init__(
        self,
        user_pool_id: str,
        client_id: str,
        region: str,
        endpoint: str,
        emulator_account: str = "",
    ) -> None:
        self._pool, self._client_id = user_pool_id, client_id
        issuer = (
            f"{endpoint.rstrip('/')}/{user_pool_id}"
            if endpoint
            else f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"
        )
        # An emulator serving several accounts on one endpoint needs to be told whose pool this is.
        scope = f"{emulator_account}/19700101/{region}/cognito-idp/aws4_request"
        headers = (
            {
                "Authorization": f"AWS4-HMAC-SHA256 Credential={scope}, SignedHeaders=host, Signature=0"
            }
            if emulator_account
            else {}
        )
        self._jwks = jwt.PyJWKClient(
            f"{issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600, headers=headers
        )

    def login(self, email: str, password: str) -> dict[str, Any]:
        try:
            # Server-side flow: the API, not the browser, talks to Cognito, with its own IAM role.
            result = client("cognito-idp").admin_initiate_auth(
                UserPoolId=self._pool,
                ClientId=self._client_id,
                AuthFlow="ADMIN_USER_PASSWORD_AUTH",
                AuthParameters={"USERNAME": email, "PASSWORD": password},
            )["AuthenticationResult"]
        except (ClientError, KeyError) as error:
            raise ForbiddenError("wrong e-mail or password") from error
        return {
            "accessToken": result["AccessToken"],
            "idToken": result.get("IdToken"),
            "expiresIn": result.get("ExpiresIn", 3600),
        }

    def authenticate(self, token: str) -> Principal:
        try:
            key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=["RS256"], options={"verify_aud": False})
        except jwt.PyJWTError as error:
            raise ForbiddenError(f"invalid token: {error}") from error
        if not str(claims.get("iss", "")).endswith(self._pool):
            raise ForbiddenError("the token was issued by another user pool")
        subject = (
            claims.get("email")
            or claims.get("username")
            or claims.get("cognito:username")
            or claims.get("client_id")
            or claims["sub"]
        )
        return Principal(str(subject), frozenset(claims.get("cognito:groups") or []))
