# 0004. Model-written code runs only in single-use sandbox Jobs

**Status:** accepted

## Context

The coding stage executes text produced by a model against a repository that may itself contain hostile content. That must not happen in a process holding factory credentials.

## Decision

The coding controller only orchestrates. Each attempt is a Kubernetes Job in the `sandboxes` namespace with a per-attempt Git token, an identity that can only invoke a model, no service account token, restricted pod security, no ingress and no egress to cluster ranges. The sandbox program imports nothing from the control plane, refuses to write CI or factory configuration, and pushes one branch only after the repository's own checks pass.

## Consequences

- The worst outcome of a hostile change is a bad branch, which still has to pass CI and verification.
- Sandboxes are slower to start than in-process work.
- The import rule is enforced by an import-linter contract.
