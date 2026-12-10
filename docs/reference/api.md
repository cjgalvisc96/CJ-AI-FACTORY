# HTTP API

Base path `/api/v1`. All routes except `/auth/config` need `Authorization: Bearer <access token>`, issued by the
single sign-on for this environment's API.
Bodies and responses are camelCase JSON. FastAPI serves the OpenAPI document at `/docs`.

| Method | Path | Who | Does |
|--------|------|-----|------|
| GET | `/auth/config` | anyone | where to sign in: the issuer and the client ids of the GUI and the CLI |
| GET | `/me` | signed in | the caller's e-mail and groups |
| GET | `/usecases` | signed in | list |
| POST | `/usecases` | signed in | submit; answers `202` with the id |
| GET | `/usecases/{id}` | signed in | detail with runs, timeline and gates |
| POST | `/usecases/{id}/feedback` | signed in | comment, send back or stop |
| GET | `/approvals` | signed in | gates waiting for a person, with `canDecide` |
| POST | `/approvals/{gateId}/decision` | allowed by policy | approve, rework or reject |
| GET | `/environments` | signed in | deployment ledger per project and environment |
| GET | `/findings` | signed in | triaged signals |
| GET | `/autonomy` | signed in | the effective matrix and the kill switch |
| GET | `/policies` | signed in | Cedar policies |
| PUT | `/policies/{id}` | admins | replace a policy statement |
| PUT | `/admin/kill-switch` | admins | engage or release |
| GET | `/metrics/summary` | signed in | KPIs, token usage, queue depth, and per request the models used with tokens and cost |
| GET | `/integrations/catalog` | signed in | kinds of integration, their settings, actions and inbound address |
| GET | `/integrations` | signed in | connected integrations, without credentials |
| POST | `/integrations` | admins | connect one; secret settings go to Secrets Manager |
| PUT | `/integrations/{id}` | admins | change it; an empty secret field keeps the stored value |
| DELETE | `/integrations/{id}` | admins | disconnect; `409` while a workflow uses it |
| POST | `/integrations/{id}/test` | admins | `202`; the worker runs its first action with sample content |
| GET | `/workflows/triggers` | signed in | events a workflow can start from, and the conditions |
| GET | `/workflows` | signed in | list |
| POST | `/workflows` | admins | create |
| PUT | `/workflows/{id}` | admins | change, or turn on and off |
| DELETE | `/workflows/{id}` | admins | delete |
| POST | `/workflows/{id}/test` | admins | `202`; the worker runs it once with a sample event |
| GET | `/workflows/deliveries` | signed in | the latest runs with the outcome of each step |

Credentials are write-only through the API: no route returns them, and the API's role cannot
read them. Tests are asynchronous because the API never calls another system itself.

## Examples

```bash
B=http://factory.cjf.localtest.me/api/v1
T=$(cd platform && uv run factory login)   # or a client-credentials token for a program

curl -s $B/usecases -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
  -d '{"title":"Export orders as CSV","description":"From the orders page"}'

curl -s $B/approvals -H "Authorization: Bearer $T"
curl -s $B/approvals/<gateId>/decision -H "Authorization: Bearer $T" \
  -H 'Content-Type: application/json' -d '{"decision":"approved"}'
```

## Errors

```json
{ "error": "NotFound", "message": "use case uc-… does not exist" }
```

| Status | Meaning |
|--------|---------|
| 401 | missing or invalid token |
| 403 | policy does not allow this caller |
| 404 | unknown use case, gate or policy |
| 409 | the gate was already decided, or the use case is closed |
| 422 | invalid input or unknown environment |

Text that trips the input guardrail is not refused here: intake flags it and policy holds the use
case for a person. The channel adapters, which face the outside world, do refuse it with `422`.
