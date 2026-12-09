# 0007. The factory runs locally on an AWS emulator

**Status:** accepted

## Context

The design targets AWS, and building it should not require an AWS organisation or spend.

## Decision

The same modules and charts are applied to Floci, which emulates the AWS APIs and starts real Kubernetes clusters for EKS. Endpoints come from the environment. Workarounds live in `infra-live/org.hcl` flags or values marked emulator-only, never in modules or templates.

## Consequences

- The whole flow can be exercised on a laptop.
- Some services are reduced or absent, most importantly the model. *Plan coverage* lists each one.
- Passing locally is not proof for AWS; a first apply to real accounts is still to be done.
