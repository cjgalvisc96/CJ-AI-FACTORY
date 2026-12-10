# A use case, end to end

This is a record of use cases run on the local factory by `task e2e`, with screenshots taken
from it.
The request was *"Show the release version in the page footer"* for the pilot project
`demo-app`.

!!! note "Model"
    The run used the emulator's stub model, so agents used their deterministic fallbacks and
    the sandbox recorded the request in `app/features.json` instead of writing the feature.
    Every stage run that happened this way is labelled **offline model** in the GUI. All the
    machinery around the model (tickets, pull requests, CI, gates, GitOps, rollouts) is real.

## 1. Request

A signed-in user presses **New request** in the GUI. The API does not create anything itself:
it publishes a `usecase.requested` event. An EventBridge rule delivers it to the intake queue,
and the workflow starter creates the use case record and starts one Step Functions execution
named after the use case id.

![New request dialog](../screenshots/gui-new-request.png)

## 2. Intake

The intake agent screens the text with the guardrail, classifies it, looks for an open ticket
with the same title, and files a ticket in the project's repository.

![Ticket created by the intake agent](../screenshots/gitea-issue.png)

Gate: `intake` is `AUTO` in this environment, so Verified Permissions lets it pass and the
timeline records `gate.auto`.

## 3. Spec

The spec agent writes problem, acceptance criteria, approach, test plan and infrastructure
changes. The spec is stored in the artifacts bucket and posted on the ticket.
Gate: `spec` is `NOTIFY`: it passes and an `approval.notified` event is published.

## 4. Implement

The coding controller writes no code. For each attempt it:

1. mints a Git token that lives only for the attempt,
2. starts a Kubernetes Job in the `sandboxes` namespace,
3. waits for the Job to push one branch,
4. opens a pull request and waits for the required CI check.

If CI fails, the failure goes into the next attempt's instructions, up to three attempts; after
that a person is asked.

![Pull request opened by the factory](../screenshots/gitea-pull-request.png)

## 5. Verify

The verification agent runs under a different identity. A red required check fails
verification whatever the model thinks. Otherwise it reviews the diff against the spec and
posts an advisory comment. Here it reported *concerns*: no test file changed with the diff.

## 6. Release

The release agent merges the pull request, then waits for CI on `main` to build, scan, sign and
push the image and report its digest as the `factory/image` commit status.

![CI runs in Gitea Actions](../screenshots/gitea-actions.png)

For each target environment, in order, the workflow asks the gate and then the agent:

| Environment | Mode here | What happened |
|-------------|-----------|---------------|
| dev | `AUTO` | digest committed to `envs/dev/values.yaml`; Argo CD synced; canary analysis passed; smoke test passed |
| test | `AUTO` | same digest, same steps |
| staging | `NOTIFY` | same digest, owners notified |
| prod | `APPROVAL` | waited for a person; after approval, a release pull request in `gitops-demo`; merged, then the same digest |

The release agent only writes to Git. Argo CD applies the change and Argo Rollouts decides
whether the new version survives.

![Commits written by the release agent](../screenshots/gitea-gitops-commits.png)

![The dev application in Argo CD](../screenshots/argocd-demo-app.png)

## 7. Approval

The request shows under **Needs a decision** in Work for everyone, and the gate can be
decided by those whose groups policy allows.

![Needs a decision](../screenshots/gui-work-decide.png)

Approving answers the waiting workflow task. Because prod is an `APPROVAL` environment, the
agent then opens a pull request on the GitOps repository instead of committing: the review in
the Git host is the second gate.

## 8. Monitoring

Once the last environment is healthy the workflow publishes `usecase.monitoring` and the use
case becomes **Live**. Each release is recorded in the deployment ledger,
which is what the Running filter shows and what ops triage uses to tie an alert to the
build that is running.

![The request with its track](../screenshots/gui-request.png)

![What runs where](../screenshots/gui-running.png)

![The released demo app](../screenshots/demo-app.png)

## 9. The loop closes

An alert relayed by Alertmanager (or a GuardDuty, Inspector, Security Hub, Config or CloudWatch
event) reaches the ops triage agent. It deduplicates, classifies, correlates the signal with
the running deployment, and for actionable findings publishes `finding.detected`, which enters
intake as a new use case.

![Signals](../screenshots/gui-findings.png)
