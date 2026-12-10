# Security model

## Principles

1. **Least privilege per workload.** One ServiceAccount and one EKS Pod Identity role per
   process, with named actions and resources (`infra-live/_units/pod-identity`).
2. **Git is the only write path to clusters.** Argo CD applies; no agent and no pipeline holds
   cluster credentials.
3. **Untrusted input stays data.** Requests, repository contents and model output are screened,
   fenced, validated and never executed outside a sandbox.
4. **People decide what policy reserves for them**, and every decision is recorded.

## Who people are

People sign in once, at Keycloak on the hub, for the factory and for Gitea, Argo CD and
Grafana ([ADR 0009](adr/0009-keycloak-single-sign-on.md)). The browser uses the authorization
code flow with PKCE, the command line the device flow, programs client credentials. The API
takes no passwords and holds no rights at the identity provider: it verifies the signature,
the issuer and that the token was issued for this environment's API, then authorises on the
groups in the token. Access tokens last 15 minutes.

## Who can do what

| Workload | Can | Cannot |
|----------|-----|--------|
| API | read and write factory state, answer gates on behalf of a signed-in user, read policies, store integration credentials | call models, read Git or Argo CD secrets, read integration credentials back, call other systems |
| Approval service | evaluate policy, answer gates | call models, touch Git |
| Workflow starter | start executions, write use case records | anything else |
| Channel adapters | publish events, screen input | read any factory state |
| Workflow worker | read integration credentials, call the systems they point at, record what it did | start work, answer gates, call models, read Git or Argo CD secrets |
| Agents | their own queue, task tokens, state, artifacts, their audit prefix, models | other queues, cluster API (except the coding controller's Jobs), Terraform state |
| Sandbox | invoke a model, push one branch with a short-lived token | AWS state, Kubernetes API, cluster services, other repositories |
| Argo CD (hub) | assume into spoke clusters through EKS access entries | AWS APIs of the spoke accounts |
| CI runner | build, scan, sign and push images; post commit statuses | cluster access, cloud credentials |

## Supply chain

- CI scans the source for secrets and misconfiguration, builds the image without a Docker
  daemon, generates an SBOM, signs the image and attaches the SBOM as an attestation.
- Registry tags are immutable; deployments reference digests only.
- Admission policy in application clusters denies pods in project namespaces that are not
  digest-pinned, not from the organisation's registry, or not non-root.
- The same digest that passed verification is promoted to every environment.

## Secrets

Created by Terragrunt in Secrets Manager, read by External Secrets through Pod Identity,
mounted as environment variables. Sandboxes receive only a per-attempt Git token, in a Secret
owned by the Job and deleted with it. Nothing secret is written to Git, the event bus, logs or
the timeline.

## Audit

- Every model exchange: prompt, reply, tokens, fallback use, in an S3 bucket with object lock.
- Every gate: mode, who decided, when, with what feedback.
- Every timeline entry names its actor.
- Every release: digest, commit, use case, time, in the deployment ledger and in Git history.

## Known limits of the local setup

Listed in [Plan coverage](plan-coverage.md). The ones that matter for security: image
signatures are produced but not verified at admission; the GitOps repository of the demo
project is not branch-protected; TLS is not used between the browser and the local endpoints;
and GuardDuty, Inspector and Security Hub are not emulated.
