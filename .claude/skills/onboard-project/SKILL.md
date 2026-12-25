---
name: onboard-project
description: >-
  Onboard a new project (application repository) to the factory: code repo with CI contract,
  GitOps repo, Argo CD ApplicationSet, registry repository and the catalog entry.
---

# Skill: Onboard a project

1. **Code repository** (model: `repos/demo-app`): `.ai-factory/checks.json` with the `verify`
   command the sandbox runs, and `.ai-factory/factory.yml` with the app's settings (owner,
   reviewers, limits, terms per complexity); `.gitea/workflows/ci.yaml` that (a) reports a required check on
   pull requests and (b) on `main` builds, scans, signs and pushes the image and posts its digest
   as the `factory/image` commit status. Protect `main`: pull request + required check,
   and a merge list of people only (never the factory's bot).
2. **Registry**: add the repository to `infra-live/shared-tooling/us-east-1/ecr`.
3. **GitOps repository** (model: `repos/gitops-demo`): `chart/` with a Rollout and an
   AnalysisTemplate, `envs/<env>/values.yaml` with `image.digest`.
4. **Argo CD**: an AppProject and an ApplicationSet in `repos/gitops-factory/clusters/hub/`,
   one Application per environment named `<project>-<env>`.
5. **Gitea**: add both repositories to `infra-live/shared-tooling/us-east-1/gitea-config`.
6. **Catalog**: add the project to `projects:` in `repos/gitops-factory/values/<factory>.yaml`
   (repository names, CI context, environments with Argo application, values path, health URL).
7. **Autonomy**: decide per environment in the factory stack's `values` (`auto`/`notify`);
   everything else needs approval.
8. Submit a small use case and follow it through (`task e2e`).
