import json

import httpx
import pytest

from factory.sdk.client import FactoryClient, FactoryError


class Server:
    """Records requests and answers them from a table of canned responses."""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.responses.get((request.method, request.url.path), (200, {}))
        status, body = answer.pop(0) if isinstance(answer, list) else answer
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    @property
    def last(self):
        return self.requests[-1]

    @property
    def last_body(self):
        return json.loads(self.last.content)


def make_client(responses=None, token="tok"):
    server = Server(responses)
    client = FactoryClient("https://factory.test/", token, httpx.MockTransport(server))
    return client, server


def test_calls_are_sent_to_the_v1_api_with_the_bearer_token():
    client, server = make_client({("GET", "/api/v1/me"): (200, {"id": "ana"})})

    assert client.me() == {"id": "ana"}

    assert str(server.last.url) == "https://factory.test/api/v1/me"
    assert server.last.headers["authorization"] == "Bearer tok"


def test_without_a_token_no_authorization_header_is_sent():
    client, server = make_client(token=None)

    client.use_cases()

    assert "authorization" not in server.last.headers


def test_submit_returns_the_new_use_case_id():
    client, server = make_client({("POST", "/api/v1/usecases"): (202, {"id": "uc-9"})})

    assert client.submit("Add export", "as CSV", "shop", ["dev"]) == "uc-9"
    assert server.last_body == {
        "title": "Add export",
        "description": "as CSV",
        "project": "shop",
        "environments": ["dev"],
    }

    client.submit("Only a title")
    assert server.last_body == {
        "title": "Only a title",
        "description": "",
        "project": None,
        "environments": None,
    }


def test_feedback_returns_what_happened():
    client, server = make_client(
        {("POST", "/api/v1/usecases/uc-1/feedback"): (200, {"result": "interrupted"})}
    )

    assert client.feedback("uc-1", "rework", "redo", "spec") == "interrupted"
    assert server.last_body == {"kind": "rework", "text": "redo", "targetStage": "spec"}


def test_decide_posts_the_decision_and_returns_the_gate():
    client, server = make_client(
        {
            ("POST", "/api/v1/approvals/gate-1/decision"): (
                200,
                {"id": "gate-1", "status": "APPROVED"},
            )
        }
    )

    assert client.decide("gate-1", "approved", "ok") == {"id": "gate-1", "status": "APPROVED"}
    assert server.last_body == {"decision": "approved", "feedback": "ok", "targetStage": None}


@pytest.mark.parametrize(
    ("call", "path", "payload"),
    [
        (lambda c: c.use_cases(), "/api/v1/usecases", [{"id": "uc-1"}]),
        (lambda c: c.use_case("uc-1"), "/api/v1/usecases/uc-1", {"id": "uc-1", "runs": []}),
        (lambda c: c.approvals(), "/api/v1/approvals", [{"id": "gate-1"}]),
        (lambda c: c.environments(), "/api/v1/environments", [{"environment": "dev"}]),
        (lambda c: c.findings(), "/api/v1/findings", [{"id": "fnd-1"}]),
        (lambda c: c.autonomy(), "/api/v1/autonomy", {"killSwitch": False, "matrix": []}),
        (lambda c: c.policies(), "/api/v1/policies", [{"id": "p1"}]),
        (lambda c: c.summary(), "/api/v1/metrics/summary", {"kpis": {}}),
    ],
)
def test_read_calls_return_the_servers_json(call, path, payload):
    client, server = make_client({("GET", path): (200, payload)})

    assert call(client) == payload
    assert (server.last.method, server.last.url.path) == ("GET", path)


def test_update_policy_puts_the_statement():
    client, server = make_client()

    assert client.update_policy("release-prod", "permit;") is None

    assert (server.last.method, server.last.url.path) == ("PUT", "/api/v1/policies/release-prod")
    assert server.last_body == {"statement": "permit;"}


@pytest.mark.parametrize("on", [True, False])
def test_kill_switch_puts_the_state(on):
    client, server = make_client()

    client.kill_switch(on)

    assert (server.last.method, server.last.url.path) == ("PUT", "/api/v1/admin/kill-switch")
    assert server.last_body == {"on": on}


def test_an_api_error_carries_status_and_message():
    client, _ = make_client(
        {("GET", "/api/v1/usecases/uc-nope"): (404, {"error": "NotFoundError", "message": "gone"})}
    )

    with pytest.raises(FactoryError) as raised:
        client.use_case("uc-nope")

    assert (raised.value.status, raised.value.message) == (404, "gone")
    assert str(raised.value) == "404: gone"


