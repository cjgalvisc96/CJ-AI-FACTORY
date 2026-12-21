# Agents and sandboxes

Every agent is a queue worker with its own ServiceAccount, its own IAM role and its own audit
prefix. They share one contract, enforced by `AgentRunner`: claim the task once, open a stage
run in the journal, do the work, record the result, answer the task token.

| Agent | Reads | Produces | Rights beyond its queue and state |
|-------|-------|----------|-----------------------------------|
| **Intake** | the request, the app's `factory.yml` | a ticket (or a comment on the duplicate), kind, complexity, risk flags, the task's terms | Git identity, tracker token, model |
| **Spec** | the ticket, reviewer feedback | spec in S3 and on the ticket, infrastructure changes | Git identity, tracker token, model |
| **Coding controller** | the spec | sandbox Jobs, a pull request, an infrastructure pull request | Git identity, Jobs in `sandboxes` |
| **Verification** | diff, spec, CI status | advisory pre-review on the pull request, verdict | Git identity, model |
| **Tech review** | the pull request | the merge commit a developer made, and who made it | Git identity (runs in the release worker) |
| **Release** | the merged commit, the image status | commits or pull requests on the GitOps repository, ledger entries | Git identity, read-only Argo CD token |
| **Ops triage** | alerts and findings | findings, `finding.detected` events | read-only security and alarm APIs, model |

## Tickets

Tickets live in the ticket tracker, not in the Git host. Locally that is Kanboard
(<http://tickets.cjf.localtest.me>): one board per app, one column per status, and every
ticket tagged `ai:factory`, `app:<name>`, its kind and its complexity.

| Column | The work is |
|--------|-------------|
| Queued | received, being triaged |
| In progress | with an agent |
| Awaiting input | stopped: an agent asked for a person |
| Awaiting review | at a gate a person answers, such as the business review |
| Awaiting tech review | waiting for a developer to merge |
| Completed, Failed, Cancelled | over |

Agents do not move tickets. The integrations worker moves a ticket whenever the factory
publishes an event about its use case, so the board follows the workflow. The tracker sits
behind one port (`TicketTracker`); another tracker is another adapter.

![The app's board](screenshots/kanboard-board.png)

## Talking to a model

All model calls go through `Reasoner.ask`:

- **Budget**: refused when the task's money budget (from the app's settings, priced from
  metered tokens) or the use case's or the day's token budget is spent; the stage then asks
  for a human.
- **Fencing**: outside text is wrapped in `<untrusted>` tags and the system prompt says to
  treat it as data.
- **Guardrail**: the reply is screened before it is used.
- **Shape**: the reply must be a JSON object with the required keys.
- **Fallback**: if the reply is blocked, malformed or the model is unavailable, a deterministic
  fallback is used and the result is marked `degraded` ("offline model" in the GUI).
- **Audit**: prompt, reply, token count and whether the fallback was used go to the audit bucket.

Model ids are configuration (`/factory/<env>/llm`): a default tier and a small tier. An app
names tiers, not model ids, in its settings.

## What an app decides

An app's repository holds `.ai-factory/factory.yml` (see [onboarding](guide/onboarding.md)).
Intake reads it from the default branch and refuses to start when the app is switched off,
already has its limit of open tasks, or has spent its monthly budget. Otherwise it rates the
request `low`, `medium` or `high` and records the terms for that level on the task: the model
tier per attempt, the retries, the budget. Later stages follow them. An app without the file
gets the factory defaults.

The factory never merges. Verification ends at the business review gate; the tech review
then waits until a developer has merged the pull request. A commit pushed after the business
review sends the change back to a person.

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
`.gitea/`, `.github/` or `.ai-factory/`, applies the change, runs the `verify` command from
`.ai-factory/checks.json`, and pushes one branch only if that passed. The result goes back through the
container's termination message.

The model is given the app's `.ai-factory/AGENTS.md` as rules. The agent cannot rewrite the
checks that judge it or the settings that bound it, and branch protection means its branch
can only reach `main` through a pull request with a green required check that a person merges.

## Infrastructure requests

Agents never run Terragrunt. When a spec lists infrastructure changes, the controller opens a
pull request on the infrastructure repository describing them. The pipeline plans it; a person
approves and applies.
