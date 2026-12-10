# The GUI

A React single-page application served by an unprivileged nginx, which proxies `/api` to the
factory API. Every view polls, because the factory moves on its own.

Navigation is an icon rail on the left: **Work**, **Signals**, **Integrations**,
**Workflows**, **Policy**, **Insights**. Deciding and seeing what runs where are filters of
Work, not pages of their own; the Work icon carries the number of gates you may decide. The rail also holds the light/dark switch, your initials (hover for
e-mail and groups) and sign-out. The colour theme follows the system setting until you switch.

## Sign in

The factory has no password form of its own. **Sign in with single sign-on** sends the
browser to Keycloak, the same account that opens Gitea, Argo CD and Grafana; if you are
already signed in there you come straight back. The browser keeps short-lived tokens for the
tab only and renews them while you work. Sign-out ends the session for every tool.

![Sign in](../screenshots/gui-login.png)
![Single sign-on](../screenshots/sso-login.png)

What you may do comes from your groups in Keycloak: `viewers` read and submit, `approvers`
decide gates outside production, `prod-approvers` decide production releases, `admins` change
policy and connections.

## Work

The list on the left is every request, newest change first. Each entry shows its state, the
requester, risk flags, and a six-segment bar for how far it has travelled. Search by title, id
or requester, tick **Mine**, or filter:

| Filter | Shows |
|--------|-------|
| Needs a decision | a gate is waiting for a person, or an agent asked for one |
| In flight | agents are working, nobody is needed |
| Running | released to every environment and being monitored |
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

### Needs a decision

The filter lists every request held for a person; open one and decide in place.

![Requests that need a decision](../screenshots/gui-work-decide.png)

### Running

The filter lists what is live and, until you pick a request, shows for every project and
environment the digest that is running, the request that released it and the previous
releases.

![What runs where](../screenshots/gui-running.png)

## Integrations

The systems around the factory: where requests come in from and where the factory writes
back. **Available** is the catalog; **Connected** is what an administrator has set up.

| Kind | Comes in | The factory can |
|------|----------|-----------------|
| Slack | messages (Events API), call transcripts | post a message |
| Microsoft Teams | messages (outgoing webhook), call transcripts | post a message |
| Outlook | inbound mail | send an e-mail (Microsoft Graph) |
| Jira | | create an issue, comment on one |
| Trello | | create a card |
| GitHub | | open an issue, comment on one |
| GitLab | | open an issue, comment on one |
| AWS | | publish to an SNS topic, with the factory's own role |
| Webhook | messages and call transcripts as JSON | POST the event as JSON |

![Integrations](../screenshots/gui-integrations.png)

Connecting asks for the kind's settings. Tokens, webhook addresses and client secrets go to
Secrets Manager; the page never shows them again and can only replace them. A connection that
also receives shows three addresses to give the other system:

| Address | What arrives | What the factory does |
|---------|--------------|-----------------------|
| `/channels/<kind>` | a message | opens a request, as before |
| `/channels/<kind>/messages` | a message to monitor | starts nothing; workflows decide |
| `/channels/<kind>/recordings` | the transcript of a call or meeting | starts nothing; workflows decide |

All three need the channel secret and pass the input guardrail. A recording arrives as text
(`title`, `transcript`, optional `participants`, `organizer`, `recordingUrl`): the factory
does not download or transcribe audio, so the calling system's transcription posts here.
Transcripts longer than 30 000 characters are cut.

![Connecting Jira](../screenshots/gui-integration-connect.png)

**Send a test** runs the connection's first action once with sample content, against the real
system, and shows the outcome on the card.

## Workflows

A workflow is *when this happens to a request, do these things on these integrations*.

![Workflows](../screenshots/gui-workflows.png)

| Part | Choices |
|------|---------|
| When | a message arrives in a monitored channel, a call recording is transcribed, a request is submitted, a decision is needed, a gate passed with a notification, a stage finished, failed or asked for a person, a request went live, was stopped or failed, a finding opened a request |
| Only for | a stage, an environment, a channel |
| Then | up to ten steps, each an action on a connected integration |

Text fields take values from the event: `{{title}}`, `{{summary}}`, `{{stage}}`,
`{{environment}}`, `{{useCaseId}}`, `{{url}}` (a link back to the request). Messages and calls
also give `{{sender}}`, `{{text}}`, `{{channel}}`, `{{participants}}` and `{{recordingUrl}}`.

So *when a message arrives in Slack, create an issue in Jira* is one workflow: the trigger
"A message arrives in a monitored channel", only for channel `slack`, then the Jira action
with `{{title}}` as summary and `{{text}}` as description. The same with the recording
trigger turns every transcribed call into a ticket.

![Editing a workflow](../screenshots/gui-workflow-editor.png)

Steps run in order and stop at the first one the other system refuses. **Recent runs** shows
each run with what every step did. A run is not repeated: the steps before a failure have
already posted. **Run a test** runs the workflow once with a sample event.

Only administrators connect integrations and change workflows; everyone signed in can see them.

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

**Cost and models by request** lists, most expensive first, every request that called a
model: which models, how many calls, tokens in and out, and the cost. Cost is tokens times
the price list published with the model configuration (`model_prices` in the `llm` unit, per
million tokens); a model without a price shows *no price* and leaves the request's total
unknown. It covers the agents' model calls. The coding sandbox's own calls are not metered yet.

![Insights](../screenshots/gui-insights.png)

## Dark theme

![Dark theme](../screenshots/gui-work-dark.png)
