# Events and data

## Envelope

Every event on the bus has the same detail:

```json
{
  "id": "evt-…", "schemaVersion": 1, "time": "2026-12-09T19:28:25+00:00",
  "tenantId": "acme", "useCaseId": "uc-…", "correlationId": "uc-…", "data": { }
}
```

The event type is the EventBridge `detail-type`, and the publisher is the `source`.

Sources: `factory.usecases`, `factory.governance`, `factory.channels`, `factory.ops`.

## Types

| Type | Published by | Consumed by |
|------|--------------|-------------|
| `usecase.requested` | API, channel adapters | workflow starter |
| `usecase.received` | workflow starter | – |
| `stage.started`, `stage.succeeded`, `stage.failed` | agents | observers |
| `approval.requested` | approval service | notification targets |
| `approval.notified` | approval service | notification targets |
| `usecase.monitoring`, `usecase.rejected`, `usecase.failed` | the workflow | workflow starter, which closes the record |
| `alert.fired` | channel adapters | ops triage |
| `message.received` | channel adapters | workflow worker |
| `recording.received` | channel adapters | workflow worker |
| `integration.test_requested`, `workflow.test_requested` | API | workflow worker |
| `finding.detected` | ops triage | workflow starter, as a new use case |

## DynamoDB

One table, partitioned by tenant.

| Item | Holds |
|------|-------|
| use case | title, description, source, status, stage, environment, risk flags, links |
| stage run | stage, environment, attempt, status, summary, tokens, `degraded` |
| timeline entry | what happened, who did it, when (`gate.auto`, `gate.pending`, `feedback.comment`, …) |
| gate | stage, environment, mode, flags, task token, decision |
| deployment | project, environment, digest, commit, use case, time |
| finding | signal, severity, correlation, follow-up use case |
| claim | idempotency key of a task token |
| kill switch | on or off, who, when |

## Other stores

| Store | Holds |
|-------|-------|
| Aurora (Postgres) | token usage and stage durations for the metrics page |
| S3 artifacts | specs |
| S3 audit, object lock | every model exchange (`llm.exchange`) |
| SSM `/factory/<env>/…` | configuration published by Terragrunt, read by the chart |
