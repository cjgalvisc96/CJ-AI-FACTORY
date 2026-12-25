# Onboarding a project

A project is an application repository the factory delivers changes to. `demo-app` is the
model. The same steps are a skill for AI agents in `.claude/skills/onboard-project`.

## The contract a project must meet

**In the code repository**

- `.ai-factory/`, owned by the app's team and changed by pull request. Agents cannot write
  to it.

    `checks.json` — `verify` is the command a sandbox runs before it is allowed to push:

    ```json
    { "verify": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."] }
    ```

    `factory.yml` — the app's settings (optional; without it the factory defaults apply):

    ```yaml
    version: 1
    app: demo-app            # the name in the project catalog
    enabled: true            # false: the factory takes no new tasks for this app
    owner: admins
    reviewers:
      business: approvers    # approve the result
      tech: admins           # review and merge the pull request
    limits:
      open_tasks: 20
      monthly_budget: 200    # in the currency of the factory's price list
    tasks:                   # by the complexity intake gives a request
      low:    { models: [small],          budget: 5,   number_of_retries: 1, sandbox: { ttl_hours: 24 } }
      medium: { models: [small, default], budget: 30,  number_of_retries: 2, sandbox: { ttl_hours: 72 } }
      high:   { models: [default],        budget: 100, number_of_retries: 3, sandbox: { ttl_hours: 168 } }
    ```

    `models` are the factory's model tiers; a retry moves on to the next in the list. All
    three levels are required. An invalid file stops new tasks and the message lists every
    field that is wrong.

    `AGENTS.md` — optional rules for agents working in the repository.

- A CI workflow that reports **one required check on pull requests** and, on `main`, builds,
  scans, signs and pushes the image and then posts the digest as a commit status with the
  context `factory/image` and the digest in the description.
- `main` protected: changes through pull requests, the required check must be green, and the
  merge list names people only. The factory's bot must not be on it.

**In the GitOps repository**

- `chart/` rendering the workload (a Rollout with an AnalysisTemplate).
- `envs/<env>/values.yaml` with an `image.digest` key. This is the only line the release
  agent ever changes.

## Steps

1. Add the image repository to `infra-live/shared-tooling/us-east-1/ecr`.
2. Add both Git repositories to `infra-live/shared-tooling/us-east-1/gitea-config`.
3. Add an `AppProject` and an `ApplicationSet` to `repos/gitops-factory/clusters/hub/`, one
   Application per environment named `<project>-<env>`.
4. Add the project to the catalog in `repos/gitops-factory/values/<factory>.yaml`:

    ```yaml
    projects:
      - name: orders
        repository: orders
        gitopsRepository: gitops-orders
        ciContext: "ci / verify (pull_request)"
        imageContext: factory/image
        environments:
          - { name: dev, application: orders-dev, valuesPath: envs/dev/values.yaml,
              healthUrl: "http://orders-dev.example.com/healthz" }
    ```

5. Decide autonomy per environment in the factory stack
   (`auto_release_environments`, `notify_release_environments`); everything else needs approval.
6. Apply, seed, sync, then submit a small use case and follow it.
