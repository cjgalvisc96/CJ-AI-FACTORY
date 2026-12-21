# CJ AI Factory

A software factory in which AI agents take a request from a person, or an alert from
production, to running software — with humans deciding exactly as much as policy says they must.

It is designed for AWS (EKS, Step Functions, Bedrock, Argo CD) and runs end to end on a laptop
against [Floci](https://github.com/floci-io/floci), an AWS emulator that starts real Kubernetes
clusters for EKS. No AWS account is needed.

![The Work view](docs/screenshots/gui-work.png)

## How it works

```mermaid
flowchart LR
  R[Request] --> I[Intake] --> S[Spec] --> C[Implement] --> V[Verify] --> D[Release<br/>dev → test → staging → prod] --> M[Monitoring]
  M -. alert .-> O[Ops triage] --> I
```

- **One workflow per use case.** A Step Functions execution drives every stage as
  *agent task → gate → route*.
- **Gates are policy.** Cedar policies in Verified Permissions answer each gate with `AUTO`,
  `NOTIFY`, `APPROVAL` or `DISABLED`. The default is approval; risk flags only raise scrutiny.
- **Model-written code runs in a sandbox.** A single-use Kubernetes Job with a short-lived Git
  token pushes one branch; CI and a separate verification agent judge it.
- **Releases are Git commits.** The release agent writes an image digest to the GitOps
  repository. Argo CD applies it, Argo Rollouts decides whether it survives.
- **People stay in control.** Comment, send work back to any stage, stop a use case, or engage
  the kill switch, from the GUI, the CLI or the API.

## Quick start

Requirements: Docker, [mise](https://mise.jdx.dev), about 8 GB of free memory, ports 80 and
4566 free.

```bash
mise install
mise exec -- task up      # about 20 minutes the first time
```

Then open:

| What | URL |
|------|-----|
| Factory GUI | <http://factory.cjf.localtest.me> (`admin@factory.local`, password in `.local/users.env`) |
| Keycloak (single sign-on for everything below) | <http://sso.cjf.localtest.me> |
| Gitea | <http://gitea.cjf.localtest.me> |
| Argo CD | <http://argocd.cjf.localtest.me> |
| Grafana | <http://grafana.cjf.localtest.me> |
| Kanboard (tickets; its own login, in secret `shared/kanboard/admin`) | <http://tickets.cjf.localtest.me> |
| Demo app | <http://demo-dev.cjf.localtest.me> |

Press **New request**, describe a small change to the demo app, and watch it move.
`mise exec -- task down` removes everything. Details: [Getting started](docs/getting-started.md).

## What you get

| | |
|---|---|
| ![A request](docs/screenshots/gui-request.png) | ![Workflows](docs/screenshots/gui-workflows.png) |
| A request: its track, the step that needs you, history | Gates reserved for a person |
| ![Autonomy and policy](docs/screenshots/gui-governance.png) | ![Argo CD](docs/screenshots/argocd-applications.png) |
| The autonomy matrix and its Cedar policies | Four clusters delivered by one Argo CD |

More in the [screenshot gallery](docs/screenshots.md).

## Repository layout

| Path | Contents |
|------|----------|
| `infra-modules/` | OpenTofu modules, free of environment data |
| `infra-live/` | Terragrunt units and stacks per account |
| `platform/` | the factory: Python package (DDD modular monolith), React GUI, Helm chart, tests |
| `repos/` | content of the Git repositories the factory uses: `gitops-factory`, `gitops-demo`, `demo-app` |
| `ci/runner/` | toolbox image of the CI runner |
| `scripts/`, `tools/` | bootstrap, image build, seeding, screenshots |
| `.claude/`, `.agents/` | rules, skills and roles for AI agents working on this repository |
| `docs/` | documentation (MkDocs) |

## Common tasks

```bash
task check              # the full quality gate: ruff, pyright, vulture, import-linter, tests (≥ 97 %), GUI, HCL, Helm
task test:unit          # unit and architecture tests
task images             # rebuild and roll out the platform
task infra:apply DIR=factory-dev
task e2e                # one request from submission to production, every guarantee checked
task docs:serve         # documentation at http://127.0.0.1:8000
task docs:screenshots   # re-capture the screenshots with Playwright
```

`task --list` shows all of them.

## Documentation

| Topic | Page |
|-------|------|
| A use case from request to release, with screenshots | [docs/guide/walkthrough.md](docs/guide/walkthrough.md) |
| Accounts, clusters, code structure | [docs/architecture.md](docs/architecture.md) |
| Workflow, gates, interrupts | [docs/workflow.md](docs/workflow.md) |
| Autonomy modes and Cedar policies | [docs/governance.md](docs/governance.md) |
| Agents and sandboxes | [docs/agents.md](docs/agents.md) |
| Security model | [docs/security.md](docs/security.md) |
| Infrastructure, GitOps, CI, API, events | [docs/reference/](docs/reference/) |
| Observability, runbooks, development | [docs/operations/](docs/operations/) |
| Decisions | [docs/adr/](docs/adr/index.md) |

## Status

The local factory has been run end to end: request, ticket, spec, sandbox, pull request, CI,
verification, business approval, a developer's merge, signed image, promotion of one digest through dev, test and staging, a
human approval and a release pull request for prod; alerts come back in as findings and new
use cases. `task e2e` repeats all of it and checks each guarantee on the way.

Limits you should know before relying on it:

- **The model is a stub.** Floci's Bedrock returns canned text, so agents use deterministic
  fallbacks and the sandbox's code change is a placeholder. A real model can be plugged in
  through an opt-in proxy ([Getting started](docs/getting-started.md#using-a-real-model)).
- **Never applied to real AWS accounts.** `factory-prod` is defined and not applied.
- Rollback of an unhealthy release and the retry on red CI are unit-tested but were not
  provoked on the running factory. Evals, CI for this repository and signature verification
  at admission are not built yet.

The full list is in [Plan coverage](docs/plan-coverage.md).
