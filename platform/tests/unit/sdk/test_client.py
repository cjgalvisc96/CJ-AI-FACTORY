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
        status, body = self.responses.get((request.method, request.url.path), (200, {}))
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


def test_login_stores_the_access_token_for_later_calls():
    client, server = make_client(
        {("POST", "/api/v1/auth/login"): (200, {"accessToken": "fresh"})}, token=None
    )

    assert client.login("ana@x.test", "pw") == "fresh"
    assert server.last_body == {"email": "ana@x.test", "password": "pw"}

    client.me()

    assert client.token == "fresh"
    assert server.last.headers["authorization"] == "Bearer fresh"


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


def test_a_failed_login_does_not_set_a_token():
    client, _ = make_client(
        {("POST", "/api/v1/auth/login"): (403, {"message": "wrong e-mail or password"})}, token=None
    )

    with pytest.raises(FactoryError, match="403: wrong e-mail or password"):
        client.login("ana@x.test", "nope")

    assert client.token is None


def test_login_prefers_the_id_token_because_it_carries_email_and_groups():
    client, server = make_client(
        {("POST", "/api/v1/auth/login"): (200, {"accessToken": "access", "idToken": "identity"})},
        token=None,
    )

    assert client.login("ana@x.test", "pw") == "identity"

    client.me()
    assert server.last.headers["authorization"] == "Bearer identity"


@pytest.mark.parametrize("id_token", [None, ""])
def test_login_falls_back_to_the_access_token_without_an_id_token(id_token):
    client, _ = make_client(
        {("POST", "/api/v1/auth/login"): (200, {"accessToken": "access", "idToken": id_token})},
        token=None,
    )

    assert client.login("ana@x.test", "pw") == "access"
    assert client.token == "access"
