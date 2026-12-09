# Runbooks

Commands assume `mise exec --` and, for `kubectl`, the kubeconfig of the cluster in
`.local/kube/`.

## A use case is stuck

1. Open it in the GUI. If it says *awaiting approval*, a gate is waiting; see Approvals.
2. Otherwise find the running stage and read the agent's log:

    ```bash
    kubectl -n factory-agents logs deploy/<agent> --tail=200 | grep <use-case-id>
    ```

3. Check the agent's queue depth on the Metrics page. No pods and messages waiting means KEDA
   has not scaled: `kubectl -n factory-agents get scaledobject`.
4. To unblock it by hand, send it back or stop it from the Feedback box. This interrupts the
   running task; the workflow resumes at the stage you choose.

## A message is in a dead-letter queue

Read the message, find the use case id, fix the cause, then redrive from the SQS console or
with `aws sqs start-message-move-task`. Handlers are idempotent, so redriving is safe.

## A release failed

1. Read the stage run summary: it names the environment and the reason (CI red, sync timeout,
   rollout degraded, smoke test failed).
2. In the application cluster:

    ```bash
    kubectl -n demo-<env> get rollout,analysisrun
    kubectl -n demo-<env> describe rollout demo-app
    ```

3. The agent reverts its own commit when the rollout was unhealthy. Confirm in the GitOps
   repository's history that `image.digest` is back at the previous value.
4. Fix forward with a new use case, or send the failed one back to `implement`.

## Stop everything

GUI → Autonomy & policy → engage the kill switch, or:

```bash
factory kill-switch on
```

Every gate now answers `DISABLED`. Release it the same way. To stop one use case only, use
*Stop this use case* on its page.

## Argo CD shows an application out of sync

```bash
scripts/sync.sh                          # ask for a refresh
kubectl -n argocd get applications       # on the hub
kubectl -n argocd describe application <name>
```

A sync error naming an admission webhook means a policy refused the manifest; fix the
manifest in Git, not the cluster.

## Rotate a secret

Change it in Secrets Manager (or re-apply the unit that generates it). External Secrets
refreshes the Kubernetes Secret on its interval; restart the Deployment to pick it up.

## Change autonomy

Edit the four lists in the factory's `terragrunt.stack.hcl`, open a pull request, apply the
`authorization` unit. The GUI's matrix shows the result immediately.

## Rebuild the platform after a code change

```bash
task check && task images
```

`images` builds, pushes, writes the new digests to `gitops-factory` and asks Argo CD to sync.

## Start over

```bash
task down && task up
```
