# Infrastructure and delivery rules

- **Terragrunt is the only way infrastructure changes.** Plan in a pull request, apply after
  approval. Factory agents may open infrastructure pull requests; they never run `apply`.
- **Argo CD is the only way workloads change.** The hub's Argo CD reaches spoke clusters with
  IAM (EKS access entries); there are no kubeconfigs or tokens for clusters in Git or in CI.
- **State**: one S3 bucket per account, native lock files, versioned and encrypted.
- **Accounts**: management, security, shared-tooling (hub), factory-dev/prod, app-nonprod/prod.
  Workloads of different trust levels never share an account or a cluster.
- **Secrets**: Secrets Manager -> External Secrets -> Kubernetes Secret -> environment. A secret
  is created by Terragrunt and read through Pod Identity. Never commit one, never echo one.
- **Cost**: scale-to-zero where the plan allows it (KEDA, Aurora Serverless min ACU 0), one NAT
  gateway outside production, lifecycle rules on every bucket, retention on every log group,
  a budget per account. A resource that costs money while idle needs a comment saying why.
- **Local emulation** (Floci) must not leak into modules: endpoints come from the environment,
  emulator workarounds live in `infra-live/org.hcl` flags or values marked `# emulator only`.
  `docs/plan-coverage.md` records what the emulator cannot do.
