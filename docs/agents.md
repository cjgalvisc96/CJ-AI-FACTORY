# Agents and sandboxes

Every agent is a queue worker with its own ServiceAccount, its own IAM role and its own audit
prefix. They share one contract, enforced by `AgentRunner`: claim the task once, open a stage
run in the journal, do the work, record the result, answer the task token.

| Agent | Reads | Produces | Rights beyond its queue and state |
|-------|-------|----------|-----------------------------------|
| **Intake** | the request | a ticket (or a comment on the duplicate), kind, risk flags | Git identity, model |
| **Spec** | the ticket, reviewer feedback | spec in S3 and on the ticket, infrastructure changes | Git identity, model |
| **Coding controller** | the spec | sandbox Jobs, a pull request, an infrastructure pull request | Git identity, Jobs in `sandboxes` |
| **Verification** | diff, spec, CI status | advisory review on the pull request, verdict | Git identity, model |
| **Release** | the merged commit, the image status | commits or pull requests on the GitOps repository, ledger entries | Git identity, read-only Argo CD token |
| **Ops triage** | alerts and findings | findings, `finding.detected` events | read-only security and alarm APIs, model |

## Talking to a model

All model calls go through `Reasoner.ask`:

- **Budget**: refused when the use case's or the day's token budget is spent; the stage then
  asks for a human.
- **Fencing**: outside text is wrapped in `<untrusted>` tags and the system prompt says to
  treat it as data.
- **Guardrail**: the reply is screened before it is used.
- **Shape**: the reply must be a JSON object with the required keys.
- **Fallback**: if the reply is blocked, malformed or the model is unavailable, a deterministic
  fallback is used and the result is marked `degraded` ("offline model" in the GUI).
- **Audit**: prompt, reply, token count and whether the fallback was used go to the audit bucket.

Model ids are configuration (`/factory/<env>/llm`): a default tier and a small tier.

## Guardrails

Two layers. A local screen always runs first: it redacts e-mail addresses and phone numbers,
blocks AWS access keys, private keys and card numbers (Luhn-checked), and blocks known
prompt-attack phrasings on input. Bedrock `ApplyGuardrail` then adds the managed policies
where the API exists.

## Sandboxes

The coding controller never runs code. It launches one Job per attempt:

| Property | Value |
|----------|-------|
| Namespace | `sandboxes`, Pod Security `restricted`, resource quota |
| Identity | ServiceAccount `sandbox`: may invoke the model, nothing else. No service account token is mounted |
| Git access | a token minted for this attempt and revoked afterwards |
| Network | no ingress; egress to DNS and to ports 80/443/4566 outside the cluster ranges |
| Container | non-root, read-only root filesystem, all capabilities dropped, memory and CPU limits |
| Lifetime | deadline of 25 minutes, no retries, deleted after the controller has read the result |

Inside, `factory-sandbox` clones the repository, asks the model for complete replacement
files, refuses any path that is absolute, escapes the repository or touches `.git/`,
`.gitea/`, `.github/` or `.factory/`, applies the change, runs the repository's `verify`
command, and pushes one branch only if that passed. The result goes back through the
container's termination message.

The agent cannot rewrite the checks that judge it, and branch protection means its branch can
only reach `main` through a pull request with a green required check.

## Infrastructure requests

Agents never run Terragrunt. When a spec lists infrastructure changes, the controller opens a
pull request on the infrastructure repository describing them. The pipeline plans it; a person
approves and applies.
