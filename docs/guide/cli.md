# CLI and SDK

Both are in the platform package (`platform/src/factory/sdk`, `presentation/cli`) and talk to
the same HTTP API as the GUI.

## CLI

```bash
cd platform
export FACTORY_URL=http://factory.cjf.localtest.me
export FACTORY_EMAIL=admin@factory.local
export FACTORY_PASSWORD=...        # .local/users.env
uv run factory --help
```

| Command | Does |
|---------|------|
| `factory submit "Title" -d "Description" [--env dev --env test] [--wait]` | submit a use case; `--wait` follows it until it ends or needs a person |
| `factory list` | list use cases |
| `factory get <id>` | one use case with runs, timeline and gates (JSON) |
| `factory approvals` | gates waiting for a person |
| `factory decide <gate> approved\|rework\|rejected [-f text] [--target-stage spec]` | decide a gate |
| `factory feedback <id> "text" [--kind comment\|rework\|rejected]` | comment, send back or stop |
| `factory environments` | what runs where |
| `factory findings` | triaged signals |
| `factory autonomy` | the effective matrix |
| `factory kill-switch on\|off` | stop or resume all autonomous progress (administrators) |
| `factory metrics` | KPIs, token usage and queue depth (JSON) |

`FACTORY_TOKEN` can replace e-mail and password.

## SDK

```python
from factory.sdk.client import FactoryClient

client = FactoryClient("http://factory.cjf.localtest.me")
client.login("admin@factory.local", password)
use_case_id = client.submit("Add CSV export", "Orders can be exported as CSV")
for gate in client.approvals():
    if gate["canDecide"]:
        client.decide(gate["id"], "approved")
```

Errors are raised as `FactoryError` with the HTTP status and the API's message.

## Channels

Chat, mail and generic webhooks post to the channel adapters, a separate internet-facing
service that can only publish events:

```bash
curl -X POST http://channels.cjf.localtest.me/channels/webhook \
  -H "X-Factory-Secret: $SECRET" -H 'Content-Type: application/json' \
  -d '{"sender": "ana", "title": "Export orders", "text": "As CSV, from the orders page"}'
```

Add `/messages` to the address to have a message only monitored, or `/recordings` to send a
call transcript (`title`, `transcript`, optional `participants`, `organizer`, `recordingUrl`).
Neither opens a request; workflows react to them.

Supported payload shapes: `slack` (Events API), `teams`, `email` (SES inbound), `whatsapp`
(Cloud API), `webhook`. `POST /channels/alertmanager` accepts Alertmanager's webhook format
and also takes the secret as a bearer token. The secret is `factory/<env>/channels` in
Secrets Manager.
