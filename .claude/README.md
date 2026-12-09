# Harness

Guidance for AI coding agents (and people) working in this repository. It is loaded by Claude
Code automatically; other agents should read it first.

| Path | What it is |
|------|------------|
| `rules/architecture.md` | The boundaries that must hold: bounded contexts, layering, the trust zones of the factory |
| `rules/coding-style.md` | Python, HCL, Helm and TypeScript conventions |
| `rules/testing.md` | Test tiers, fakes, the coverage gate |
| `rules/infrastructure.md` | Terragrunt/OpenTofu, GitOps and secret-handling rules |
| `commands/quality-gate.md` | The pre-merge gate (`task check`) |
| `skills/` | Step-by-step recipes for the recurring changes |
| `../.agents/` | Role definitions for multi-agent work on this repo |

## Orientation

- `infra-modules/` OpenTofu modules, `infra-live/` Terragrunt units and stacks per account.
- `platform/` the factory's code (`src/factory`), GUI (`gui`), Helm chart (`charts/factory`), evals.
- `repos/` content of the Git repositories the factory itself uses (`gitops-factory`,
  `gitops-demo`, `demo-app`); `scripts/seed.sh` publishes them to Gitea.
- `docs/` architecture, ADRs, runbooks and the plan-coverage matrix.

Everything runs locally against Floci (AWS emulator): `task up` builds the whole thing.
Tools are pinned in `mise.toml`; run them through `mise exec --` or the Taskfile.

## Non-negotiables

1. `task check` is green before a change is proposed. Do not relax a linter, a contract or the
   coverage threshold to get there.
2. Nothing reaches a cluster except through Git and Argo CD. No `kubectl apply`, no `helm install`.
3. Agents of the factory never get cluster-admin, infrastructure-apply or long-lived credentials.
4. Secrets are never written to Git, logs, or the event bus.
