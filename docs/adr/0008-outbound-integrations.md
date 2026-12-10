# 0008. Workflows call other systems from their own worker

**Status:** accepted

## Context

People want the factory to tell other systems what happens to a request: post to a channel
when a decision is needed, open an issue when a stage fails. That means storing credentials
for those systems and making calls to addresses an administrator types in. Until now no
control-plane workload called anything outside AWS, Git and Argo CD.

## Decision

Integrations and workflows are a bounded context of their own, `integrations`, split across
two workloads:

- The **API** manages connections and workflows. It writes credentials to Secrets Manager
  under `factory-integrations/<env>/` and has no permission to read them. It never calls
  another system; a test is an event.
- The **workflow worker** consumes a copy of the request lifecycle events from its own queue,
  reads the credentials and makes the calls. It cannot start work, answer gates or call models.

Workflows only react. They cannot approve, change policy or alter a request, so they are not
part of the `agent task -> gate -> route` flow and no gate depends on them.

## Consequences

- A leaked API role cannot read third-party credentials; a leaked worker role cannot drive
  the factory.
- The credentials prefix is outside `factory/<env>/`, so External Secrets cannot turn them
  into Kubernetes Secrets.
- The worker refuses addresses that are not public unless a value marked emulator-only says
  otherwise, so a destination cannot be pointed at cluster services or instance metadata.
- Event text reaches other systems as data: placeholders are substituted once and a value
  containing a placeholder stays literal.
- A workflow runs at most once per event and a failed step is recorded, not retried, because
  earlier steps have already posted. Delivery is therefore at-most-once.
- Everything still comes in through the channel adapters. Besides messages that open a
  request they accept messages to monitor and call transcripts, published as
  `message.received` and `recording.received`; only workflows consume those.
