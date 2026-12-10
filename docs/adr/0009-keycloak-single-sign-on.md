# 0009. Keycloak is the single sign-on

**Status:** accepted

## Context

The plan puts people in IAM Identity Center federated into a Cognito user pool per factory
environment. As built, that gave the factory GUI and API one account system and left Gitea,
Argo CD and Grafana each with a local administrator password: four logins, and group
membership that only the factory understood. The API also took e-mail and password itself and
passed them to Cognito, so every client that wanted to sign in had to handle a password.

## Decision

One Keycloak on the hub cluster is the identity provider for the factory and for every tool
with a login. It is installed by Terragrunt before Gitea and Argo CD, because both sign people
in through it.

- One realm, `factory`, holds users and the four groups (`admins`, `approvers`,
  `prod-approvers`, `viewers`). Group names travel in a `groups` claim.
- Each factory environment adds its own clients and its own **audience**
  (`factory-<env>-api`). The API accepts a token only when the realm issued it and it carries
  that audience, so a token for Argo CD, or for another environment's API, is refused.
- The browser signs in by redirect (authorization code with PKCE). The command line uses the
  device flow; programs use client credentials. The API no longer accepts passwords and has
  no permission at the identity provider: it only verifies signatures.
- Argo CD, Gitea and Grafana are clients of the same realm. `admins` administer them; anyone
  else who can sign in may look.

## Consequences

- One account and one sign-out for the factory and its tools; who may do what is decided by
  the same groups everywhere. The Cedar policies are unchanged: they already authorise on group
  names.
- The factory now runs its identity provider. It needs a database (Aurora Serverless on the
  hub), upgrades and backups, and it is a single point every sign-in depends on. Tokens
  already issued keep working for their lifetime (15 minutes) if it is down; the API caches
  the signing keys for an hour.
- Environments share users and groups. Separation between dev and prod is by audience and by
  the `prod-approvers` group, not by separate directories as with one user pool each.
- Each tool keeps one local administrator (Secrets Manager, `shared/*/admin` and
  `factory/<env>/grafana`) for break-glass and for automation that predates a person: the
  Gitea bot, the Terragrunt providers, the release agent's read-only Argo CD account.
- Federating a corporate directory later is Keycloak configuration (an identity provider on
  the realm), not a change to the factory.
- Locally everything is plain HTTP and the realm has one extra client that trades a password
  for a token, so `scripts/e2e.sh` can act as several people. Both are switched in
  `infra-live/org.hcl` and must be off on real AWS.
