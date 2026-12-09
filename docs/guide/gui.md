# The GUI

A React single-page application served by an unprivileged nginx, which proxies `/api` to the
factory API. Every view polls, because the factory moves on its own.

Navigation is an icon rail on the left: **Work**, **Decide**, **Running**, **Signals**,
**Policy**, **Insights**. The rail also holds the light/dark switch, your initials (hover for
e-mail and groups) and sign-out. The colour theme follows the system setting until you switch.

## Sign in

Users are in the environment's Cognito user pool. The API performs the sign-in server-side and
the browser keeps the ID token for the session only.

![Sign in](../screenshots/gui-login.png)

## Work

The list on the left is every request, newest change first. Each entry shows its state, the
requester, risk flags, and a six-segment bar for how far it has travelled. Search by title, id
or requester, tick **Mine**, or filter:

| Filter | Shows |
|--------|-------|
| Needs a decision | a gate is waiting for a person, or an agent asked for one |
| In flight | agents are working, nobody is needed |
| Live | released to every environment and being monitored |
| Stopped | rejected or failed |

The right side is the selected request.

![Work](../screenshots/gui-work.png)

![A request that reached production](../screenshots/gui-request.png)

### The track

One segment per step: the four factory stages, one per release environment, and **Live**.
A filled segment is done, a moving one is being worked on, a hatched one waits for a person,
red has failed. State is always written under the name as well. The view follows the work —
the step that needs you, else the one running, else the furthest reached — until you click
another segment.

The panel under the track belongs to the selected step: every attempt with its result and
duration (and *offline model* when the fallback was used), how its gate was answered and by
whom, and the activity recorded at that step.

![A finished step](../screenshots/gui-request-step.png)

### Deciding in place

When the selected step waits for a person, the decision is right there: **Approve**,
**Send back to** a stage with feedback, or **Reject**. Release gates can only be approved or
refused.

![A request held at a gate](../screenshots/gui-request-gate.png)

### Steer it

Works at any moment, whether or not a gate is waiting:

| Choice | Effect |
|--------|--------|
| Comment | recorded in the history |
| Interrupt and send back | the running agent is interrupted and the workflow resumes at the chosen stage with your text |
| Stop this request | the workflow ends as rejected |

### Full history

Everything that happened and who did it, collapsed by default.

![Full history](../screenshots/gui-request-history.png)

### New request

A title, the details and acceptance criteria, and a few examples to start from.

![New request](../screenshots/gui-new-request.png)

## Decide

Every gate reserved for a person, with the flags that caused it. The rail shows how many you
are allowed to decide.

![Decide](../screenshots/gui-approvals.png)

## Running

For every project and environment: the digest that is running, the request that released it,
and the previous releases.

![Running](../screenshots/gui-environments.png)

## Signals

Alerts and findings triaged by the ops agent, the deployment they were correlated with, and
the follow-up request when one was opened.

![Signals](../screenshots/gui-findings.png)

## Policy

The effective autonomy matrix, computed by asking Verified Permissions about every stage and
environment, and the Cedar policies behind it. Administrators can edit a policy and engage the
kill switch, which turns every cell to `DISABLED`.

![Policy](../screenshots/gui-governance.png)

## Insights

Lead time, first-pass build rate, rework, change failure rate, tokens per use case, where work
is now, time per stage, tokens by stage and queue depth.

![Insights](../screenshots/gui-insights.png)

## Dark theme

![Dark theme](../screenshots/gui-work-dark.png)
