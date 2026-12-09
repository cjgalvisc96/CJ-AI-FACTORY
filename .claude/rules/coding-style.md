# Coding style

General: SOLID, DRY, KISS, YAGNI. No abstraction for a need that does not exist yet. Comments
explain a non-obvious *why*; they never restate the code or narrate history.

## Python

- Python 3.12+, `uv` for dependencies (groups: `dev`, `test`, `docs`, `observability`).
- `ruff` (line length 100; rules E, F, I, N, UP, B, C4, SIM, RUF) formats and lints.
- `pyright` standard mode, no new errors. `vulture` for dead code.
- Domain objects are dataclasses; ports are `typing.Protocol`; no ORM, no base classes for reuse.
- Expected failures are `DomainError` subclasses (`contexts/shared/domain/errors.py`);
  presentation maps them to HTTP status by type. Do not raise HTTP errors below presentation.
- Wire formats are camelCase; Python is snake_case; translation happens at the edge.
- No `print` outside `sandbox/` and the CLI; use `logging` (JSON lines).

## HCL (OpenTofu / Terragrunt)

- Modules in `infra-modules/` take inputs and return outputs; no environment data, no provider
  endpoints, no backend. Pin provider versions with `~>`.
- `infra-live/` holds inputs and wiring only. Units for single components, stacks
  (`terragrunt.stack.hcl`) for an account's set. Cross-unit data flows through `dependency`
  outputs or SSM parameters, never through copy-pasted values.
- Every resource is tagged through provider `default_tags`. Name things `<prefix>-<env>-<what>`.
- IAM policies name actions and resources. `"*"` needs a comment saying why it cannot be scoped.

## Helm / Kubernetes

- Images are referenced by digest. Containers run as non-root with a read-only root filesystem
  and drop all capabilities.
- Values files carry environment differences; templates carry none.
- Anything emulator-specific is a value marked `# emulator only`, never a template branch.

## TypeScript (GUI)

- Strict mode, function components, no state library; the API client in `src/api.ts` is the
  only place that knows URLs.
