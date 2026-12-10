# Infrastructure

Everything is OpenTofu, driven by Terragrunt. Modules know nothing about environments;
`infra-live` holds inputs and wiring only.

## Modules (`infra-modules/`)

| Module | Creates |
|--------|---------|
| `org-baseline` | Organization, organizational units, service control policies |
| `landing-zone` | per-account baseline: log and audit buckets, budget |
| `network` | VPC, subnets, NAT (one gateway outside production) |
| `eks-cluster` | an EKS cluster and its access entries |
| `eks-addons` | cluster add-ons that must exist before Argo CD takes over |
| `argocd` | Argo CD on the hub, its projects and root applications |
| `argocd-cluster` | registration of a spoke cluster with the hub (IAM, no kubeconfig) |
| `gitea`, `gitea-config` | the Git host, its organisation, repositories, teams and bot identities |
| `ecr` | image repositories with immutable tags and lifecycle rules |
| `factory-messaging` | EventBridge bus and rules, SQS queues with dead-letter queues, the Step Functions state machine |
| `factory-data` | DynamoDB table, Aurora Serverless, artifact and audit buckets |
| `factory-secrets` | Secrets Manager entries read by External Secrets |
| `keycloak` | the single sign-on on the hub and its database |
| `keycloak-realm` | the realm, the groups and the clients of Argo CD and Gitea |
| `keycloak-clients` | one environment's clients (GUI, CLI, programs, Grafana) and the audience its API accepts |
| `verified-permissions` | policy store, schema and Cedar policies |
| `bedrock` | model configuration, the price list shown in Insights, and guardrail |
| `pod-identity` | one IAM role per ServiceAccount, with EKS Pod Identity associations |
| `observability` | log groups, alarms, dashboards |
| `floci-substrate` | the local emulator container and network. Local only |

## Live configuration (`infra-live/`)

```
infra-live/
  org.hcl            organisation-wide values and emulator flags
  root.hcl           backend, providers, default tags
  _envcommon/        shared inputs
  _units/            one Terragrunt unit per component
  _substrate/floci/  the emulator (the only local state)
  mgmt/ security/ shared-tooling/ factory-dev/ factory-prod/ app-nonprod/ app-prod/
```

A factory account is a **stack** (`terragrunt.stack.hcl`) of the units in `_units/`:
`landing-zone`, `network`, `eks`, `eks-addons`, `argocd-registration`, `messaging`, `data`,
`identity`, `authorization`, `llm`, `secrets`, `pod-identity`, `observability`. A second
factory is a copy of that one file with different values.

Cross-unit data flows through `dependency` outputs or SSM parameters, never copied values.

## Working with it

```bash
task infra:plan  DIR=factory-dev
task infra:apply DIR=factory-dev
```

For a single unit of a stack, generate the stack first so the copy is current:

```bash
cd infra-live/factory-dev/us-east-1 && terragrunt stack generate
scripts/tg.sh factory-dev/us-east-1/.terragrunt-stack/messaging apply
```

State is one S3 bucket per account with native lock files.

## Rules

- Terragrunt is the only way infrastructure changes. Agents may open infrastructure pull
  requests; they never apply.
- IAM policies name actions and resources; a `"*"` carries a comment saying why.
- Anything that costs money while idle carries a comment saying why. Scale-to-zero is the
  default: KEDA for workers, Aurora Serverless with a minimum of 0 ACU.
- Emulator workarounds live in `org.hcl` flags or values marked `# emulator only`, never in
  modules.

## Messaging resources

| Resource | Purpose |
|----------|---------|
| bus `<prefix>-<env>` with archive | all factory events |
| rule `intake` → queue `usecase-intake` | `usecase.requested`, `finding.detected` and the lifecycle events that close a use case |
| rule `alerts`, `native-findings` → queue `ops-findings` | `alert.fired` and AWS security or alarm events |
| queues `agent-tasks-<agent>` | one per agent, each with a dead-letter queue |
| queue `approval-requests` | gates |
| rule `integrations` → queue `integration-events` | what happens to a request, monitored messages and call transcripts, for the workflows configured over integrations |
| state machine `<prefix>-<env>-usecase` | the workflow |
