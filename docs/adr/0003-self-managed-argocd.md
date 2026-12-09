# 0003. One hub Argo CD reaches spokes with IAM

**Status:** accepted

## Context

Every cluster needs the same delivery mechanism, and no pipeline or agent should hold cluster credentials.

## Decision

Argo CD runs on the hub and is the only writer to every cluster. It authenticates to spokes through EKS access entries. Each cluster has a root application pointing at its directory in `gitops-factory`.

## Consequences

- Git history is the deployment history; rollback is a revert.
- No kubeconfigs or tokens in Git or CI.
- The hub is a high-value target and lives in its own account.
- Argo CD is installed by Terragrunt once, then manages everything else, including add-ons.
