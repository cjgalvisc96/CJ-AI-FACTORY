# The GUI

A React single-page application served by an unprivileged nginx, which proxies `/api` to the
factory API. Every view polls, because the factory moves on its own.

## Sign in

Users are in the environment's Cognito user pool. The API performs the sign-in server-side and
the browser keeps the ID token for the session only.

![Sign in](../screenshots/gui-login.png)

## Pipeline

One column per stage, one card per use case. A card with an amber edge is waiting for a person.
Badges show risk flags (`infra`, `security`, `guardrail`, `needs human`).

![Pipeline](../screenshots/gui-pipeline.png)

## Use case

Status, links to the ticket and pull requests, every stage run with its attempt number and
summary, the gates, and a timeline of everything that happened and who did it.

The **Feedback** box works at any stage:

| Choice | Effect |
|--------|--------|
| Comment | recorded on the timeline |
| Interrupt and send back | the running agent is interrupted and the workflow resumes at the chosen stage with your text |
| Stop this use case | the workflow ends as rejected |

If a gate is waiting, the same choices decide that gate instead.

![Use case](../screenshots/gui-usecase.png)

## Approvals

Gates reserved for a person, with the flags that caused it. You see **Approve**, **Send back
to** and **Reject** only for gates your groups may decide; release gates cannot be sent back,
only approved or refused.

![Approvals](../screenshots/gui-approvals.png)

## Environments

For every project and environment: the digest that is running, the use case that released it,
and the previous releases.

![Environments](../screenshots/gui-environments.png)

## Findings

Signals triaged by the ops agent, the deployment they were correlated with, and the follow-up
use case when one was opened.

![Findings](../screenshots/gui-findings.png)

## Autonomy & policy

The effective matrix, computed by asking Verified Permissions about every stage and
environment, and the Cedar policies behind it. Administrators can edit a policy and engage the
kill switch, which turns every cell to `DISABLED`.

![Autonomy and policy](../screenshots/gui-governance.png)

## Metrics

Lead time, first-pass implementation rate, rework rate, change failure rate, tokens per use
case, time per stage and queue depth.

![Metrics](../screenshots/gui-metrics.png)
