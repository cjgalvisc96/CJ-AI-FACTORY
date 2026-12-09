# CI and supply chain

CI runs on Gitea Actions with a runner deployed on the hub cluster. The runner image
(`ci/runner`) is a toolbox: `crane`, `trivy`, `syft`, `cosign`, Python and Git. Jobs run in
host mode inside the runner pod; there is no Docker daemon.

![CI runs of the demo project](../screenshots/gitea-actions.png)

## Pipeline of a project (`repos/demo-app/.gitea/workflows/ci.yaml`)

| Job | On | Does |
|-----|----|------|
| `verify` | pull requests and `main` | tests, secret and misconfiguration scan. This is the required check, reported as `ci / verify (pull_request)` |
| `image` | `main` | builds the image by appending the application layer to the pinned base image, scans it, generates an SBOM, signs it and attaches the SBOM as an attestation, then posts the digest as commit status `factory/image` |

![A CI run](../screenshots/gitea-actions-run.png)

## Why these choices

- **Daemonless build.** `crane append` adds a layer to a base image referenced by digest. No
  privileged container and no socket in the runner.
- **Immutable tags.** The layers are pushed under a temporary tag and the final tag is created
  once; a tag can never be moved to another image.
- **Digest as the hand-off.** The release agent reads the digest from the commit status of the
  merge commit. It never computes or guesses an image reference.
- **Keys.** The signing key is a CI secret created by `scripts/seed.sh` for the local setup.
  On AWS the plan calls for keyless signing or KMS.

## The platform's own gate

`task check` is the same list of steps for this repository: ruff, pyright, vulture,
import-linter, pytest with the coverage gate, GUI build, HCL formatting and Helm lint. See
[Development](../operations/development.md).

!!! note
    A Gitea workflow that runs `task check` for the `platform` and infrastructure repositories
    is not in place yet; the gate is run locally. See [Plan coverage](../plan-coverage.md).
