# 0001. Step Functions with task tokens is the workflow engine

**Status:** accepted

## Context

A use case lives for hours or days, waits for people, and must survive restarts of every process. Orchestrating it inside a worker would put that durability in our code.

## Decision

One Step Functions execution per use case. Every state sends a message with a task token to an SQS queue and waits. Workers answer the token. Stages all have the shape *task, gate, route*, generated from one template.

## Consequences

- Durable waiting, retries and timeouts are configuration.
- The execution history is an audit trail we do not write.
- Workers must be idempotent, because SQS redelivers: they claim the token before acting.
- Interrupting means failing the in-flight task with a named error that the workflow catches.
- The workflow definition is infrastructure; changing the flow is a Terragrunt change.
