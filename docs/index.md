# CJ AI Factory

A software factory in which AI agents take a request from a person (or an alert from
production) to running software, with humans deciding exactly as much as policy says they must.

It is built for AWS: one EKS cluster per trust zone, Step Functions as the workflow engine,
Bedrock for models, Argo CD for delivery. The whole thing also runs on a laptop against
[Floci](https://github.com/floci-io/floci), an AWS emulator that starts real Kubernetes clusters
for EKS. This documentation describes what is in the repository and what was observed running.

![The pipeline board](screenshots/gui-pipeline.png)

## What it does

```mermaid
flowchart LR
  R[Request<br/>GUI, API, chat, mail] --> I[Intake<br/>ticket]
  A[Alert or finding] --> O[Ops triage] --> I
  I --> S[Spec] --> C[Implement<br/>sandbox job, pull request, CI]
  C --> V[Verify] --> D[Release<br/>dev → test → staging → prod]
  D --> M[Monitoring]
  M -.-> A
```

Between every two boxes there is a **gate**. A gate is answered by policy (`AUTO`, `NOTIFY`)
or by a person (`APPROVAL`), or it stops the work (`DISABLED`). People can also comment, send
work back to any earlier stage, or stop a use case at any moment.

## Where to start

| If you want to | Read |
|----------------|------|
| run it | [Getting started](getting-started.md) |
| see it work | [A use case, end to end](guide/walkthrough.md) |
| understand the design | [Architecture](architecture.md) and the [decisions](adr/index.md) |
| know what is real and what is emulated | [Plan coverage](plan-coverage.md) |
| change it | [Development and quality gate](operations/development.md) |

## Repository layout

| Path | Contents |
|------|----------|
| `infra-modules/` | OpenTofu modules. No environment data |
| `infra-live/` | Terragrunt units and stacks per account and region |
| `platform/` | The factory: Python package, GUI, Helm chart, tests |
| `repos/` | Content of the Git repositories the factory uses: `gitops-factory`, `gitops-demo`, `demo-app` |
| `ci/runner/` | Toolbox image of the Gitea Actions runner |
| `scripts/` | Bootstrap, image build, seeding, screenshots, teardown |
| `.claude/`, `.agents/` | Rules, skills and roles for AI agents working on this repository |
| `docs/` | This site |

!!! warning "Status"
    The factory runs end to end locally, but with a **stub model**: Floci's Bedrock returns
    canned text, so agents fall back to deterministic behaviour and the code change a sandbox
    makes is a placeholder. See [Plan coverage](plan-coverage.md) for every such limit.
