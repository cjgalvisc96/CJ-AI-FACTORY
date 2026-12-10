# Architecture

## Accounts and clusters

Workloads of different trust levels never share an AWS account or a cluster.

```mermaid
flowchart TB
  subgraph mgmt[management 100000000001]
    ORG[Organization, OUs, SCPs]
  end
  subgraph sec[security 100000000002]
    LZ[Audit landing zone]
  end
  subgraph hub[shared-tooling 000000000000]
    HUB[EKS hub] --- ARGO[Argo CD]
    HUB --- GITEA[Gitea + Actions runner]
    HUB --- SSO[Keycloak single sign-on]
    ECR[(ECR)]
  end
  subgraph fdev[factory-dev 200000000001]
    F[EKS factory-dev<br/>API, GUI, agents, sandboxes]
    AWS1[Step Functions, EventBridge, SQS,<br/>DynamoDB, Aurora, S3,<br/>Verified Permissions, Bedrock]
  end
  subgraph nonprod[app-nonprod 300000000001]
    N[EKS app-nonprod<br/>demo-dev, demo-test, demo-staging]
  end
  subgraph prod[app-prod 300000000002]
    P[EKS app-prod<br/>demo-prod]
  end
  ARGO -- IAM, EKS access entry --> F
  ARGO -- IAM --> N
  ARGO -- IAM --> P
  F -- Git commits only --> GITEA
  GITEA -- images --> ECR
```

| Account | Purpose |
|---------|---------|
| management | Organization, organizational units, service control policies |
| security | audit and log landing zone |
| shared-tooling | the hub: Argo CD, the Git host and CI, the image registry |
| factory-dev, factory-prod | one factory each: its cluster and its AWS services |
| app-nonprod, app-prod | the clusters the factory delivers applications to |

`factory-prod` is defined as a stack and not applied locally.

## Inside a factory

```mermaid
flowchart LR
  subgraph system[factory-system]
    GUI --> API
    CH[channel adapters]
    APP[approval service]
    WS[workflow starter]
  end
  subgraph agents[factory-agents]
    IN[intake] & SP[spec] & CO[coding controller] & VE[verification] & RE[release] & OP[ops triage]
  end
  subgraph sandboxes
    JOB[sandbox Job]
  end
  API & CH -- events --> EB((EventBridge))
  EB --> Q1[[usecase-intake]] --> WS --> SFN{{Step Functions}}
  SFN -- task token --> QA[[agent-tasks-*]] --> agents
  SFN -- task token --> QG[[approval-requests]] --> APP
  APP -- is this AUTO? --> AVP[(Verified Permissions)]
  API -- human decision --> SFN
  CO --> JOB
  EB --> Q2[[ops-findings]] --> OP
```

- **Step Functions** owns the order of things. Every state is an SQS message carrying a task
  token; the worker answers the token when it is done. Nothing polls the workflow.
- **EventBridge** carries facts (`usecase.requested`, `stage.succeeded`, `approval.requested`,
  `finding.detected`, …) in one envelope with a schema version.
- **DynamoDB** (one table) holds use cases, stage runs, timelines, gates, the deployment
  ledger, findings and idempotency claims. **Aurora** holds token and stage metrics.
  **S3** holds artifacts (specs) and the append-only audit log of every model exchange.
- **KEDA** scales each agent on the depth of its own queue.
- **External Secrets** turns Secrets Manager entries into Kubernetes Secrets.

## Code structure

The platform is a modular monolith built as one image; the command selects the process.

```
platform/src/factory/
  contexts/
    shared/       kernel: errors, ids, event envelope, stages, common ports and AWS adapters
    usecases/     the UseCase aggregate, stage runs, timeline, KPIs
    governance/   autonomy modes, gates, approvals, feedback, kill switch, policy editing
    agents/       intake, spec, coding controller, verification, release, ops triage
    channels/     chat, mail, webhook and alert payloads normalised into events
    integrations/ connections to other systems and the workflows that run over them
  core/           composition root, cross-context bridges, settings, identity
  presentation/   api, workers, channels, cli
  sandbox/        the sandbox pod's program
  sdk/            HTTP client
```

Each context has `domain` (model and ports), `application` (use cases) and `infrastructure`
(adapters). Five import-linter contracts keep this true: layering, independent contexts,
SDK-free domain and application, presentation not reaching infrastructure, and a sandbox that
imports nothing from the control plane. See [Platform code](reference/platform.md).

## The plan's diagram

![Architecture of the AWS/EKS plan](screenshots/plan-architecture.png)
