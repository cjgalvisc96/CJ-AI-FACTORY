# 0010. People merge, and each app owns its factory settings

**Status:** accepted

## Context

Until now the release agent merged the code pull request itself once verification had passed,
and the verify gate could be answered by policy. A change could therefore reach `main` without
any person having looked at it. Every app also got the same treatment: one model, one retry
count and one token budget for the whole factory, set by the platform team.

Two things were missing. A person has to stay accountable for what lands in an app, in two
different senses: someone who knows the business accepts the result, and a developer accepts
the code. And the team that owns an app, not the platform team, knows how much autonomy and
spend its app deserves.

## Decision

**Agents build, people approve.**

- The factory cannot merge. The code host port has no merge call, and on the Git server the
  bot is not on the merge list of a protected branch.
- The verify gate is the **business review**. It is no longer listed as automatic in any
  environment, so the default (`APPROVAL`) applies.
- A new stage, `review`, is the **tech review**: the workflow waits there until a developer
  has merged the pull request, and records who did. Its gate is automatic, because the merge
  is the decision. If the pull request received a commit after the business review, the stage
  asks for a person instead, who approves again or sends the change back.
- The release agent starts from the merge commit that the tech review recorded.

**Each app owns its settings**, in `.ai-factory/` in its own repository:

- `factory.yml` — on/off switch, owner, business and tech reviewers, how many tasks may be
  open, a monthly budget, and per complexity (`low`, `medium`, `high`) the models, budget,
  retries and sandbox lifetime a task may use.
- `AGENTS.md` — the team's rules for agents; the sandbox gives them to the model.
- `checks.json` — the command a change must pass before it may be pushed.

The file is read from the default branch, so a change takes effect when its pull request is
merged. It is validated as a whole; an invalid file stops new tasks with every problem
listed. Agents cannot write under `.ai-factory/`: the sandbox refuses such paths, and a pull
request whose diff touches the directory is never offered for review.

Intake rates each request `low`, `medium` or `high`. The rating selects the app's terms for
the task, and the orchestrating code enforces them: the model tier per attempt, the number of
retries, and a money budget computed from metered tokens and the price list.

**Tickets live in a tracker of their own.** The Git host no longer doubles as the ticket
tracker. Locally the tracker is Kanboard, with one column per status of the work; the factory
moves a ticket when it publishes an event about its use case. The tracker is reached through
one port, so a hosted tracker is another adapter and nothing else changes.

## Consequences

- Nothing reaches `main` without two people: an approver and a developer. Autonomy policy can
  still raise scrutiny; it can no longer remove these two decisions for code.
- Lead time now includes human waiting time by design. The tech review may stay open as long
  as a gate may (seven days by default); the workflow retries the wait in windows shorter than
  the task timeout.
- The flow invariant "every stage is `agent task -> gate -> route`" still holds: `review` is
  one more stage of the same shape, served by the release worker's Git identity.
- An app without `.ai-factory/factory.yml` keeps the factory-wide defaults, so onboarding can
  be gradual.
- Budgets are in the currency of the price list (`/factory/<env>/llm`). Model calls made
  inside sandboxes are not metered yet, so a task's budget bounds the agents' own calls only.
- Reviewer and owner names in `factory.yml` are recorded on the task and shown to people; they
  are not yet enforced as per-app permissions. Who may answer a gate is still decided by the
  factory-wide groups.
- The sandbox lifetime is read and carried on the task; a preview environment per pull
  request, which it is meant for, does not exist yet.
