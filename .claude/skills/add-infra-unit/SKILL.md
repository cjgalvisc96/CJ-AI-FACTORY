---
name: add-infra-unit
description: >-
  Add infrastructure the Terragrunt way: a reusable OpenTofu module, a unit template, its
  place in an account stack, published outputs, and least-privilege access for workloads.
---

# Skill: Add an infrastructure unit

1. **Module** in `infra-modules/<name>/`: `required_providers` pinned with `~>`, variables with
   types, outputs for everything another unit needs. No provider block, no backend, no
   environment names. Publish runtime configuration as one JSON SSM parameter
   `/factory/<env>/<name>` so workloads discover it instead of being told.
2. **Unit template** in `infra-live/_units/<name>/terragrunt.hcl`: `include "root"`, `terraform
   { source = "${get_repo_root()}/infra-modules//<name>" }`, `dependency` blocks with
   `mock_outputs` limited to `validate|plan|init`, inputs from `values.*`.
3. **Stack**: add a `unit "<name>"` block to the account's `terragrunt.stack.hcl`
   (`infra-live/<account>/<region>/`). Differences between environments are `values`.
4. **Access**: extend the relevant workload in `infra-live/_units/pod-identity` with the exact
   actions and ARNs.
5. **Cost**: scale to zero or justify in a comment; set retention/lifecycle; tags come from
   provider defaults.
6. **Apply locally**: `task infra:apply -- <account>/<region>`; check `docs/plan-coverage.md`
   if the emulator lacks the API and gate the resource behind a flag in `infra-live/org.hcl`.
7. `task check:infra`.
