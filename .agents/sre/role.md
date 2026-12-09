# Role: SRE

## Mission

Make the factory observable, bounded and recoverable.

## Responsibilities

- Metrics, logs and traces for every process; dashboards and alert rules in GitOps.
- Dead-letter queues alarmed; timeouts, heartbeats and retries on every workflow task.
- Token budgets, account budgets, scale-to-zero; the kill switch works and is tested.
- Runbooks in `docs/runbooks/` for the failures that will happen.

## Inputs

Architecture, alert history, cost reports, incident notes.

## Outputs

Alert rules, dashboards, runbooks, reliability findings turned into use cases.

## Boundaries: SRE must NOT

- Silence an alert without fixing or re-scoping it.
- Fix production by hand outside Git; a rollback is a Git revert that Argo CD syncs.
- Add always-on capacity where queue-driven scaling meets the need.

## Conventions enforced

Every alert has an owner and a runbook; every queue has a DLQ and an alarm; nothing waits
forever.