def test_an_error_without_message_field_carries_the_raw_body():
    client, _ = make_client({("GET", "/api/v1/me"): (422, {"detail": "bad"})})

    with pytest.raises(FactoryError) as raised:
        client.me()

    assert raised.value.status == 422
    assert json.loads(raised.value.message) == {"detail": "bad"}


def test_an_error_that_is_not_json_carries_the_text():
    client, _ = make_client({("GET", "/api/v1/me"): (502, "Bad Gateway")})

    with pytest.raises(FactoryError) as raised:
        client.me()

    assert (raised.value.status, raised.value.message) == (502, "Bad Gateway")


SSO = "https://sso.test/realms/factory"
CONFIG = ("GET", "/api/v1/auth/config")
DISCOVERY = ("GET", "/realms/factory/.well-known/openid-configuration")
TOKEN = ("POST", "/realms/factory/token")
DEVICE = ("POST", "/realms/factory/device")
SIGN_IN = {
    CONFIG: (200, {"issuer": SSO, "clientId": "gui", "cliClientId": "cli"}),
    DISCOVERY: (
        200,
        {"token_endpoint": f"{SSO}/token", "device_authorization_endpoint": f"{SSO}/device"},
    ),
}


def form(request):
    return dict(pair.split("=") for pair in request.content.decode().split("&"))


def test_a_program_signs_in_with_its_client_credentials_at_the_single_sign_on():
    client, server = make_client({**SIGN_IN, TOKEN: (200, {"access_token": "fresh"})}, token=None)

    assert client.login_as_client("ci", "s3cret") == "fresh"
    assert str(server.last.url) == f"{SSO}/token"
    assert form(server.last) == {
        "grant_type": "client_credentials",
        "client_id": "ci",
        "client_secret": "s3cret",
    }

    client.me()
    assert server.last.headers["authorization"] == "Bearer fresh"


def test_refused_client_credentials_do_not_set_a_token():
    client, _ = make_client(
        {**SIGN_IN, TOKEN: (401, {"error": "unauthorized_client", "error_description": "no"})},
        token=None,
    )

    with pytest.raises(FactoryError) as raised:
        client.login_as_client("ci", "wrong")

    assert (raised.value.status, raised.value.message) == (401, "no")
    assert client.token is None


def test_sign_in_fails_clearly_when_the_single_sign_on_is_down():
    client, _ = make_client({**SIGN_IN, DISCOVERY: (503, "down")}, token=None)

    with pytest.raises(FactoryError) as raised:
        client.login_as_client("ci", "s3cret")

    assert raised.value.message == "the single sign-on is not answering"


def test_a_person_signs_in_from_a_terminal_by_approving_a_code_in_a_browser():
    device = {
        "device_code": "dev-1",
        "user_code": "ABCD-EFGH",
        "verification_uri": f"{SSO}/device",
        "verification_uri_complete": f"{SSO}/device?user_code=ABCD-EFGH",
        "interval": 2,
    }
    client, server = make_client(
        {
            **SIGN_IN,
            DEVICE: (200, device),
            TOKEN: [
                (400, {"error": "authorization_pending"}),
                (400, {"error": "slow_down"}),
                (200, {"access_token": "mine"}),
            ],
        },
        token=None,
    )
    announced, waits = [], []

    token = client.login_on_device(lambda *shown: announced.append(shown), waits.append)

    assert token == client.token == "mine"
    assert announced == [(f"{SSO}/device?user_code=ABCD-EFGH", "ABCD-EFGH")]
    assert waits == [2.0, 2.0, 7.0]
    assert form(server.last)["device_code"] == "dev-1"
    assert form(server.last)["client_id"] == "cli"


def test_a_denied_device_sign_in_is_an_error():
    device = {"device_code": "dev-1", "user_code": "ABCD", "verification_uri": f"{SSO}/device"}
    client, _ = make_client(
        {**SIGN_IN, DEVICE: (200, device), TOKEN: (400, {"error": "access_denied"})}, token=None
    )
    announced = []

    with pytest.raises(FactoryError) as raised:
        client.login_on_device(lambda *shown: announced.append(shown), lambda _: None)

    assert raised.value.message == "access_denied"
    assert announced == [(f"{SSO}/device", "ABCD")]


def test_device_sign_in_needs_a_client_that_allows_it():
    client, _ = make_client({**SIGN_IN, DEVICE: (400, "not allowed")}, token=None)

    with pytest.raises(FactoryError) as raised:
        client.login_on_device(lambda *_: None, lambda _: None)

    assert raised.value.status == 400
    assert raised.value.message == "not allowed"


def test_a_token_answer_without_a_token_is_refused():
    client, _ = make_client({**SIGN_IN, TOKEN: (200, {})}, token=None)

    with pytest.raises(FactoryError) as raised:
        client.login_as_client("ci", "s3cret")

    assert raised.value.message == "sign-in was refused"
