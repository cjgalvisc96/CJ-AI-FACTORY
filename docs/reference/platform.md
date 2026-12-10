# Platform code

Python 3.12, one package (`platform/src/factory`), one image, several processes.

## Processes

| Process | Module | Namespace |
|---------|--------|-----------|
| API | `presentation/api/main.py` | `factory-system` |
| Channel adapters | `presentation/channels/main.py` | `factory-system` |
| Workers (approval service, workflow starter, workflow worker for integrations, each agent) | `presentation/workers/main.py <name>` | `factory-system`, `factory-agents` |
| Sandbox | `sandbox/main.py` | `sandboxes` |
| CLI | `presentation/cli/main.py` | your terminal |

## Bounded contexts

| Context | Owns | Key types |
|---------|------|-----------|
| `shared` | kernel | `DomainError`, event envelope, `Stage`, ports for events, queues, clock, guardrail |
| `usecases` | the aggregate and its journal | `UseCase`, `StageRun`, `UseCaseService`, `compute_kpis` |
| `governance` | gates and autonomy | `AutonomyMode`, `Gate`, `GovernanceService` |
| `agents` | the six agents | `AgentRunner`, `Reasoner`, one application class per agent |
| `channels` | inbound normalisation | `ChannelService` |
| `integrations` | connections to other systems, workflows over them | `IntegrationService`, `WorkflowService`, `WorkflowRunner` |

Contexts do not import each other. What one needs from another it declares as a port in its
own `domain/ports.py`, and `core/bridges.py` implements it. `core/container.py` is the only
module that knows every adapter.

## Contracts

Enforced by import-linter (`platform/pyproject.toml`) and AST tests in `tests/architecture`:

1. `infrastructure → application → domain`, never the reverse.
2. Bounded contexts are independent.
3. `domain` and `application` import no framework or SDK.
4. `presentation` talks to application services; only `*/main.py` touches the container.
5. `sandbox` imports nothing from the control plane.

## Conventions

- Domain objects are dataclasses; ports are `typing.Protocol`; there is no ORM.
- Expected failures are `DomainError` subclasses; presentation maps them to HTTP status.
- Wire formats are camelCase, Python is snake_case, translation happens at the edge.
- Handlers are idempotent: the task token is claimed before acting.
- Logs are JSON lines; `print` only in the sandbox and the CLI.

## Tests

| Tier | Where | Uses |
|------|-------|------|
| Unit | `tests/unit` | hand-written fakes from `tests/support`; a `ScriptedLlm` plays the model |
| Architecture | `tests/architecture` | import-linter and AST checks |
| Integration | `tests/integration` | the emulator; skipped unless `AWS_ENDPOINT_URL` is set |

Branch coverage must be at least 97 %, measured over domain, application, presentation,
bridges, the sandbox workspace and the SDK. Adapters are covered by the integration tier.

## GUI

`platform/gui`: Vite, React, TypeScript in strict mode, no state library. `src/api.ts` is the
only file that knows URLs.
