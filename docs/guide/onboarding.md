# Onboarding a project

A project is an application repository the factory delivers changes to. `demo-app` is the
model. The same steps are a skill for AI agents in `.claude/skills/onboard-project`.

## The contract a project must meet

**In the code repository**

- `.factory/config.json`

    ```json
    { "verify": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."] }
    ```

    `verify` is the command a sandbox runs before it is allowed to push.

- A CI workflow that reports **one required check on pull requests** and, on `main`, builds,
  scans, signs and pushes the image and then posts the digest as a commit status with the
  context `factory/image` and the digest in the description.
- `main` protected: changes through pull requests, the required check must be green.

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
