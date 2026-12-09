# GitOps and delivery

## Repositories

| Repository | Holds | Written by |
|------------|-------|------------|
| `gitops-factory` | Argo CD applications for the hub, the factory clusters and the application clusters | people |
| `gitops-demo` | the demo project's chart and one values file per environment | the release agent |
| `demo-app` | the pilot application | sandboxes, through pull requests |
| `platform`, `infra-modules`, `infra-live` | this repository's parts, mirrored | people |

![Repositories in Gitea](../screenshots/gitea-repos.png)

## App of apps

The hub's Argo CD has one root application per cluster, each pointing at
`gitops-factory/clusters/<cluster>/`:

| Cluster | Applications |
|---------|--------------|
| hub | CI runner, the demo project's `AppProject` and `ApplicationSet` |
| factory-dev | KEDA, External Secrets and its store, Prometheus, Grafana, OpenTelemetry collector, monitoring extras, the factory chart |
| app-nonprod, app-prod | Argo Rollouts, Kyverno, admission policies |

![Applications in Argo CD](../screenshots/argocd-applications.png)

Argo CD reaches spoke clusters with IAM through EKS access entries. No kubeconfig or cluster
token is stored in Git or in CI.

![Clusters registered with the hub](../screenshots/argocd-clusters.png)

## The factory chart

`platform/charts/factory` deploys the API, GUI, channel adapters, approval service, workflow
starter and one Deployment per agent with a KEDA `ScaledObject`, plus the sandbox namespace
with its RBAC, quota and network policy. Images are referenced by digest; the digests live in
`gitops-factory/values/factory-dev.yaml` and are written by `scripts/images.sh`.

![The factory application](../screenshots/argocd-factory.png)

## Promoting a release

```mermaid
sequenceDiagram
  participant R as Release agent
  participant G as gitops-demo
  participant A as Argo CD
  participant O as Argo Rollouts
  R->>G: set image.digest in envs/dev/values.yaml
  A->>G: sync
  A->>O: new Rollout revision
  O->>O: canary steps and analysis
  R->>A: read sync and health (read-only token)
  R->>R: smoke test, write ledger entry
  Note over R,G: next environment: same digest
```

- `AUTO` and `NOTIFY` environments: a commit on `main`.
- `APPROVAL` environments: a pull request; merging it is the second approval.
- Unhealthy rollout or failed smoke test: the stage fails, the agent reverts its commit when
  it was the one that changed the environment, and later environments are not attempted.

![The dev application: Rollout, services, analysis](../screenshots/argocd-demo-app.png)

## Admission policy

`gitops-factory/apps/policies` is one Kyverno `ValidatingPolicy` for pods in project
namespaces: images by digest, from the organisation's registry, non-root, no privilege
escalation.
