---
name: add-agent
description: >-
  Add a new factory agent (a stage worker) end to end: application class, ports, queue,
  workflow state, least-privilege identity, Helm worker, tests and an eval case.
---

# Skill: Add an agent

Use when the factory needs a new kind of autonomous step. If an existing agent can do it with
a new tool or prompt, change that agent instead.

1. **Application**: `platform/src/factory/contexts/agents/application/<name>.py` with a class
   exposing `handle(task, work, beat) -> AgentResult`. Reason through `Reasoner.ask` (budgeted,
   audited, with a deterministic fallback); fence outside text with `untrusted()`.
   Anything external is a port in `contexts/agents/domain/ports.py`.
2. **Adapters**: implement new ports in `contexts/agents/infrastructure/`; wire in
   `core/container.py` (`Container.agent`) and add the role to `AUDIT_PREFIX`.
3. **Queue and workflow**: add `agent-tasks-<role>` to `infra-modules/factory-messaging`
   and a stage to `locals.stages` in `workflow.tf` (the gate and routing are generated).
   Add the stage to `contexts/shared/domain/stages.py` and `STATUS_BY_STAGE`.
4. **Identity**: add the ServiceAccount to `infra-live/_units/pod-identity/terragrunt.hcl` with
   only its own queue, task-token callbacks, and what it truly needs.
5. **Policy**: add the stage to the Cedar templates in `infra-modules/verified-permissions`
   and to the stack's `auto_stages`/`notify_stages` only if it should run without a human.
6. **Deploy**: add the worker under `workers:` in `platform/charts/factory/values.yaml`
   and to `AGENT_ROLES` in `presentation/workers/main.py`.
7. **Tests**: unit tests with fakes (happy path, needs-human, redelivery, budget), an eval case
   in `platform/evals/cases/`, then `task check`.
