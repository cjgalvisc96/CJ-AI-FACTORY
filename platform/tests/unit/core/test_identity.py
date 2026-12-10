import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from factory.contexts.shared.domain.errors import ForbiddenError
from factory.core.identity import OidcIdentity

ISSUER = "https://sso.test/realms/factory"
AUDIENCE = "factory-test-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key=KEY, **claims):
    body = {
        "iss": ISSUER,
        "aud": ["account", AUDIENCE],
        "sub": "5f0c",
        "exp": int(time.time()) + 300,
        **claims,
    }
    return jwt.encode({k: v for k, v in body.items() if v is not None}, key, algorithm="RS256")


@pytest.fixture
def identity():
    return OidcIdentity(ISSUER, AUDIENCE, lambda _token: KEY.public_key())


def test_a_person_is_known_by_e_mail_and_by_the_groups_in_the_token(identity):
    principal = identity.authenticate(
        token(email="ana@x.test", preferred_username="ana", groups=["approvers", "admins"])
    )

    assert principal.id == "ana@x.test"
    assert principal.groups == frozenset({"approvers", "admins"})
    assert principal.is_admin


def test_a_program_is_known_by_its_service_account_and_has_no_groups(identity):
    principal = identity.authenticate(token(preferred_username="service-account-ci"))

    assert (principal.id, principal.groups) == ("service-account-ci", frozenset())


def test_without_a_name_the_subject_identifies_the_caller(identity):
    assert identity.authenticate(token()).id == "5f0c"


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "argocd"},
        {"aud": "factory-prod-api"},
        {"iss": "https://sso.test/realms/other"},
        {"exp": int(time.time()) - 10},
        {"sub": None},
        {"aud": None},
    ],
    ids=["another tool", "another environment", "another realm", "expired", "no subject", "no aud"],
)
def test_tokens_meant_for_someone_else_or_out_of_date_are_refused(identity, claims):
    with pytest.raises(ForbiddenError, match="invalid token"):
        identity.authenticate(token(**claims))


def test_a_token_signed_by_another_key_is_refused(identity):
    with pytest.raises(ForbiddenError, match="invalid token"):
        identity.authenticate(token(key=OTHER_KEY))


def test_a_token_whose_key_cannot_be_found_is_refused():
    def unknown(_token):
        raise jwt.PyJWKClientError("no matching key")

    with pytest.raises(ForbiddenError, match="no matching key"):
        OidcIdentity(ISSUER, AUDIENCE, unknown).authenticate(token())


def test_something_that_is_not_a_token_is_refused(identity):
    with pytest.raises(ForbiddenError):
        identity.authenticate("not-a-token")
