# Decisions

Architecture decision records. A change that breaks a rule in `.claude/rules/architecture.md`
needs a record here first.

| # | Decision |
|---|----------|
| [0001](0001-workflow-engine.md) | Step Functions with task tokens is the workflow engine |
| [0002](0002-eks-auto-mode.md) | One EKS cluster per trust zone |
| [0003](0003-self-managed-argocd.md) | One hub Argo CD reaches spokes with IAM |
| [0004](0004-sandbox-isolation.md) | Model-written code runs only in single-use sandbox Jobs |
| [0005](0005-autonomy-in-policy.md) | Autonomy is Cedar policy, not code |
| [0006](0006-release-by-git.md) | The release agent writes to Git and nothing else |
| [0007](0007-local-emulation.md) | The factory runs locally on an AWS emulator |
| [0008](0008-outbound-integrations.md) | Workflows call other systems from their own worker |
| [0009](0009-keycloak-single-sign-on.md) | Keycloak is the single sign-on |
| [0010](0010-people-merge-apps-own-their-settings.md) | People merge, and each app owns its factory settings |
