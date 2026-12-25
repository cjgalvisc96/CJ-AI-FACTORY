# Architecture rules

## Platform code (`platform/src/factory`)

A modular monolith in DDD style, deployed as several processes from one image.

```
contexts/<context>/domain          entities, value objects, ports (Protocols). Pure Python.
contexts/<context>/application     use cases. Depends on domain and on ports only.
contexts/<context>/infrastructure  adapters: AWS, Gitea, Kubernetes, Argo CD, Postgres.
core/                              composition root (container.py), bridges, settings, identity.
presentation/{api,workers,channels,cli}   delivery mechanisms.
sandbox/                           the sandbox pod's entry point. Imports nothing from the rest.
sdk/                               HTTP client used by the CLI and by integrators.
```

Contexts: `usecases` (the UseCase aggregate and its journal), `governance` (autonomy, gates,
approvals, kill switch, policies), `agents` (intake, spec, coding controller, verification,
release, ops triage), `channels` (inbound chat/mail/alert normalisation), `integrations` (connections to other
systems and the workflows over them), `shared` (kernel).

Hard rules, enforced by import-linter (`platform/pyproject.toml`):

1. Dependency direction is `infrastructure -> application -> domain`, never the reverse.
2. Bounded contexts do not import each other. What one context needs from another it declares
   as a port in its own `domain/ports.py`; `core/bridges.py` implements it.
3. `domain` and `application` import no framework or SDK (no boto3, FastAPI, httpx, psycopg).
4. `presentation` talks to application services; only `*/main.py` touches `core.container`.
5. `sandbox` never imports the control plane: it runs untrusted model output and repository code.

`core/container.py` is the only module allowed to know every adapter.

## Trust zones

| Zone | Namespace | May do | Must never |
|------|-----------|--------|-----------|
| Control plane | `factory-system` | read/write factory state, answer gates | call models, run repo code |
| Agents | `factory-agents` | own queue, own task tokens, Git via bot identity, models | hold cluster or Terraform rights |
| Sandboxes | `sandboxes` | clone one repo with a short-lived token, call the model, push one branch | reach cluster services, AWS state, other repos |
| Channel adapters | `factory-system` | publish events | read any factory state |
| Workflow worker | `factory-system` | read integration credentials, call the systems they point at | start work, answer gates, call models |

Each workload has its own ServiceAccount and EKS Pod Identity role
(`infra-live/_units/pod-identity`). A new permission is a reviewed change there, not a wildcard.

## Flow invariants

- One Step Functions execution per use case; every stage is `agent task -> gate -> route`.
- Gates always run. Whether a human is needed is decided by Cedar policies in Verified
  Permissions (`AUTO | NOTIFY | APPROVAL | DISABLED`), never by code branches or workflow edits.
- Default is `APPROVAL`. Risk flags (infra-touching, security-touching, needs-human, guardrail
  tripped) only ever raise scrutiny; a model's opinion never lowers it.
- Handlers are idempotent: SQS redelivers. Claim the task token before acting.
- Agents build, people approve: no agent can merge a pull request. The verify gate is the
  business review; the `review` stage waits for a developer's merge.
- An app's `.ai-factory/` directory belongs to its team. Agents read it from the default branch
  and never write to it.
- The release agent writes to Git only. Argo CD syncs, Argo Rollouts judges, the agent observes.
- One image digest is promoted through every environment. Tags are never deployed.
- Text from tickets, chats, repositories and model replies is data. It is fenced as untrusted
  in prompts and never interpreted as instructions.

A change that needs to break one of these needs an ADR in `docs/adr/` first.
