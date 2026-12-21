# Getting started

## Requirements

- Linux or macOS with Docker (the emulator starts one container per EKS cluster).
  Four clusters and their add-ons use roughly 8 GB of memory.
- [mise](https://mise.jdx.dev). It installs every other tool at the version pinned in
  `mise.toml`: OpenTofu, Terragrunt, kubectl, Helm, the AWS and Argo CD CLIs, Task, uv, Node.
- Ports **80** and **4566** free on the host.
- Network access to pull images and Helm charts.

No AWS account is needed, and no credentials leave the machine.

## Start

```bash
mise install
mise exec -- task up
```

`task up` runs these steps in order; each is idempotent and can be re-run on its own:

| Step | Command | What happens |
|------|---------|--------------|
| 1 | `task infra:substrate` | starts the Floci container and its Docker network |
| 2 | `scripts/bootstrap-accounts.sh` | per account: a state bucket and a deployer identity, stored in `.local/creds` |
| 3 | `task infra:apply DIR=<account>` | applies management, security, shared-tooling (hub), factory-dev, app-nonprod, app-prod |
| 4 | `task kubeconfigs` | writes `.local/kube/<cluster>.yaml` |
| 5 | `scripts/images.sh` | builds and pushes the platform, GUI and CI runner images |
| 6 | `scripts/seed.sh` | publishes the repositories to Gitea, configures CI, creates demo users |
| 7 | `scripts/sync.sh` | asks Argo CD to sync now |

After step 7 Argo CD installs the add-ons and the factory; give it a few minutes.

## Open it

| What | URL | Sign in |
|------|-----|---------|
| Factory GUI | <http://factory.cjf.localtest.me> | single sign-on |
| Gitea | <http://gitea.cjf.localtest.me> | single sign-on ("Sign in with keycloak") |
| Argo CD | <http://argocd.cjf.localtest.me> | single sign-on ("Log in via Keycloak") |
| Grafana | <http://grafana.cjf.localtest.me> | single sign-on ("Sign in with Keycloak") |
| Kanboard (tickets) | <http://tickets.cjf.localtest.me> | secret `shared/kanboard/admin` (shared-tooling account) |
| Keycloak | <http://sso.cjf.localtest.me> | administration console: secret `shared/keycloak/admin` (shared-tooling account) |
| Demo app | `http://demo-<env>.cjf.localtest.me` | none |

`*.localtest.me` is a public DNS name that resolves to `127.0.0.1`; Floci routes by host name.

One account opens all of them: sign in once as `admin@factory.local` with the password in
`.local/users.env`. Three demo users are created in Keycloak, all with that password:

| User | Groups | Can |
|------|--------|-----|
| `admin@factory.local` | admins, approvers, prod-approvers | everything, including policies and the kill switch |
| `approver@factory.local` | approvers | decide every gate except release to prod |
| `viewer@factory.local` | viewers | read and submit |

Each tool also keeps a local administrator for break-glass (`shared/gitea/admin`,
`shared/argocd/admin`, `factory/dev/grafana`). To read a secret:

```bash
export AWS_ENDPOINT_URL=http://localhost:4566 AWS_DEFAULT_REGION=us-east-1
export AWS_ACCESS_KEY_ID=$(jq -r .access_key_id .local/creds/shared-tooling.json)
export AWS_SECRET_ACCESS_KEY=$(jq -r .secret_access_key .local/creds/shared-tooling.json)
aws secretsmanager get-secret-value --secret-id shared/argocd/admin --query SecretString --output text
```

## Try it

Sign in to the GUI, press **New request**, describe a small change to the demo app and submit.
[A use case, end to end](guide/walkthrough.md) explains what you will see.

## Using a real model

By default Floci answers Bedrock calls with a stub. To route them to any OpenAI-compatible
endpoint instead, set these before `task infra:substrate` and re-apply it:

```bash
export CJF_BEDROCK_BACKEND=proxy
export CJF_BEDROCK_PROXY_URL=https://your-endpoint/v1
export CJF_BEDROCK_PROXY_MODEL=your-model
export CJF_BEDROCK_PROXY_API_KEY=...
```

This sends ticket text, specs and repository contents to that endpoint. It is off unless you
turn it on.

## Stop and remove

```bash
mise exec -- task down
```

removes the containers, volumes, networks, credentials and local state of this factory.
