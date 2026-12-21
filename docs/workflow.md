# Workflow and gates

One Step Functions execution per use case. The state machine is generated
(`infra-modules/factory-messaging/workflow.tf`) so that every stage has the same shape.

```mermaid
stateDiagram-v2
  [*] --> Intake
  Intake --> IntakeGate
  IntakeGate --> Spec: approved
  Spec --> SpecGate
  SpecGate --> Implement: approved
  Implement --> ImplementGate
  ImplementGate --> Verify: approved
  Verify --> VerifyGate
  VerifyGate --> Review: approved (business review)
  Review --> ReviewGate: a developer merged
  ReviewGate --> Release: approved
  ReviewGate --> Verify: rework to verify
  state Release {
    [*] --> ReleaseGate
    ReleaseGate --> Deploy: approved
    ReleaseGate --> ReleaseRefused: otherwise
    Deploy --> [*]
  }
  Release --> Monitoring: every environment done
  Release --> Rejected: gate refused
  IntakeGate --> Rejected: rejected
  SpecGate --> Intake: rework to intake
  VerifyGate --> Implement: rework to implement
  Implement --> Interrupted: human feedback
  Interrupted --> Spec: rework to spec
  Interrupted --> Rejected: stop
  Monitoring --> [*]
  Rejected --> [*]
```

(The diagram shows a few of the rework edges; every gate can route back to any of the five
factory stages.)

## A stage

1. **Task.** The workflow sends `{taskToken, useCaseId, tenantId, stage, feedback}` to the
   agent's queue and waits. The agent heartbeats while it works and answers with
   `SendTaskSuccess` (`status: ok | needs_human`) or `SendTaskFailure`.
2. **Gate.** The workflow sends the stage result to the approval queue and waits. The approval
   service asks Verified Permissions for the autonomy mode and either answers immediately or
   parks the gate for a person.
3. **Route.** `approved` goes on, `rework` goes to the target stage (or repeats this one),
   anything else ends the use case as rejected.

The verify gate is the business review and is never automatic. `Review` is the tech review:
its task ends when a developer has merged the pull request. Each attempt watches for less
than the task timeout and is retried by the workflow, for as long as a gate may stay open.

Release is a Map over the use case's environments with concurrency 1: gate, then deploy, for
each environment in order.

## Timeouts, retries, failures

| Situation | Behaviour |
|-----------|-----------|
| agent stops heartbeating | task times out; retried twice with backoff |
| agent raises a retryable error (throttling, dependency not ready) | `Factory.Retryable`, retried twice |
| agent fails | `Factory.AgentFailed`; the use case ends as failed |
| a release is unhealthy, or CI is red on the merge commit | the release stage fails; later environments are not attempted |
| message delivered twice | the second delivery finds the task token already claimed and does nothing |
| handler crashes before the work starts | the claim is released so the redelivery can do the work |
| message cannot be processed repeatedly | dead-letter queue, which has an alarm |

## Interrupting

Feedback of kind *rework* or *rejected* on a running use case fails the in-flight task with
`Factory.Interrupted`. The workflow catches it and asks the approval service where to go; the
service hands back the decision the person made. If a gate is already waiting, the feedback
decides that gate instead.

## Ending

The workflow publishes `usecase.monitoring`, `usecase.rejected` or `usecase.failed`. The
workflow starter consumes these and closes the use case record.
