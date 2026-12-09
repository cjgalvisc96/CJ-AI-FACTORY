# 0006. The release agent writes to Git and nothing else

**Status:** accepted

## Context

An agent that can deploy could deploy anything. The plan requires that what was verified is what runs.

## Decision

CI publishes the image digest as a commit status. The release agent writes that digest to one line of the environment's values file: a commit where policy allows, a pull request where approval is required. Argo CD applies it and Argo Rollouts judges it. The agent holds a read-only Argo CD token to observe.

## Consequences

- The agent has no cluster credentials.
- One digest goes through every environment; tags are never deployed.
- An unhealthy rollout is handled by Rollouts first; the agent then reverts its own commit.
- Projects must follow the contract described in *Onboarding a project*.
