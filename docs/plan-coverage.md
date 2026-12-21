# Plan coverage

What the plan (`AI-FACTORY-PLAN-AWS-EKS.md`) asks for, and where this repository stands.
Statuses:

- **Done**: implemented and seen working on the local factory.
- **Emulated**: implemented; the local emulator stands in for the AWS service with reduced
  behaviour.
- **Defined**: code exists and is not applied or not exercised locally.
- **Missing**: not built.

## Foundation

| Item | Status | Notes |
|------|--------|-------|
| Multi-account organisation, OUs, SCPs | Emulated | accounts are emulator account ids; SCP enforcement by the emulator was not verified |
| Terragrunt units and stacks, S3 state with native locks | Done | |
| Network, one NAT outside production | Emulated | VPC objects exist; no real routing |
| EKS cluster per trust zone | Emulated | each cluster is a real Kubernetes in a container; no Auto Mode, no managed node lifecycle |
| EKS Pod Identity | Done | works in the emulator |
| Hub Argo CD managing spokes by IAM | Emulated | registration follows the access-entry model; transport is the local network |
| Gitea with Actions runner | Done | the plan allows any Git host |
| ECR, immutable tags | Done | |
| `factory-prod` | Defined | stack exists, not applied locally |

## Factory services

| Item | Status | Notes |
|------|--------|-------|
| Step Functions workflow with task tokens | Done | |
| EventBridge bus, rules, archive | Done | |
| SQS queues with dead-letter queues | Done | |
| DynamoDB state | Done | |
| Aurora Serverless for metrics | Emulated | the emulator's Postgres; scale-to-zero cannot be observed |
| S3 artifacts and audit with object lock | Emulated | object-lock enforcement by the emulator was not verified |
| Cognito sign-in and groups | Replaced | Keycloak is the single sign-on for the factory, Gitea, Argo CD and Grafana ([ADR 0009](adr/0009-keycloak-single-sign-on.md)); plain HTTP locally |
| Verified Permissions with Cedar | Done | policies are evaluated by the emulator |
| Secrets Manager with External Secrets | Done | |
| KEDA scale on queue depth | Done | |
| Bedrock models | **Emulated, stub** | canned replies; agents use deterministic fallbacks |
| Bedrock Guardrails | Missing in emulator | `ApplyGuardrail` does not exist; the local screen runs alone |

## Agents

| Item | Status | Notes |
|------|--------|-------|
| Intake: ticket, classification, deduplication | Done | classification by fallback rules; tickets on a Kanboard board that follows the workflow |
| Spec | Done | fallback spec built from the request |
| Coding controller with sandbox Jobs | Done | the change a sandbox makes is a placeholder without a real model |
| Retry on red CI, up to three attempts | Done | unit-tested; not provoked on the running factory |
| Verification under a separate identity | Done | |
| Release by GitOps, canary analysis, smoke test | Done | dev, test and staging observed with one digest |
| Business review by a person, then a developer's merge | Done | the factory's bot is refused at merge ([ADR 0010](adr/0010-people-merge-apps-own-their-settings.md)); a request waiting for its merge holds one release worker, so many waiting at once delay releases |
| Release to prod behind approval and a pull request | Done | approval, release pull request, merge, same digest live in prod |
| Rollback on unhealthy rollout | Defined | unit-tested; not provoked on the running factory |
| Ops triage from alerts | Done | through the Alertmanager endpoint |
| Ops triage from GuardDuty, Inspector, Security Hub, Config | Defined | rule and handler exist; the emulator emits no such events |
| Infrastructure pull requests by agents | Defined | unit-tested |

## Governance and people

| Item | Status | Notes |
|------|--------|-------|
| Gate after every stage, four autonomy modes | Done | |
| Risk flags that only raise scrutiny | Done | |
| Feedback at any stage, interrupt, send back, stop | Done | reject path observed on the running factory |
| Kill switch | Done | |
| GUI: work list and request detail, decisions, environments, signals, policy, insights | Done | screenshots are from the running factory |
| Chat, mail and webhook channels | Defined | payload parsing is unit-tested; no real Slack, Teams, SES or WhatsApp is connected |
| CLI and SDK | Done | `factory list` is part of the end-to-end run; other commands are unit-tested |

## Delivery and supply chain

| Item | Status | Notes |
|------|--------|-------|
| CI: test, scan, build, SBOM, sign, digest status | Done | |
| One digest promoted through environments | Done | |
| Argo Rollouts canary with analysis | Done | |
| Admission policy: digest, registry, non-root | Done | Kyverno `ValidatingPolicy`; a denied pod is part of the end-to-end run |
| Signature verification at admission | Missing | images are signed; no policy verifies the signature yet |
| CI for the platform and infrastructure repositories | Missing | `task check` runs locally only |

## Observability and quality

| Item | Status | Notes |
|------|--------|-------|
| Metrics, logs and traces through OpenTelemetry into Grafana | Done | Prometheus, Loki and Tempo stand in for Managed Prometheus, CloudWatch Logs and X-Ray; sandbox model calls are not metered |
| Alerts into the factory | Done | by posting to the endpoint; no Prometheus alert rules for the demo app are shipped |
| KPIs on the Insights page | Done | |
| Quality gate with coverage ≥ 97 % | Done | |
| Evals with golden tickets | Missing | `platform/evals` does not exist; they need a real model |
| Integrations and workflows (Slack, Teams, Outlook, Jira, Trello, GitHub, GitLab, AWS SNS, webhook) | Done | Proven locally against the Git server's GitHub-compatible API; the other kinds are unit-tested for behaviour but not called, there is nothing local to call |
| Monitored chat messages and call transcripts become tickets through workflows | Done | The factory receives transcripts as text; it does not fetch or transcribe recordings |
| Cost and model per request in Insights | Partial | Agents' model calls are metered and priced from a configured list; the coding sandbox's calls are not metered |
| End-to-end script (`scripts/e2e.sh`) | Done | `task e2e`: every guarantee from sign-in to production, integrations and workflows included |
| Cost estimates | Missing | choices follow the plan's cost rules; no tool-based estimate was run |

## Emulator differences worth knowing

- The single sign-on has one extra client locally that trades a password for a token
  (`sso_password_grant` in `infra-live/org.hcl`), so the end-to-end script can act as several
  people without a browser.
- ALBs are served on port 80 by host name; Services are `NodePort`.
- Image references differ between host, pods and manifests; `scripts/images.sh` handles it.
- No TLS locally.
